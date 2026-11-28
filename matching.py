"""关键词解析与匹配。

放在单独模块里，是为了让这一层保持「纯函数、零依赖」：
- 不 import astrbot，可以直接跑单元测试（见 tests/test_matching.py）；
- 规则改动不会牵连事件钩子，排查问题时可以先单独验证匹配逻辑。
"""

from __future__ import annotations

import re
import unicodedata

DEFAULT_KEYWORDS = "睡了,睡觉,晚安,不聊了,先这样,我不说话了,下线,去睡了,困了,我睡了,晚安啦"

# contains 模式下允许的常见分隔符（全角/半角标点、换行、制表符）。
_SPLIT_RE = re.compile(r"[,，、;；\n\r\t]+")


def normalize_text(text: str) -> str:
    """把文本归一化后再比较。

    NFKC 会把全角字母/数字/标点折成半角（“晚安！”→“晚安!”），
    去掉零宽字符，最后转小写。这样中英文混输、输入法全角标点都不会漏判。
    """
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", str(text))
    return normalized.replace("\u200b", "").replace("\ufeff", "").strip().lower()


def parse_keywords(raw: str, mode: str = "contains") -> list[str]:
    """把配置里的关键词字符串拆成列表。

    - contains 模式：按逗号、顿号、分号、换行拆分；
    - regex 模式：只按行拆分（正则里可能含有逗号，不能按逗号切）。
    """
    if not raw:
        return []
    if str(mode).strip().lower() == "regex":
        return [line.strip() for line in str(raw).splitlines() if line.strip()]
    return [item.strip() for item in _SPLIT_RE.split(str(raw)) if item.strip()]


def match_keyword(text: str, keywords: list[str], mode: str = "contains") -> str:
    """返回命中的关键词/正则（没命中返回空串）。"""
    if not text or not keywords:
        return ""
    normalized = normalize_text(text)
    if not normalized:
        return ""

    if str(mode).strip().lower() == "regex":
        for pattern in keywords:
            try:
                if re.search(pattern, normalized):
                    return pattern
            except re.error:
                # 用户写坏的正则不该让整个钩子挂掉，跳过即可。
                continue
        return ""

    for keyword in keywords:
        probe = normalize_text(keyword)
        if probe and probe in normalized:
            return keyword
    return ""
