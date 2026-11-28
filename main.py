"""quiet-close —— 命中收尾语后，替 Proactive Chat 把待发的主动消息排程清干净。

设计要点
--------
1. **只处理排程，不改消息内容**：本插件不拦截、不修改、不追加任何回复，
   只在你/她说完「睡了 / 晚安 / 不聊了」之后，取消该会话下一次主动消息。
2. **两个时机 + 若干轮重试**：Proactive Chat 在收到用户消息时会「取消 + 重新排程」，
   只在回复生成时清一次是不够的 —— 晚到的重排会留下幽灵任务。
   因此回复生成时清一次，消息发出后再补一次，之后按配置的间隔重试。
3. **清完状态必须落盘**：`clear_session_schedule_state()` 只改内存，
   不调用 `storage_service.save_data()` 的话，重启时 `init_jobs_from_data()`
   会把这些任务原样恢复回来（“幽灵排程”）。
4. **只走公开属性**：与 Proactive Chat 之间只通过 `scheduler_service` /
   `scheduler` / `session_data` / `storage_service` / `data_lock` / `session_service`
   这些公开属性交互，不 import 对方内部模块。对方改实现时本插件最多降级，
   不会连带把 AstrBot 拖崩。
"""

from __future__ import annotations

import asyncio
import inspect
import time
from contextlib import asynccontextmanager
from typing import Any

from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, filter

from .matching import DEFAULT_KEYWORDS, match_keyword, parse_keywords

PLUGIN_TAG = "[quiet_close]"

# 用来识别 Proactive Chat 的元数据线索（name / display_name / desc 里命中其一即可）。
PROACTIVE_HINTS = ("proactive_chat", "主动消息")

DEFAULT_RETRY_ROUNDS = 2
DEFAULT_RETRY_INTERVAL = 2.0

# 待补偿清理的会话记忆时长（秒），防止字典无限增长。
PENDING_TTL = 60.0
LAST_HIT_MAX = 256


@asynccontextmanager
async def _maybe_locked(plugin: Any):
    """对方有 data_lock 就用，没有就裸奔。

    Proactive Chat 在写 `session_data` / 保存数据时持有 `data_lock`，
    本插件改同一份数据时也必须拿同一把锁，否则可能覆盖对方刚写入的状态。
    """
    lock = getattr(plugin, "data_lock", None)
    if lock is None:
        yield
        return
    async with lock:
        yield


