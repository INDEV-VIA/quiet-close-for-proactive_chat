"""pytest 公共配置：把仓库根目录加入 sys.path，并始终打 astrbot 桩。

- 测试只验证本插件自己的逻辑，不需要真实 AstrBot 运行环境。
- 若环境里恰好装了 AstrBot，也仍然使用桩：避免真实装饰器注册、事件总线
  初始化等副作用让测试结果随环境漂移。桩刻意保持在「最小可导入」级别。
"""

from __future__ import annotations

import logging
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _install_astrbot_stub() -> None:
    """安装最小 astrbot 桩（幂等）。"""
    if getattr(sys.modules.get("astrbot"), "__quiet_close_stub__", False):
        return

    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    api.logger = logging.getLogger("astrbot-stub")
    api.star = types.SimpleNamespace(Star=type("Star", (), {}), Context=object)
    api.AstrBotConfig = dict

    filter_stub = types.ModuleType("astrbot.api.event.filter")

    def _decorator(**_: object):
        def wrapper(func):
            return func

        return wrapper

    filter_stub.on_decorating_result = _decorator
    filter_stub.after_message_sent = _decorator
    filter_stub.command = _decorator
    filter_stub.event_message_type = _decorator

    event = types.ModuleType("astrbot.api.event")
    event.AstrMessageEvent = type("AstrMessageEvent", (), {})
    event.filter = filter_stub
    event.MessageChain = type("MessageChain", (), {})
    event.MessageEventResult = type("MessageEventResult", (), {})

    astrbot.api = api
    astrbot.api.event = event
    astrbot.__quiet_close_stub__ = True

    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api
    sys.modules["astrbot.api.event"] = event
    sys.modules["astrbot.api.event.filter"] = filter_stub


_install_astrbot_stub()


def load_plugin_module():
    """把仓库当作一个包加载 main.py，返回 (module, matching)。

    插件在 AstrBot 里是以包内模块加载的（`from .matching import ...`），
    这里用同样的方式加载，保证相对导入路径也被测到。
    """
    import importlib.util

    pkg_name = "quiet_close_repo"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(ROOT)]  # type: ignore[attr-defined]
        sys.modules[pkg_name] = pkg

    module_name = f"{pkg_name}.main"
    if module_name in sys.modules:
        return sys.modules[module_name]

    spec = importlib.util.spec_from_file_location(module_name, ROOT / "main.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module
