# quiet-close · 安静收尾

<img src="logo.png" width="120" alt="quiet-close logo">

> 你已经说了「晚安」，她却还在按自己的节奏准备下一条主动消息。
> 这个插件做的事很简单：**听见收尾语，把那一条排程清掉。**

[![AstrBot](https://img.shields.io/badge/AstrBot-%E2%89%A54.x-4B8BBE)](https://github.com/AstrBotDevs/AstrBot)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-1.0.0-blue.svg)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-pytest-informational)](tests)

`quiet-close` 是 [Proactive Chat（主动消息）](https://github.com/pancakes-labs/astrbot_plugin_proactive_chat)
的辅助插件，不是它的分支、也不修改它。它只做一件事：当会话里出现收尾语时，
把主动消息插件为这个会话排好的**待发任务**清干净，避免「说完晚安，又被连发几条」。

---

## 目录

- [效果](#效果)
- [特性](#特性)
- [安装](#安装)
- [配置](#配置)
- [工作原理](#工作原理)
- [注意事项](#注意事项)
- [日志速查](#日志速查)
- [兼容性](#兼容性)
- [开发](#开发)
- [致谢与许可](#致谢与许可)

---

> 开发者的话：
> 
> 第一次把自己的东西放到 GitHub 上，说实话有点紧张。
> 
> 我是INDEV-VIA，一个爱好在闲得慌的时候捣鼓插件的人。平时就爱折腾机器人：装插件、调配置，遇到不顺手的地方，索性自己写一个。
> 
> quiet- close-for-proactive-chat 就是 这么来的——还是得感谢proactive-chat的作者DBJD-CR做的插件，他让我突然有自己做一个插件的想法。
> 
> 首先声明我对代码一窍不通，我的专业和写代码不沾边，代码都是AI写的，说实话要是没有AI我根本就没有做插件的想法，因为它太难了。
> 
> 如果你也在用 AstrBot 和 Proactive Chat，希望这个小插件能帮你睡个安稳觉，也希望各位帅哥，绅士，小姐，义父点个star关照一下（如果你觉得做的好的话）(ˉ▽￣～)

---

## 效果

**装之前**

```
你：今天好累，我先睡了，晚安
她：晚安，好好休息～
（30 分钟后，你手机又亮了）
她：睡了吗？
（再过一会儿）
她：突然想到白天那件事……
```

**装之后**

```
你：今天好累，我先睡了，晚安
她：晚安，好好休息～
（安静。这个会话的主动消息排程已经被清掉）
（第二天你主动开口时，主动消息插件自己会重新排程）
```

插件**不会**阻止她回复你这一条消息，也**不会**修改回复内容；
它只取消「还没到点的下一条主动消息」。

---

## 特性

- **双时机 + 多轮清理**：回复生成时清一次、消息发出后补一次，
  再按间隔重试若干轮，专治主动消息插件「取消 + 重排」留下的幽灵任务。
- **落盘清理**：清掉内存里的排程字段后立刻 `save_data()`，
  重启 AstrBot 不会再把任务「恢复」回来。
- **两种匹配方式**：`contains`（包含）与 `regex`（正则），
  后者可以用 `^(晚安|睡了)` 收紧到句首，减少误伤。
- **只处理私聊（默认）**：群聊里互相道晚安太常见；群聊逻辑留给主动消息插件自己。
- **零第三方依赖**：只用 AstrBot 自带能力，无网络请求、无外部服务。
- **不 import 对方内部模块**：只通过 `scheduler_service` / `scheduler` /
  `session_data` / `storage_service` 等公开属性交互，对方升级时最多降级，不会拖崩 AstrBot。
- **出问题能看日志**：命中、清理、找不到实例，各有明确日志行。

---

## 安装

### 方式一：手动放到插件目录（推荐）

```bash
cd <AstrBot 数据目录>/data/plugins
git clone https://github.com/indev-viewer/quiet-close.git
```

然后在 AstrBot WebUI → 插件管理里重载插件，或重启 AstrBot。

### 方式二：下载 ZIP

在 GitHub 页面点 `Code → Download ZIP`，解压到 `data/plugins/quiet-close/`
（确保 `main.py`、`metadata.yaml` 直接位于该目录下，不要多套一层文件夹），
再重载插件。

> **目录名建议保持 `quiet-close`**：AstrBot 按目录名 import 插件模块，
> `metadata.yaml` 里的 `name` 决定插件在列表里显示的身份。两者不必强行一致，
> 但保持一致最省心。

### 依赖要求

| 依赖 | 说明 |
|---|---|
| AstrBot | 4.x（用到 `on_decorating_result` / `after_message_sent` 钩子） |
| Proactive Chat | `astrbot_plugin_proactive_chat`，建议 1.3.x；不装也能运行，只是不会做任何事 |
| Python | 3.10+（AstrBot 自带环境即可） |

---

## 配置

在 WebUI → 插件管理 → quiet-close → 配置中修改，字段说明如下：

| 配置项 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `enabled` | bool | `true` | 总开关 |
| `keywords` | string | 见下 | 触发词。`contains` 模式用逗号分隔；`regex` 模式按行填写正则 |
| `match_mode` | string | `contains` | `contains` 或 `regex`（大小写不敏感） |
| `private_only` | bool | `true` | 只处理私聊 |
| `scan_bot_reply` | bool | `true` | 机器人的回复也参与匹配（角色自己说晚安也算） |
| `cooldown_seconds` | int | `60` | 同一会话两次触发的最小间隔；`0` 表示不限制 |
| `retry_rounds` | int | `2` | 额外清理轮数（0-5），默认共 3 轮 |
| `retry_interval_seconds` | float | `2.0` | 每轮间隔秒数 |
| `persist_clear` | bool | `true` | 清理后立刻保存主动消息数据，防止重启后幽灵任务复活 |

默认关键词：

```
睡了,睡觉,晚安,不聊了,先这样,我不说话了,下线,去睡了,困了,我睡了,晚安啦
```

### 推荐：用正则收紧匹配

默认 `contains` 很省事，但「我不困了」「刚才睡了一觉」这类句子也会命中。
如果你只希望在**明确道晚安**时触发，可以这样配：

```json
"match_mode": "regex",
"keywords": "^(晚安|睡了|睡觉了|不聊了|先这样|下线了|去睡了|我睡了)\n晚安啦"
```

- 每行一条正则，`^` 锚定句首，能过滤掉「我不困了」这种否定句；
- 一行里可以写多个候选，用 `|` 连接；
- 写错的正则会被跳过（日志 debug 里可见），不会让插件崩溃。

---

## 工作原理

```mermaid
sequenceDiagram
    participant U as 用户
    participant AB as AstrBot
    participant QC as quiet-close
    participant PC as Proactive Chat

    U->>AB: 「晚安，我先睡了」
    AB->>PC: on_friend_message（主动消息先取消旧任务并重排下一条）
    AB->>QC: on_decorating_result
    QC->>QC: 命中收尾语 → 开始 3 轮清理
    QC->>PC: cancel_all_related_auto_triggers(umo)
    QC->>PC: scheduler.remove_job(umo) / purge_related_jobs(umo)
    QC->>PC: data_lock + clear_session_schedule_state(umo)
    QC->>PC: storage_service.save_data()（落盘，防重启复活）
    AB-->>U: 发送这条回复（内容不动）
    AB->>QC: after_message_sent（补偿再清一次）
    QC->>PC: 同上（剩余轮次按间隔执行）
```

关键点：

1. **为什么不只清一次？** 主动消息插件在收到用户消息时，会先取消旧任务、
   再按随机间隔排下一条。这个「重排」可能发生在你这条回复生成之后，
   所以清理必须晚一点、多来几轮。
2. **为什么要 `save_data()`？** 主动消息在启动时会从持久化数据恢复任务。
   只改内存不落盘，重启后任务会「复活」——这正是很多同类补丁的坑。
3. **为什么不改消息内容？** 收尾是你和角色之间的事，插件只负责安静，
   不该替角色说话，也不该在你的回复后面加提示。

---

## 注意事项

这一节建议先读完再改配置。

1. **它不拦消息，只清排程。**
   已经发出或正在生成的消息收不回来；本插件只影响「还没到点的下一条主动消息」。

2. **必须装并启用 Proactive Chat 才有意义。**
   没装时插件会正常运行但不做事；日志里会出现一次
   `没找到可用的 Proactive Chat 实例` 的提示（只提示一次，不刷屏）。

3. **依赖的是对方的公开接口，不是稳定 ABI。**
   主动消息大版本升级（例如方法签名改成别的名字）时，清理可能失效。
   本插件对方法缺失做了降级处理，不会因此崩溃；失效时先看日志里的 debug 行。

4. **关键词默认偏宽，容易误伤。**
   `困了`、`睡觉` 这类词在「我不困了」「刚睡了一觉」里也会命中。
   如果觉得触发太频繁，优先改用 `regex` 模式加 `^` 锚定，而不是把关键词删光。

5. **冷却不是防抖的全部。**
   `cooldown_seconds` 只限制「同一会话 60 秒内只触发一次」；
   如果你连续发多条不同内容，可能每条都触发一次清理——这通常无害，
   只是会多打几行 info 日志。

6. **群聊默认不处理。**
   如果你把 `private_only` 关掉，群聊里任何一句「晚安」都会触发清理；
   这可能和主动消息插件的群沉默计时器互相打架，除非你清楚后果，否则别关。

7. **`persist_clear` 一般不要关。**
   关掉后清理只改内存，AstrBot 重启时主动消息会从旧数据恢复排程，
   表现为「明明说过晚安，第二天早上又收到一条」。

8. **插件不联网、不写外部文件。**
   唯一写入的是主动消息插件自己的持久化数据（通过它的 `storage_service`）。
   不做遥测、不收集任何消息内容。

9. **停用/卸载本插件是安全的。**
   它不修改 AstrBot 核心，也不改 Proactive Chat 的代码；卸载后行为回到装之前。
   已经清掉的排程不会因为你卸载而回来。

10. **多实例/多平台。**
    插件会遍历所有 name/desc 含 `proactive_chat` 或 `主动消息` 的插件实例；
    同一份配置下的多个平台会话互不影响（按 `unified_msg_origin` 区分）。

---

## 日志速查

| 日志 | 含义 |
|---|---|
| `[quiet_close] 检测到收尾语「晚安」…` | 识别成功，开始清理 |
| `[quiet_close] 收尾语「晚安」已处理：… N 轮清理中 M 轮生效` | 清理流程结束（N/M 为实际轮次） |
| `[quiet_close] 没找到可用的 Proactive Chat 实例…` | 主动消息没装/没启用/版本不兼容，本次跳过 |
| `[quiet_close] 保存主动消息持久化数据失败: …` | 落盘失败（权限/磁盘问题），清理仍然发生在内存里 |
| `[quiet_close] 处理回复时出错: …` | 钩子内部异常，已吞掉，不影响发消息；带 debug 堆栈 |

想看更细的过程，把 AstrBot 日志级别调到 `DEBUG`。

---

## 兼容性

| 环境 | 状态 |
|---|---|
| AstrBot 4.x + Proactive Chat 1.3.x | 已按该版本接口实现（`cancel_all_related_auto_triggers` / `purge_related_jobs` / `clear_session_schedule_state`） |
| 没有 Proactive Chat | 可运行，不做事，日志提示一次 |
| 群聊 | 默认跳过 |
| Python 3.10 / 3.11 / 3.12 | CI 覆盖语法与单测 |

已知限制：

- 只认文本消息；纯图片、语音不会触发（主动消息插件本身也只处理文本链）。
- 如果主动消息插件把排程改到其他存储（例如换掉 `session_data` 结构），
  本插件需要跟着更新。

---

## 开发

```bash
git clone https://github.com/indev-viewer/quiet-close.git
cd quiet-close
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install ruff pytest
ruff check .
pytest -q
```

匹配逻辑在 [`matching.py`](matching.py)，是纯函数、不依赖 AstrBot，
可以单独测试；事件钩子在 [`main.py`](main.py)。

仓库结构：

```
quiet-close/
├── main.py              # 插件入口与事件钩子
├── matching.py          # 关键词解析/匹配（纯函数）
├── metadata.yaml        # 插件元数据
├── _conf_schema.json    # WebUI 配置 schema
├── tests/               # pytest 单元测试
├── .github/workflows/   # CI（ruff + pytest）
├── README.md / README_EN.md
├── CHANGELOG.md
├── logo.png             # 插件图标（AstrBot 插件市场展示）
├── pyproject.toml       # ruff / pytest 配置
├── requirements.txt     # 无第三方依赖（占位说明）
└── LICENSE
```

---

## 致谢与许可

- 灵感与接口来自 [Proactive Chat](https://github.com/pancakes-labs/astrbot_plugin_proactive_chat)
  （作者 DBJD-CR 与贡献者）。本插件不包含其代码，仅调用其公开方法。
- 基于 [AstrBot](https://github.com/AstrBotDevs/AstrBot) 插件体系。
- 本项目以 [MIT License](LICENSE) 发布，作者 **indev-viewer**。

> 如果这个插件帮你换回了一个安静的夜晚，欢迎点个 Star。