class QuietClosePlugin(star.Star):
    """检测收尾语 → 取消 Proactive Chat 的待发排程。"""

    def __init__(self, context: star.Context, config: dict | None = None) -> None:
        super().__init__(context, config)
        self.config = config or {}
        # 持有后台任务引用，避免被 GC 回收。
        self._tasks: set[asyncio.Task] = set()
        # umo -> 最近一次命中的单调时间，用于冷却。
        self._last_hit: dict[str, float] = {}
        # umo -> 命中时间，供 after_message_sent 做补偿清理。
        self._pending: dict[str, float] = {}
        # 「找不到主动消息插件」只告警一次，避免每个事件刷屏。
        self._missing_warned = False

    # ------------------------------------------------------------------
    # 配置读取
    # ------------------------------------------------------------------
    def _cfg(self, key: str, default: Any) -> Any:
        value = self.config.get(key, default)
        if value is None or value == "":
            return default
        return value

    def _as_bool(self, key: str, default: bool) -> bool:
        value = self._cfg(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on", "是", "开"}
        return bool(value)

    def _as_int(self, key: str, default: int) -> int:
        try:
            return int(float(self._cfg(key, default)))
        except (TypeError, ValueError):
            return default

    def _as_float(self, key: str, default: float) -> float:
        try:
            return float(self._cfg(key, default))
        except (TypeError, ValueError):
            return default

    def _match_mode(self) -> str:
        mode = str(self._cfg("match_mode", "contains")).strip().lower()
        return mode if mode in {"contains", "regex"} else "contains"

    def _keywords(self) -> list[str]:
        raw = str(self._cfg("keywords", DEFAULT_KEYWORDS))
        return parse_keywords(raw, self._match_mode())

    def _hit(self, text: str) -> str:
        return match_keyword(text, self._keywords(), self._match_mode())

    # ------------------------------------------------------------------
    # 事件判断
    # ------------------------------------------------------------------
    @staticmethod
    def _is_private(event: AstrMessageEvent) -> bool:
        """兼容不同 AstrBot 版本：优先用官方的 is_private_chat()。"""
        checker = getattr(event, "is_private_chat", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:  # noqa: BLE001 - 平台适配器可能有坑，不致命
                pass
        try:
            platform_type = str(event.get_message_type() or "")
        except Exception:  # noqa: BLE001
            platform_type = ""
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        return "FriendMessage" in umo or "private" in platform_type.lower()

    def _bot_reply_text(self, event: AstrMessageEvent) -> str:
        try:
            result = event.get_result()
        except Exception:  # noqa: BLE001
            return ""
        if result is None:
            return ""
        chain = getattr(result, "chain", None) or []
        parts: list[str] = []
        for comp in chain:
            text = getattr(comp, "text", None)
            if isinstance(text, str) and text:
                parts.append(text)
        return "\n".join(parts)

    def _cooling_down(self, umo: str) -> bool:
        seconds = self._as_int("cooldown_seconds", 60)
        if seconds <= 0:
            return False
        now = time.monotonic()
        last = self._last_hit.get(umo)
        if last is not None and now - last < seconds:
            logger.debug("%s 会话 %s 在冷却期内，跳过重复清理", PLUGIN_TAG, umo)
            return True
        if len(self._last_hit) >= LAST_HIT_MAX:
            # 只留最近的，避免长期运行后字典膨胀。
            for key, ts in list(self._last_hit.items()):
                if now - ts > seconds * 10:
                    self._last_hit.pop(key, None)
        self._last_hit[umo] = now
        return False

    # ------------------------------------------------------------------
    # 找 Proactive Chat
    # ------------------------------------------------------------------
    def _find_proactive_instances(self) -> list[Any]:
        try:
            metas = self.context.get_all_stars() or []
        except Exception as exc:  # noqa: BLE001
            logger.debug("%s 读取插件列表失败: %s", PLUGIN_TAG, exc)
            return []

        found: list[Any] = []
        for meta in metas:
            name = str(getattr(meta, "name", "") or "")
            display = str(getattr(meta, "display_name", "") or "")
            desc = str(getattr(meta, "desc", "") or "")
            haystack = f"{name} {display} {desc}".lower()
            if not any(hint in haystack for hint in PROACTIVE_HINTS):
                continue
            instance = getattr(meta, "star_cls", None)
            if instance is None:
                continue
            if getattr(instance, "scheduler_service", None) is None and getattr(
                instance, "scheduler", None
            ) is None:
                continue
            found.append(instance)
        return found

    def _session_ids(self, plugin: Any, umo: str) -> list[str]:
        """会话 ID 可能要归一化，两个都清才干净。"""
        ids = [umo]
        session_service = getattr(plugin, "session_service", None)
        normalize = getattr(session_service, "normalize_session_id", None)
        if callable(normalize):
            try:
                normalized = str(normalize(umo) or "")
            except Exception as exc:  # noqa: BLE001
                logger.debug("%s 归一化会话 ID 失败: %s", PLUGIN_TAG, exc)
                normalized = ""
            if normalized and normalized not in ids:
                ids.append(normalized)
        return ids

    # ------------------------------------------------------------------
    # 真正的清理动作
    # ------------------------------------------------------------------
    @staticmethod
    async def _call(maybe_awaitable: Any) -> Any:
        if inspect.isawaitable(maybe_awaitable):
            return await maybe_awaitable
        return maybe_awaitable

    async def _cancel_auto_triggers(self, scheduler_service: Any, sid: str) -> bool:
        for method_name in (
            "cancel_all_related_auto_triggers",
            "cancel_auto_trigger",
        ):
            method = getattr(scheduler_service, method_name, None)
            if not callable(method):
                continue
            try:
                return bool(await self._call(method(sid)))
            except Exception as exc:  # noqa: BLE001
                logger.debug("%s %s(%s) 失败: %s", PLUGIN_TAG, method_name, sid, exc)
                return False
        return False

    async def _cancel_for(self, plugin: Any, umo: str) -> bool:
        """清掉一个 Proactive Chat 实例里与 umo 相关的排程，返回是否做过事。"""
        scheduler_service = getattr(plugin, "scheduler_service", None)
        if scheduler_service is None:
            return False

        session_ids = self._session_ids(plugin, umo)
        worked = False

        for sid in session_ids:
            # 1) 取消内存里的自动触发计时器
            if await self._cancel_auto_triggers(scheduler_service, sid):
                worked = True

            # 2) 移除 apscheduler 里的 date job（同目标的历史 job 一并清）
            remove_job = getattr(getattr(plugin, "scheduler", None), "remove_job", None)
            if callable(remove_job):
                try:
                    remove_job(sid)
                    worked = True
                except Exception:  # noqa: BLE001 - 没有对应 job 是正常的
                    pass
            purge = getattr(scheduler_service, "purge_related_jobs", None)
            if callable(purge):
                try:
                    await self._call(purge(sid))
                except Exception as exc:  # noqa: BLE001
                    logger.debug("%s purge_related_jobs(%s) 失败: %s", PLUGIN_TAG, sid, exc)

        # 3) 清持久化字段并落盘（必须拿对方的 data_lock）
        clear = getattr(scheduler_service, "clear_session_schedule_state", None)
        storage = getattr(plugin, "storage_service", None)
        persist = self._as_bool("persist_clear", True)
        changed = False

        async with _maybe_locked(plugin):
            for sid in session_ids:
                if not callable(clear):
                    continue
                try:
                    if await self._call(clear(sid)):
                        changed = True
                except Exception as exc:  # noqa: BLE001
                    logger.debug("%s clear_session_schedule_state(%s) 失败: %s", PLUGIN_TAG, sid, exc)
            if changed and persist and storage is not None:
                save = getattr(storage, "save_data", None)
                if callable(save):
                    try:
                        await self._call(save())
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("%s 保存主动消息持久化数据失败: %s", PLUGIN_TAG, exc)

        return worked or changed

    # ------------------------------------------------------------------
    # 后台清理循环
    # ------------------------------------------------------------------
    def _spawn(self, coro) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _cancel_loop(self, umo: str, hit: str) -> None:
        rounds = self._as_int("retry_rounds", DEFAULT_RETRY_ROUNDS)
        rounds = max(0, min(5, rounds))
        interval = self._as_float("retry_interval_seconds", DEFAULT_RETRY_INTERVAL)
        interval = max(0.0, min(30.0, interval))

        delays = [0.0] + [interval * (index + 1) for index in range(rounds)]
        touched_rounds = 0

        for index, delay in enumerate(delays):
            if delay:
                await asyncio.sleep(delay)
            hosts = self._find_proactive_instances()
            if not hosts:
                if not self._missing_warned:
                    self._missing_warned = True
                    logger.warning(
                        "%s 没找到可用的 Proactive Chat 实例（没装、没启用、或不兼容），本次跳过取消",
                        PLUGIN_TAG,
                    )
                return

            touched = 0
            for host in hosts:
                try:
                    if await self._cancel_for(host, umo):
                        touched += 1
                except Exception as exc:  # noqa: BLE001
                    logger.warning("%s 清理主动消息排程失败: %s", PLUGIN_TAG, exc)
                    logger.debug("%s 出错堆栈", PLUGIN_TAG, exc_info=True)
            if touched:
                touched_rounds += 1
            logger.debug(
                "%s 第 %s/%s 轮清理完成，命中实例 %s/%s",
                PLUGIN_TAG,
                index + 1,
                len(delays),
                touched,
                len(hosts),
            )

        logger.info(
            "%s 收尾语「%s」已处理：会话 %s，%s 轮清理中 %s 轮生效",
            PLUGIN_TAG,
            hit,
            umo,
            len(delays),
            touched_rounds,
        )

    # ------------------------------------------------------------------
    # 事件钩子
    # ------------------------------------------------------------------
    @filter.on_decorating_result(priority=200)
    async def on_decorating_result(self, event: AstrMessageEvent) -> None:
        """回复发出之前：判断收尾语，命中就立刻开始清理。"""
        if not self._as_bool("enabled", True):
            return
        try:
            if self._as_bool("private_only", True) and not self._is_private(event):
                return

            hit_user = self._hit(str(getattr(event, "message_str", "") or ""))
            hit_bot = ""
            if self._as_bool("scan_bot_reply", True):
                hit_bot = self._hit(self._bot_reply_text(event))

            if not hit_user and not hit_bot:
                return

            umo = str(getattr(event, "unified_msg_origin", "") or "")
            if not umo:
                return
            if self._cooling_down(umo):
                return

            hit = hit_user or hit_bot
            logger.info(
                "%s 检测到收尾语「%s」（用户消息=%s 机器人回复=%s），开始清理会话排程",
                PLUGIN_TAG,
                hit,
                hit_user or "-",
                hit_bot or "-",
            )
            self._pending[umo] = time.monotonic()
            self._spawn(self._cancel_loop(umo, hit))
        except Exception as exc:  # noqa: BLE001 - 钩子异常不能影响发消息
            logger.warning("%s 处理回复时出错: %s", PLUGIN_TAG, exc)
            logger.debug("%s 出错堆栈", PLUGIN_TAG, exc_info=True)

    @filter.after_message_sent(priority=200)
    async def on_after_message_sent(self, event: AstrMessageEvent) -> None:
        """消息已发出：对刚命中的会话再补一刀，压掉晚到的重排。"""
        if not self._as_bool("enabled", True):
            return
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        if not umo or umo not in self._pending:
            return

        # 过期条目顺手清掉。
        now = time.monotonic()
        for key, ts in list(self._pending.items()):
            if now - ts > PENDING_TTL:
                self._pending.pop(key, None)

        try:
            for host in self._find_proactive_instances():
                try:
                    await self._cancel_for(host, umo)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("%s 发送后补偿清理失败: %s", PLUGIN_TAG, exc)
            logger.debug("%s 已对会话 %s 做发送后补偿清理", PLUGIN_TAG, umo)
        except Exception as exc:  # noqa: BLE001
            logger.debug("%s 发送后补偿清理异常: %s", PLUGIN_TAG, exc)
