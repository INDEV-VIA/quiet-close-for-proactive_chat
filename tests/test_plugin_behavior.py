"""插件行为测试：用假的 Proactive Chat 宿主验证清理逻辑。

不依赖真实 AstrBot：插件实例用 __new__ 绕过 Star.__init__，
宿主对象只实现本插件实际会调用的那几个公开方法。
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from conftest import load_plugin_module

module = load_plugin_module()
QuietClosePlugin = module.QuietClosePlugin

UMO = "aiocqhttp:FriendMessage:10001"


# ----------------------------------------------------------------------
# 假宿主
# ----------------------------------------------------------------------
class FakeSchedulerService:
    def __init__(self) -> None:
        self.cancelled: list[str] = []
        self.purged: list[str] = []
        self.cleared: list[str] = []
        self.cancel_result = True
        self.clear_result = True

    async def cancel_all_related_auto_triggers(self, session_id: str) -> bool:
        self.cancelled.append(session_id)
        return self.cancel_result

    def purge_related_jobs(self, session_id: str) -> None:
        self.purged.append(session_id)

    def clear_session_schedule_state(self, session_id: str) -> bool:
        self.cleared.append(session_id)
        return self.clear_result


class FakeScheduler:
    def __init__(self, fail: bool = False) -> None:
        self.removed: list[str] = []
        self.fail = fail

    def remove_job(self, job_id: str) -> None:
        if self.fail:
            raise KeyError(job_id)
        self.removed.append(job_id)


class FakeStorage:
    def __init__(self) -> None:
        self.saves = 0

    async def save_data(self) -> None:
        self.saves += 1


class FakeSessionService:
    @staticmethod
    def normalize_session_id(session_id: str) -> str:
        return session_id


class FakeHost:
    """冒充 Proactive Chat 的插件实例。"""

    def __init__(self, *, remove_job_fail: bool = False) -> None:
        self.scheduler_service = FakeSchedulerService()
        self.scheduler = FakeScheduler(fail=remove_job_fail)
        self.storage_service = FakeStorage()
        self.session_service = FakeSessionService()
        self.data_lock = asyncio.Lock()


class FakeContext:
    def __init__(self, metas: list[SimpleNamespace]) -> None:
        self._metas = metas

    def get_all_stars(self):
        return self._metas


def make_plugin(config: dict | None = None, metas: list | None = None):
    plugin = QuietClosePlugin.__new__(QuietClosePlugin)
    plugin.config = dict(config or {})
    plugin._tasks = set()
    plugin._last_hit = {}
    plugin._pending = {}
    plugin._missing_warned = False
    plugin.context = FakeContext(metas or [])
    return plugin


def proactive_meta(host, name="astrbot_plugin_proactive_chat"):
    return SimpleNamespace(
        name=name,
        display_name="主动消息",
        desc="Proactive Chat",
        star_cls=host,
    )


def fake_event(text: str = "晚安", umo: str = UMO):
    chain = [SimpleNamespace(text="好的，晚安～")]
    return SimpleNamespace(
        unified_msg_origin=umo,
        message_str=text,
        is_private_chat=lambda: True,
        get_result=lambda: SimpleNamespace(chain=chain),
    )


# ----------------------------------------------------------------------
# 清理动作
# ----------------------------------------------------------------------
def test_cancel_for_clears_all_layers_and_persists():
    host = FakeHost()
    plugin = make_plugin()
    worked = asyncio.run(plugin._cancel_for(host, UMO))
    assert worked is True
    assert host.scheduler_service.cancelled == [UMO]
    assert host.scheduler.removed == [UMO]
    assert host.scheduler_service.purged == [UMO]
    assert host.scheduler_service.cleared == [UMO]
    # 清状态后必须落盘，否则重启会复活幽灵排程
    assert host.storage_service.saves == 1


def test_cancel_for_does_not_persist_when_disabled():
    host = FakeHost()
    plugin = make_plugin({"persist_clear": False})
    assert asyncio.run(plugin._cancel_for(host, UMO)) is True
    assert host.scheduler_service.cleared == [UMO]
    assert host.storage_service.saves == 0


def test_cancel_for_does_not_persist_when_nothing_changed():
    host = FakeHost(remove_job_fail=True)
    host.scheduler_service.cancel_result = False
    host.scheduler_service.clear_result = False
    plugin = make_plugin()
    assert asyncio.run(plugin._cancel_for(host, UMO)) is False
    assert host.storage_service.saves == 0


def test_cancel_for_without_scheduler_service_is_noop():
    plugin = make_plugin()
    host = SimpleNamespace(scheduler=SimpleNamespace(remove_job=lambda _id: None))
    assert asyncio.run(plugin._cancel_for(host, UMO)) is False


def test_cancel_for_survives_raising_host_methods():
    host = FakeHost()

    async def boom(_sid):
        raise RuntimeError("upstream changed")

    host.scheduler_service.cancel_all_related_auto_triggers = boom
    host.scheduler_service.purge_related_jobs = boom
    plugin = make_plugin()
    # 单个方法炸掉不应拖垮整体；clear 仍应执行并落盘
    assert asyncio.run(plugin._cancel_for(host, UMO)) is True
    assert host.scheduler_service.cleared == [UMO]
    assert host.storage_service.saves == 1


# ----------------------------------------------------------------------
# 找实例 / 冷却
# ----------------------------------------------------------------------
def test_find_proactive_instances_filters_meta():
    host = FakeHost()
    disabled = SimpleNamespace(
        name="astrbot_plugin_proactive_chat",
        display_name="主动消息",
        desc="",
        star_cls=None,
    )
    unrelated = SimpleNamespace(
        name="astrbot_plugin_weather", display_name="天气", desc="", star_cls=FakeHost()
    )
    plugin = make_plugin(metas=[proactive_meta(host), disabled, unrelated])
    found = plugin._find_proactive_instances()
    assert found == [host]


def test_find_proactive_instances_handles_broken_context():
    plugin = make_plugin()

    def boom():
        raise RuntimeError("context broken")

    plugin.context.get_all_stars = boom
    assert plugin._find_proactive_instances() == []


def test_cooldown_blocks_second_hit_within_window():
    plugin = make_plugin({"cooldown_seconds": 60})
    assert plugin._cooling_down(UMO) is False
    assert plugin._cooling_down(UMO) is True
    assert plugin._cooling_down("aiocqhttp:FriendMessage:20002") is False


def test_cooldown_zero_disables_throttle():
    plugin = make_plugin({"cooldown_seconds": 0})
    assert plugin._cooling_down(UMO) is False
    assert plugin._cooling_down(UMO) is False


# ----------------------------------------------------------------------
# 重试循环
# ----------------------------------------------------------------------
def test_cancel_loop_retries_configured_rounds():
    host = FakeHost()
    plugin = make_plugin({"retry_rounds": 1, "retry_interval_seconds": 0}, metas=[proactive_meta(host)])
    asyncio.run(plugin._cancel_loop(UMO, "晚安"))
    # 1 轮即时 + 1 轮重试
    assert host.scheduler_service.cancelled == [UMO, UMO]
    assert host.storage_service.saves == 2


def test_cancel_loop_without_host_warns_once_and_returns():
    plugin = make_plugin({"retry_rounds": 5, "retry_interval_seconds": 0})
    asyncio.run(plugin._cancel_loop(UMO, "晚安"))
    assert plugin._missing_warned is True
    # 第二次不再重复告警
    asyncio.run(plugin._cancel_loop(UMO, "晚安"))
    assert plugin._missing_warned is True


# ----------------------------------------------------------------------
# 事件钩子
# ----------------------------------------------------------------------
def test_hook_matches_closing_line_and_spawns_cleanup():
    host = FakeHost()
    plugin = make_plugin({"retry_rounds": 0}, metas=[proactive_meta(host)])

    async def scenario():
        await plugin.on_decorating_result(fake_event())
        await asyncio.sleep(0)
        tasks = list(plugin._tasks)
        assert tasks, "命中后应当派发后台清理任务"
        await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(scenario())
    assert host.scheduler_service.cancelled == [UMO]
    assert UMO in plugin._pending


def test_hook_ignores_plain_message():
    host = FakeHost()
    plugin = make_plugin({"retry_rounds": 0}, metas=[proactive_meta(host)])
    event = fake_event(text="今天天气不错")
    event.get_result = lambda: SimpleNamespace(chain=[SimpleNamespace(text="是呀")])

    asyncio.run(plugin.on_decorating_result(event))
    assert plugin._tasks == set()
    assert plugin._pending == {}


def test_hook_respects_enabled_switch():
    host = FakeHost()
    plugin = make_plugin({"enabled": False, "retry_rounds": 0}, metas=[proactive_meta(host)])
    asyncio.run(plugin.on_decorating_result(fake_event()))
    assert plugin._tasks == set()


def test_hook_matches_bot_reply_when_enabled():
    host = FakeHost()
    plugin = make_plugin({"retry_rounds": 0}, metas=[proactive_meta(host)])
    event = fake_event(text="好的")
    event.get_result = lambda: SimpleNamespace(chain=[SimpleNamespace(text="晚安，做个好梦")])

    async def scenario():
        await plugin.on_decorating_result(event)
        await asyncio.sleep(0)
        await asyncio.gather(*list(plugin._tasks), return_exceptions=True)

    asyncio.run(scenario())
    assert host.scheduler_service.cancelled == [UMO]


def test_after_message_sent_compensates_pending_session():
    host = FakeHost()
    plugin = make_plugin({"retry_rounds": 0}, metas=[proactive_meta(host)])
    plugin._pending[UMO] = time.monotonic()
    asyncio.run(plugin.on_after_message_sent(fake_event()))
    assert host.scheduler_service.cancelled == [UMO]


def test_after_message_sent_ignores_unrelated_session():
    host = FakeHost()
    plugin = make_plugin({"retry_rounds": 0}, metas=[proactive_meta(host)])
    asyncio.run(plugin.on_after_message_sent(fake_event(umo="aiocqhttp:FriendMessage:99999")))
    assert host.scheduler_service.cancelled == []


# ----------------------------------------------------------------------
# 配置解析
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [("true", True), ("False", False), ("是", True), ("0", False), (1, True), (None, True)],
)
def test_as_bool_parsing(raw, expected):
    plugin = make_plugin({"some_flag": raw})
    assert plugin._as_bool("some_flag", True) is expected


def test_bad_numbers_fall_back_to_defaults():
    plugin = make_plugin({"retry_rounds": "很多", "retry_interval_seconds": "慢慢来"})
    assert plugin._as_int("retry_rounds", 2) == 2
    assert plugin._as_float("retry_interval_seconds", 2.0) == 2.0
