"""仓库元数据与配置 schema 的静态检查（不依赖 PyYAML）。"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_META = ("name", "desc", "version", "author")
VALID_SCHEMA_TYPES = {"bool", "int", "float", "string", "text", "list", "object", "file"}


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _top_level_yaml(text: str) -> dict[str, str]:
    """只取 `key: value` 形式的顶层字段，够本仓库使用。"""
    data: dict[str, str] = {}
    for line in text.splitlines():
        if not line or line[0].isspace() or line.lstrip().startswith("#"):
            continue
        match = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if match:
            data[match.group(1)] = match.group(2).strip()
    return data


def test_metadata_has_required_fields_as_nonempty_strings():
    meta = _top_level_yaml(_read("metadata.yaml"))
    for key in REQUIRED_META:
        assert key in meta, f"metadata.yaml 缺少必填字段 {key}"
        assert isinstance(meta[key], str) and meta[key], f"{key} 必须是非空字符串"


def test_metadata_identity():
    meta = _top_level_yaml(_read("metadata.yaml"))
    assert meta["name"] == "quiet-close"
    assert meta["author"] == "indev-viewer"
    assert "安静收尾" in meta["display_name"]
    assert meta["repo"] == "https://github.com/indev-viewer/quiet-close"
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.-]+)?", meta["version"])


def test_metadata_has_tags():
    text = _read("metadata.yaml")
    assert re.search(r"^tags:\s*$", text, re.MULTILINE)
    assert "主动消息" in text


def test_no_legacy_author_left_in_shipped_text():
    for name in ("metadata.yaml", "README.md", "README_EN.md", "main.py"):
        assert "大肥鱼" not in _read(name), f"{name} 里还留着旧作者名"


def test_schema_is_valid_json_and_typed():
    schema = json.loads(_read("_conf_schema.json"))
    assert isinstance(schema, dict) and schema

    for key, item in schema.items():
        assert isinstance(item, dict), f"{key} 必须是对象"
        assert item.get("type") in VALID_SCHEMA_TYPES, f"{key} 的 type 非法: {item.get('type')}"
        assert isinstance(item.get("description"), str) and item["description"]
        assert "default" in item, f"{key} 缺少 default"
        assert isinstance(item.get("hint"), str) and item["hint"], f"{key} 缺少 hint"

        default = item["default"]
        kind = item["type"]
        if kind == "bool":
            assert isinstance(default, bool), f"{key} 的默认值应为 bool"
        elif kind == "int":
            assert isinstance(default, int) and not isinstance(default, bool), (
                f"{key} 的默认值应为 int"
            )
        elif kind == "float":
            assert isinstance(default, (int, float)) and not isinstance(default, bool), (
                f"{key} 的默认值应为数字"
            )
        elif kind in {"string", "text"}:
            assert isinstance(default, str), f"{key} 的默认值应为字符串"


def test_schema_covers_documented_switches():
    schema = json.loads(_read("_conf_schema.json"))
    expected = {
        "enabled",
        "keywords",
        "match_mode",
        "private_only",
        "scan_bot_reply",
        "cooldown_seconds",
        "retry_rounds",
        "retry_interval_seconds",
        "persist_clear",
    }
    assert expected <= set(schema)


def test_default_keywords_still_cover_common_closers():
    schema = json.loads(_read("_conf_schema.json"))
    keywords = schema["keywords"]["default"]
    for word in ("晚安", "睡了", "不聊了", "下线"):
        assert word in keywords
