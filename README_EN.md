# quiet-close

<img src="logo.png" width="120" alt="quiet-close logo">

> You said goodnight. She was still preparing the next proactive message.
> This plugin does one thing: **hear the closing line, clear the schedule.**

[![AstrBot](https://img.shields.io/badge/AstrBot-%E2%89%A54.x-4B8BBE)](https://github.com/AstrBotDevs/AstrBot)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A companion plugin for [Proactive Chat](https://github.com/pancakes-labs/astrbot_plugin_proactive_chat)
(`astrbot_plugin_proactive_chat`). It does **not** modify that plugin: when a conversation
hits a closing keyword ("good night", "I'm going to sleep", ...), it removes the pending
proactive-message schedule for that session — so saying goodnight actually means goodnight.

---

## What it does

- Listens on `on_decorating_result` (before the reply is sent) and `after_message_sent`.
- Matches closing keywords against the user message and, optionally, the bot reply.
- Asks Proactive Chat to cancel its auto-trigger timer, remove pending APScheduler jobs,
  clear the persisted schedule fields, and `save_data()` so a restart cannot resurrect
  the "ghost schedule".
- Retries a few times, because Proactive Chat cancels **and reschedules** whenever the
  user sends a message; a late reschedule must be cleared again.

It never blocks, rewrites, or annotates the reply itself.

---

## Install

```bash
cd <AstrBot data dir>/data/plugins
git clone https://github.com/indev-viewer/quiet-close.git
```

Reload the plugin in the AstrBot WebUI (or restart AstrBot). `main.py` and
`metadata.yaml` must sit directly in `data/plugins/quiet-close/`.

Requirements: AstrBot 4.x, Python 3.10+, and (practically) Proactive Chat 1.3.x.

---

## Configuration

| Key | Type | Default | Description |
|---|---|---|---|
| `enabled` | bool | `true` | Master switch |
| `keywords` | string | see below | Closing words; comma-separated in `contains` mode, one regex per line in `regex` mode |
| `match_mode` | string | `contains` | `contains` or `regex` |
| `private_only` | bool | `true` | Only act in private chats |
| `scan_bot_reply` | bool | `true` | Also match the bot's reply text |
| `cooldown_seconds` | int | `60` | Minimum seconds between two cleanups for the same session; `0` disables |
| `retry_rounds` | int | `2` | Extra cleanup rounds (0-5) |
| `retry_interval_seconds` | float | `2.0` | Delay between rounds |
| `persist_clear` | bool | `true` | Save Proactive Chat data right after clearing |

Default keywords:

```
睡了,睡觉,晚安,不聊了,先这样,我不说话了,下线,去睡了,困了,我睡了,晚安啦
```

For fewer false positives, use `regex` mode and anchor to the start of the message:

```json
"match_mode": "regex",
"keywords": "^(晚安|睡了|睡觉了|不聊了|先这样|下线了|去睡了|我睡了)\n晚安啦"
```

---

## Notes & caveats

1. **It cancels schedules, not messages.** A message already sent or being generated
   cannot be recalled.
2. **It is useless without Proactive Chat.** Without it the plugin runs silently and logs
   one warning.
3. **It relies on public attributes of Proactive Chat**, not a stable ABI.
   Missing methods are skipped (no crash); a major upstream refactor may require an update here.
4. **Keywords are intentionally broad.** `困了` / `睡觉` also match "我不困了" or
   "刚睡了一觉". Prefer anchored regex over deleting keywords.
5. **`persist_clear` should stay on.** Otherwise a restart restores the ghost schedule.
6. **Group chats are skipped by default**; group silence logic belongs to Proactive Chat.
7. **No network access, no telemetry**, no external files written except Proactive Chat's
   own persisted data (via its `storage_service`).
8. **Uninstalling is safe.** Nothing outside this plugin is modified.

See [README.md](README.md) (Chinese) for the full walkthrough, sequence diagram,
log reference and troubleshooting.

---

## Development

```bash
pip install ruff pytest
ruff check .
pytest -q
```

`matching.py` contains the pure matching logic and has no AstrBot dependency,
so it can be unit-tested in isolation.

---

## License

MIT © 2026 indev-viewer. See [LICENSE](LICENSE).
