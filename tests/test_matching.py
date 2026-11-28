"""matching.py 的纯函数测试：不依赖 AstrBot。"""

from __future__ import annotations

from matching import (
    DEFAULT_KEYWORDS,
    match_keyword,
    normalize_text,
    parse_keywords,
)


def test_parse_contains_variants():
    raw = "晚安, 睡了，不聊了、先这样；下线\n困了"
    assert parse_keywords(raw) == ["晚安", "睡了", "不聊了", "先这样", "下线", "困了"]


def test_parse_contains_ignores_empty_items():
    assert parse_keywords(" , 晚安 ,, ") == ["晚安"]


def test_parse_regex_keeps_lines_with_commas():
    raw = "^(晚安|睡了|不聊了)\n^byebye, ok?"
    assert parse_keywords(raw, mode="regex") == ["^(晚安|睡了|不聊了)", "^byebye, ok?"]


def test_parse_mode_is_case_insensitive():
    assert parse_keywords("晚安\n睡了", mode="REGEX") == ["晚安", "睡了"]


def test_normalize_fullwidth_and_zero_width():
    assert normalize_text("ＧＯＯＤ\u200b") == "good"
    assert normalize_text("  晚安！ ") == "晚安!"


def test_match_contains_hits_chinese_closer():
    keywords = parse_keywords(DEFAULT_KEYWORDS)
    assert match_keyword("我先睡了，晚安", keywords) == "睡了"
    assert match_keyword("今天不聊了", keywords) == "不聊了"


def test_match_contains_misses_plain_text():
    keywords = parse_keywords(DEFAULT_KEYWORDS)
    assert match_keyword("今天天气不错", keywords) == ""


def test_match_contains_normalizes_fullwidth():
    assert match_keyword("ＧＯＯＤ ＮＩＧＨＴ", ["good night"]) == "good night"


def test_match_regex_anchors_avoid_false_positive():
    keywords = parse_keywords("^(晚安|睡了|不聊了)", mode="regex")
    assert match_keyword("晚安啦", keywords, mode="regex") == "^(晚安|睡了|不聊了)"
    assert match_keyword("我不困了，还不想睡", keywords, mode="regex") == ""


def test_match_regex_skips_invalid_pattern_and_keeps_trying():
    assert match_keyword("晚安", ["(unclosed", "晚安"], mode="regex") == "晚安"


def test_match_empty_inputs():
    assert match_keyword("", ["晚安"]) == ""
    assert match_keyword("晚安", []) == ""
    assert match_keyword("晚安", ["  "]) == ""
