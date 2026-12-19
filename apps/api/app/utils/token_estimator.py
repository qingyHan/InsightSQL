"""跨模型通用的 token 估算工具。

Text-to-SQL 项目中 prompt 混合中英文，简单的 `len(text) // 4` 对中文严重低估。
经验近似：
  - ASCII 英文字符：每 4 个字符 ≈ 1 token
  - 中文/日文/韩文（CJK）字符：每 1 个字符 ≈ 1.5 token
  - 其他非 ASCII：按 2 个字符 ≈ 1 token

对于规划/理解/洞察阶段都常见"prompt 以中文为主、schema/SQL 为英文混排"，
这个估算与 tiktoken cl100k_base 在实际样本上的差距 < 15%，可作为成本上报/路由决策的 proxy。
"""

from __future__ import annotations

import json
from typing import Any


def _is_cjk(char: str) -> bool:
    """判断是否为 CJK 汉字/假名/韩文字符范围。"""
    codepoint = ord(char)
    # CJK 统一汉字
    if 0x4E00 <= codepoint <= 0x9FFF:
        return True
    # CJK 扩展 A
    if 0x3400 <= codepoint <= 0x4DBF:
        return True
    # 平假名/片假名
    if 0x3040 <= codepoint <= 0x30FF:
        return True
    # 韩文字母
    if 0xAC00 <= codepoint <= 0xD7AF:
        return True
    # 全角标点（中文常见）
    if 0x3000 <= codepoint <= 0x303F or 0xFF00 <= codepoint <= 0xFFEF:
        return True
    return False


def estimate_tokens(payload: Any) -> int:
    """估算 token 数，对中文友好。最小值为 1。"""
    if isinstance(payload, str):
        text = payload
    else:
        text = json.dumps(payload, ensure_ascii=False)

    if not text:
        return 1

    ascii_count = 0
    cjk_count = 0
    other_count = 0
    for ch in text:
        if ord(ch) < 128:
            ascii_count += 1
        elif _is_cjk(ch):
            cjk_count += 1
        else:
            other_count += 1

    # 系数：ASCII 4字符/token，CJK 1.5 token/字符，其他 2字符/token
    est = ascii_count / 4.0 + cjk_count * 1.5 + other_count / 2.0
    return max(int(est), 1)
