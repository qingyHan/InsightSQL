"""Token estimator 单元测试（覆盖 ASCII / CJK / 混合场景）。"""

from __future__ import annotations

from app.utils.token_estimator import estimate_tokens


def test_empty_returns_one() -> None:
    assert estimate_tokens("") == 1


def test_ascii_english_close_to_len_over_4() -> None:
    text = "the quick brown fox jumps over the lazy dog"
    # 43 字符 → 43/4 ≈ 10
    assert 9 <= estimate_tokens(text) <= 12


def test_cjk_chinese_higher_than_ascii_heuristic() -> None:
    text = "查询最近三十天各门店营收情况"  # 14 CJK 字符
    est = estimate_tokens(text)
    # 14 * 1.5 = 21；远高于 14/4=3
    assert est >= 15


def test_mixed_content_between_pure_ascii_and_pure_cjk() -> None:
    cn_only = estimate_tokens("最近三十天营收")  # 7 CJK → 10+
    en_only = estimate_tokens("last 30 days revenue")  # 20 ASCII → 5
    mixed = estimate_tokens("SELECT revenue FROM store WHERE 最近三十天")
    assert mixed > en_only
    assert mixed < cn_only + en_only + 2


def test_dict_payload_is_json_serialized() -> None:
    payload = {"question": "门店营收", "table": "sales_fact"}
    est = estimate_tokens(payload)
    assert est >= 5


def test_never_below_one() -> None:
    assert estimate_tokens({}) >= 1
    assert estimate_tokens(None) >= 1


def test_full_width_punctuation_counted_as_cjk() -> None:
    # 全角中文标点应该按 CJK 计
    assert estimate_tokens("门店、渠道、品类") > estimate_tokens("store,channel,cat")


def test_cjk_extension_a_characters_count_as_cjk() -> None:
    """CJK 扩展 A 区（U+3400 ~ U+4DBF）字符按 CJK 计费（古汉字等）。"""
    text = "㐀㐁㐂㐃㐄"  # 5 chars in CJK Extension A
    # 5 * 1.5 = 7.5 → int(7.5) = 7
    assert estimate_tokens(text) == 7


def test_japanese_kana_counted_as_cjk() -> None:
    """平假名 / 片假名（U+3040 ~ U+30FF）按 CJK 计。"""
    text = "あいうえお"  # 5 平假名
    assert estimate_tokens(text) == 7  # 5 * 1.5 = 7.5 → 7


def test_korean_hangul_counted_as_cjk() -> None:
    """韩文音节块（U+AC00 ~ U+D7AF）按 CJK 计。"""
    text = "안녕하세요"  # 5 韩文
    assert estimate_tokens(text) == 7


def test_other_non_ascii_uses_2_chars_per_token() -> None:
    """既非 ASCII 也非 CJK 的字符（如阿拉伯文、俄文）按 2 chars/token。"""
    text = "Здравствуй"  # 10 西里尔字符 → 5 token
    assert estimate_tokens(text) == 5
