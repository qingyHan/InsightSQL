"""llm_json `extract_json_payload` 与 `_repair_truncated_json_object` 单测覆盖。

LLM 输出的 JSON 经常带 markdown fence、前缀文字或被 token 限制截断；
该模块负责把这些"脏"输出还原为可用 dict。本测试覆盖：

- markdown fence (` ```json ... ``` ` / ` ``` ... ``` `) 剥离
- 前后干扰文本中提取 JSON 对象
- 截断 JSON 修复（`{...} comma` → `{...}` 安全切点）
- 空字符串 / 非 JSON / 非 dict 输入回 None
"""

from __future__ import annotations

from app.utils.llm_json import extract_json_payload

# ---------------------------------------------------------------------------
# 直接 JSON 解析
# ---------------------------------------------------------------------------


def test_direct_json_object() -> None:
    assert extract_json_payload('{"a": 1, "b": "x"}') == {"a": 1, "b": "x"}


def test_empty_string_returns_none() -> None:
    assert extract_json_payload("") is None
    assert extract_json_payload("   ") is None


def test_invalid_json_returns_none() -> None:
    assert extract_json_payload("not json at all") is None


def test_non_dict_top_level_returns_none() -> None:
    """top-level array 直接 json.loads 不进 dict 分支，但内部包含的 array 可被发现。"""
    # 顶层 array 不返回（因为 _try_load_json_object 只接受 dict）
    assert extract_json_payload("[1, 2, 3]") is None


def test_nested_object_inside_array_is_found_via_brace_scan() -> None:
    """``[{"a": 1}, {"b": 2}]`` 直接 json.loads 是 list 不通过；brace-scan 走 { } 配对找到第一个 dict。"""
    result = extract_json_payload('[{"a": 1}, {"b": 2}]')
    assert result == {"a": 1}


# ---------------------------------------------------------------------------
# Markdown fence 剥离
# ---------------------------------------------------------------------------


def test_markdown_fence_with_lang_tag() -> None:
    raw = '```json\n{"a": 1}\n```'
    assert extract_json_payload(raw) == {"a": 1}


def test_markdown_fence_no_lang_tag() -> None:
    raw = '```\n{"a": 1}\n```'
    assert extract_json_payload(raw) == {"a": 1}


def test_markdown_fence_only_opener() -> None:
    """只剥离开头 ``` 行，没有结尾 fence 也应能解析。"""
    raw = '```json\n{"a": 1}'
    assert extract_json_payload(raw) == {"a": 1}


# ---------------------------------------------------------------------------
# 前缀文字 / 后缀文字 提取
# ---------------------------------------------------------------------------


def test_extracts_object_after_prefix_text() -> None:
    raw = '解释一下：{"intent": "query", "metric": "GMV"}'
    assert extract_json_payload(raw) == {"intent": "query", "metric": "GMV"}


def test_extracts_object_with_trailing_text() -> None:
    raw = '{"intent": "query"} ←这是 JSON 输出'
    assert extract_json_payload(raw) == {"intent": "query"}


def test_extracts_first_object_when_multiple_present() -> None:
    """多个 JSON 对象时返回第一个（brace-scan 命中即返回）。"""
    raw = '答案：{"a": 1} 还有 {"b": 2}'
    assert extract_json_payload(raw) == {"a": 1}


# ---------------------------------------------------------------------------
# 字符串内含括号不影响计数
# ---------------------------------------------------------------------------


def test_braces_inside_strings_do_not_break_depth_counting() -> None:
    """字符串字面量内的 ``{`` ``}`` 不应被当作结构 token。"""
    raw = '{"sql": "SELECT a FROM t WHERE x = {1}"}'
    assert extract_json_payload(raw) == {"sql": "SELECT a FROM t WHERE x = {1}"}


def test_escaped_quotes_inside_string_handled() -> None:
    raw = r'{"note": "包含 \"嵌套\" 引号"}'
    assert extract_json_payload(raw) == {"note": '包含 "嵌套" 引号'}


# ---------------------------------------------------------------------------
# 截断 JSON 修复 (_repair_truncated_json_object 间接覆盖)
# ---------------------------------------------------------------------------


def test_truncated_object_repaired_at_last_safe_comma() -> None:
    """LLM 在生成中间被 token 限制截断；修复策略：截到上一个顶层逗号补 ``}``。"""
    truncated = '{"intent": "query", "metric": "GMV", "broken_field": "未完成 val'
    parsed = extract_json_payload(truncated)
    assert parsed is not None
    assert parsed["intent"] == "query"
    assert parsed["metric"] == "GMV"
    assert "broken_field" not in parsed


def test_truncated_object_no_safe_cut_returns_none_via_repair() -> None:
    """无逗号的截断（仅一个字段且未完成）应返回 None（修复点找不到）。"""
    truncated = '{"intent": "qu'
    # 直接 json.loads 失败，repair 找不到 safe_cut → None；brace-scan 也找不到匹配的 ``}``
    assert extract_json_payload(truncated) is None


def test_truncated_object_with_nested_repair() -> None:
    """嵌套对象未闭合时 repair 应在外层最近的安全逗号截断。"""
    truncated = '{"a": 1, "nested": {"x": 2'
    # 顶层 stack=["{"]，最后逗号在 index 8（"a": 1, ←）；切到 ``{"a": 1`` + ``}`` 解析成功
    parsed = extract_json_payload(truncated)
    assert parsed is not None
    assert parsed == {"a": 1}


# ---------------------------------------------------------------------------
# 数组括号也走 brace-scan
# ---------------------------------------------------------------------------


def test_array_only_payload_with_dict_inside_returns_first_dict() -> None:
    raw = "前缀 [{\"a\": 1}, {\"b\": 2}]"
    assert extract_json_payload(raw) == {"a": 1}


def test_unbalanced_braces_returns_none() -> None:
    """``{`` 没有匹配 ``}`` 且无内部 dict 时返回 None。"""
    assert extract_json_payload("{ no closing brace") is None
