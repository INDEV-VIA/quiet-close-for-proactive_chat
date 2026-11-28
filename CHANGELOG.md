# Changelog

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。
格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [1.0.0] - 2026-11-28

首个公开发布版本（GitHub 仓库 `indev-viewer/quiet-close`）。

### Added

- 收尾语检测：`on_decorating_result` 阶段匹配用户消息与机器人回复。
- 多轮清理：回复生成时、消息发出后各清一次，并按 `retry_interval_seconds`
  重试 `retry_rounds` 轮，覆盖主动消息插件的「取消 + 重排」窗口。
- 落盘清理：清理 `session_data` 中的排程字段后调用 `storage_service.save_data()`，
  避免重启后 `init_jobs_from_data()` 恢复幽灵任务。
- 两种匹配模式：`contains`（包含）与 `regex`（正则，按行填写）。
- 同会话冷却 `cooldown_seconds`，避免连续触发。
- 仅私聊开关 `private_only`、机器人回复扫描开关 `scan_bot_reply`。
- 对 Proactive Chat 方法缺失/异常做降级处理，并在日志中给出明确原因。
- 单元测试（`tests/`）、ruff 配置、GitHub Actions CI。

### Changed

- 插件更名：`astrbot_plugin_quiet_close` / 「安静收尾」 → **`quiet-close`**（显示名保留「安静收尾」）。
- 作者：`大肥鱼` → **`indev-viewer`**。
- 目录结构调整为可独立发布的仓库（`main.py` + `matching.py` + 文档 + CI）。

### Fixed

- 旧版取消排程后未保存数据，重启后主动消息任务复活的问题。
- 旧版 `asyncio.ensure_future` 后不等待结果、异常被吞掉且难以排查的问题。
- 旧版 `private_only` 判定中的无效分支。

### Removed

- 无意义的空分支与重复的会话 ID 判断逻辑。
