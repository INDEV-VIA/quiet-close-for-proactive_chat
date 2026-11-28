"""验证带连字符的目录名能被 AstrBot 的加载方式导入。

AstrBot 用 `__import__("data.plugins.<目录名>.main")` 加载插件，
本仓库目录名取 `quiet-close`（带连字符）。这里用虚拟包模拟同样的
包层级，把 `__path__` 指向仓库根目录，端到端走一遍导入路径。
"""

from __future__ import annotations

import importlib
import sys
import types

import pytest
from conftest import ROOT

PACKAGE_CHAIN = ("data", "data.plugins", "data.plugins.quiet-close")


@pytest.fixture()
def hyphen_package():
    """临时注册 data.plugins.quiet-close 虚拟包，测试后清理。"""
    saved = {name: sys.modules.get(name) for name in PACKAGE_CHAIN}
    created: list[str] = []
    parent = None

    for name in PACKAGE_CHAIN:
        module = types.ModuleType(name)
        module.__path__ = [str(ROOT)] if name == PACKAGE_CHAIN[-1] else []  # type: ignore[attr-defined]
        if parent is not None:
            setattr(parent, name.rsplit(".", 1)[-1], module)
        sys.modules[name] = module
        created.append(name)
        parent = module

    yield

    for name in reversed(created):
        sys.modules.pop(name, None)
        original = saved[name]
        if original is not None:
            sys.modules[name] = original


def test_plugin_imports_from_hyphenated_package(hyphen_package):
    module = importlib.import_module("data.plugins.quiet-close.main")

    assert hasattr(module, "QuietClosePlugin")
    assert hasattr(module.QuietClosePlugin, "on_decorating_result")
    assert hasattr(module.QuietClosePlugin, "on_after_message_sent")
    # 相对导入 `from .matching import ...` 也必须解析到仓库根目录的 matching
    assert module.match_keyword("晚安", ["晚安"]) == "晚安"
