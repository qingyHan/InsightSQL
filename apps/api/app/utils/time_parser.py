from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import get_settings

_CN_NUM_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


LOCAL_TZ = ZoneInfo("Asia/Shanghai")


def now_local() -> datetime:
    return datetime.now(tz=LOCAL_TZ)


def resolve_local_today() -> date:
    reference_date = get_settings().reference_date
    if reference_date is not None:
        return reference_date
    return now_local().date()


def _coerce_int_text(raw: str) -> int | None:
    stripped = raw.strip()
    if not stripped:
        return None
    if stripped.isdigit():
        try:
            return int(stripped)
        except ValueError:
            return None
    return _parse_zh_int(stripped)


def _parse_quarter_token(raw: str) -> int | None:
    token = raw.strip().lower().replace("第", "")
    if not token:
        return None
    if token in {"一", "1", "一季", "1季", "1季度", "一季度"}:
        return 1
    if token in {"二", "两", "2", "2季", "2季度", "二季", "两季"}:
        return 2
    if token in {"三", "3", "3季", "3季度", "三季"}:
        return 3
    if token in {"四", "4", "4季", "4季度", "四季"}:
        return 4
    return _coerce_int_text(token)


def _quarter_start_month_from_index(index: int) -> int:
    quarter = max(1, min(4, index))
    return (quarter - 1) * 3 + 1


def _quarter_range_for(year: int, index: int) -> tuple[date, date]:
    start_month = _quarter_start_month_from_index(index)
    start = date(year, start_month, 1)
    end = _shift_date_by_months(start, 3)
    return start, end


def parse_time_range(
    question: Any,
    *,
    today: date | None = None,
    time_rules: list[Any] | None = None,
) -> dict[str, str] | None:
    return normalize_time_range_payload(question, today=today, time_rules=time_rules)


def _parse_zh_int(raw: str) -> int | None:
    text = raw.strip()
    if not text:
        return None
    if text.isdigit():
        try:
            return int(text)
        except ValueError:
            return None
    if any(ch not in _CN_NUM_DIGITS for ch in text):
        return None
    if "十" not in text and "百" not in text:
        return int("".join(str(_CN_NUM_DIGITS[ch]) for ch in text))
    if "百" in text:
        hundreds, *rest = text.split("百", 1)
        high = _CN_NUM_DIGITS.get(hundreds or "一", 1)
        tail = rest[0] if rest else ""
        low = _parse_zh_int(tail) if tail else 0
        if low is None:
            low = 0
        return high * 100 + low
    if "十" in text:
        tens, *rest = text.split("十", 1)
        high = _CN_NUM_DIGITS.get(tens or "一", 1)
        tail = rest[0] if rest else ""
        low = int(str(_CN_NUM_DIGITS.get(tail, 0))) if tail else 0
        return high * 10 + low
    return None


def _coerce_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return None
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped:
        return None
    parsed_zh = _parse_zh_int(stripped)
    if parsed_zh is not None:
        return parsed_zh
    if stripped.isdigit():
        try:
            return int(stripped)
        except ValueError:
            return None
    return None


def _quarter_start_month(month: int) -> int:
    if 1 <= month <= 12:
        return ((month - 1) // 3) * 3 + 1
    return 1


def _shift_date_by_months(reference: date, delta: int) -> date:
    target_month = reference.month + delta
    target_year = reference.year + (target_month - 1) // 12
    target_month = ((target_month - 1) % 12) + 1
    next_month = target_month + 1
    next_year = target_year + (next_month - 1) // 12
    next_month = ((next_month - 1) % 12) + 1
    last_day_of_target_month = (date(next_year, next_month, 1) - timedelta(days=1)).day
    day = min(reference.day, last_day_of_target_month)
    return date(target_year, target_month, day)


def normalize_time_range_payload(
    payload: Any,
    *,
    today: date | None = None,
    time_rules: list[Any] | None = None,
) -> dict[str, str] | None:
    today = today or resolve_local_today()
    if isinstance(payload, dict) and isinstance(payload.get("time_range"), dict):
        return normalize_time_range_payload(
            payload["time_range"],
            today=today,
            time_rules=time_rules,
        )
    explicit_range = _normalize_explicit_time_range(payload)
    if explicit_range is not None:
        return explicit_range

    if isinstance(payload, dict):
        mode = payload.get("mode")
        value = payload.get("value")
        if isinstance(mode, str) and mode.strip():
            resolved = _resolve_time_rule(mode, today=today, value=_coerce_int(value))
            if resolved is not None:
                return resolved
        for key in ("text", "question", "phrase", "label"):
            text = payload.get(key)
            if isinstance(text, str) and text.strip():
                return _parse_time_range_from_text(text, today=today, time_rules=time_rules)
        return None

    if isinstance(payload, str):
        stripped = payload.strip()
        if not stripped:
            return None
        return _parse_time_range_from_text(stripped, today=today, time_rules=time_rules)

    return None


def _parse_time_range_from_text(
    question: str,
    *,
    today: date,
    time_rules: list[Any] | None,
) -> dict[str, str] | None:
    explicit_date_range = _parse_explicit_date_text_range(question)
    if explicit_date_range is not None:
        return explicit_date_range
    rule_range = _parse_time_range_from_rules(question, today=today, time_rules=time_rules)
    if rule_range is None:
        rule_range = _parse_builtin_time_range(question, today=today)
    if rule_range is None:
        return None
    return _apply_time_rule_modifiers(
        rule_range, question=question, today=today, time_rules=time_rules
    )


def _parse_explicit_date_text_range(question: str) -> dict[str, str] | None:
    date_range_match = re.search(
        r"(20\d{2}-\d{1,2}-\d{1,2})\s*(?:到|至|~|～|--|－|–|—|-)\s*"
        r"(20\d{2}-\d{1,2}-\d{1,2})",
        question,
    )
    if date_range_match is None:
        return None
    start = _coerce_iso_date(date_range_match.group(1))
    end = _coerce_iso_date(date_range_match.group(2))
    if start is None or end is None or start >= end:
        return None
    return {"start": start.isoformat(), "end": end.isoformat()}


def _parse_quarter_signature(
    question: str,
    *,
    today: date,
) -> dict[str, str] | None:
    explicit_year_patterns = [
        r"(20\d{2})\s*年?\s*[qQ]\s*([1-4])",
        r"[qQ]\s*([1-4])\s*(20\d{2})",
    ]
    for pattern in explicit_year_patterns:
        match = re.search(pattern, question)
        if not match:
            continue
        quarter_index: int | None
        if len(match.groups()) == 2 and match.group(1).isdigit():
            year = int(match.group(1))
            quarter_index = int(match.group(2))
        else:
            quarter_index = _parse_quarter_token(match.group(1) or "")
            year = int((match.group(2) or "").strip()) if len(match.groups()) > 1 else today.year
            if year is None:
                continue
        if quarter_index is None or not 1 <= quarter_index <= 4:
            continue
        start, end = _quarter_range_for(year, quarter_index)
        return {"start": start.isoformat(), "end": end.isoformat()}

    chinese_patterns = (
        r"(20\d{2})年?\s*(第?(?:[1-4一二三四两]季|[1-4一二三四两]季度))",
        r"(第?[1-4一二三四两](?:季|季度))",
    )
    for pattern in chinese_patterns:
        match = re.search(pattern, question)
        if not match:
            continue
        quarter_token: str | None
        if match.group(1).isdigit():
            chinese_year = int(match.group(1))
            quarter_token = match.group(2) if match.lastindex and match.lastindex > 1 else None
        else:
            chinese_year = _extract_year_anchor(question, today=today)
            quarter_token = match.group(1) if match.lastindex else None

        if quarter_token is None:
            continue
        quarter_index = _parse_quarter_token(quarter_token)
        if quarter_index is None or not 1 <= quarter_index <= 4:
            continue
        start, end = _quarter_range_for(chinese_year, quarter_index)
        return {"start": start.isoformat(), "end": end.isoformat()}

    # 英文季度形式，支持 q1, q2, Q3 等，若未带年份则按当前年处理
    quarter_no_year_match = re.search(r"(?<![0-9a-zA-Z])( [qQ]\s*[1-4])", f" {question} ")
    if quarter_no_year_match:
        quarter_index = _parse_quarter_token(
            quarter_no_year_match.group(1).replace("q", "").replace("Q", "")
        )
        if quarter_index is not None and 1 <= quarter_index <= 4:
            start, end = _quarter_range_for(today.year, quarter_index)
            return {"start": start.isoformat(), "end": end.isoformat()}
    return None


def _extract_year_anchor(question: str, *, today: date) -> int:
    year_match = re.search(r"(20\d{2})(?=年)", question)
    if year_match is not None:
        return int(year_match.group(1))
    if "去年" in question or "上年" in question:
        return today.year - 1
    if "前年" in question:
        return today.year - 2
    if "今年" in question or "本年" in question:
        return today.year
    return today.year


def _parse_half_year_range(question: str, *, today: date) -> dict[str, str] | None:
    explicit_year_match = re.search(
        r"((?:去年|上年|前年)?)(?:\s*)(20\d{2})\s*年?\s*(上半年|下半年)",
        question,
    )
    if explicit_year_match:
        year = int(explicit_year_match.group(2))
        half_part = explicit_year_match.group(3)
        if explicit_year_match.group(1) in {"去年", "上年"}:
            year -= 1
        if explicit_year_match.group(1) == "前年":
            year -= 2
        if half_part == "上半年":
            return {
                "start": date(year, 1, 1).isoformat(),
                "end": date(year, 7, 1).isoformat(),
            }
        return {
            "start": date(year, 7, 1).isoformat(),
            "end": date(year + 1, 1, 1).isoformat(),
        }

    # 支持英文半年度缩写和中文半年度表达。
    half_pattern = re.search(
        r"(?<!\w)(H1|H2|1H|2H|上半年度|下半年度)",
        question,
    )
    if half_pattern:
        half_part = half_pattern.group(1).upper()
        year = _extract_year_anchor(question, today=today)
        if half_part in {"H1", "上半年度", "1H"}:
            return {
                "start": date(year, 1, 1).isoformat(),
                "end": date(year, 7, 1).isoformat(),
            }
        if half_part in {"H2", "下半年度", "2H"}:
            return {
                "start": date(year, 7, 1).isoformat(),
                "end": date(year + 1, 1, 1).isoformat(),
            }

    explicit_year_match = re.search(r"(20\d{2})\s*年?\s*(上半年|下半年)", question)
    if explicit_year_match:
        year = int(explicit_year_match.group(1))
        half_part = explicit_year_match.group(2)
        if half_part.startswith("上"):
            return {
                "start": date(year, 1, 1).isoformat(),
                "end": date(year, 7, 1).isoformat(),
            }
        return {
            "start": date(year, 7, 1).isoformat(),
            "end": date(year + 1, 1, 1).isoformat(),
        }

    half_match = re.search(
        r"(今年|本年|去年|上年|前年)?\s*(上半年|下半年|H1|H2|上半年度|下半年度)", question
    )
    if half_match:
        year_word = half_match.group(1)
        if year_word == "去年" or year_word == "上年":
            year = today.year - 1
        elif year_word == "前年":
            year = today.year - 2
        elif year_word in {"今年", "本年"}:
            year = today.year
        else:
            year = today.year
        half_part = half_match.group(2)
        if half_part.startswith("上") or half_part == "H1":
            return {
                "start": date(year, 1, 1).isoformat(),
                "end": date(year, 7, 1).isoformat(),
            }
        return {
            "start": date(year, 7, 1).isoformat(),
            "end": date(year + 1, 1, 1).isoformat(),
        }

    return None


def _parse_builtin_time_range(question: str, *, today: date) -> dict[str, str] | None:
    if "上个月" in question:
        first_day_this_month = today.replace(day=1)
        end = first_day_this_month
        previous_month_end = first_day_this_month - timedelta(days=1)
        start = previous_month_end.replace(day=1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if "上周" in question:
        weekday = today.weekday()
        this_monday = today - timedelta(days=weekday)
        last_monday = this_monday - timedelta(days=7)
        return {"start": last_monday.isoformat(), "end": this_monday.isoformat()}
    if "本月" in question or "这个月" in question:
        start = today.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if "本周" in question:
        weekday = today.weekday()
        this_monday = today - timedelta(days=weekday)
        next_monday = this_monday + timedelta(days=7)
        return {"start": this_monday.isoformat(), "end": next_monday.isoformat()}
    if "本季度" in question or "这个季度" in question:
        quarter_start = today.replace(
            month=_quarter_start_month(today.month),
            day=1,
        )
        next_quarter_month = quarter_start.month + 3
        next_quarter = quarter_start.replace(
            year=quarter_start.year + (next_quarter_month - 1) // 12,
            month=((next_quarter_month - 1) % 12) + 1,
        )
        return {"start": quarter_start.isoformat(), "end": next_quarter.isoformat()}
    if "上季度" in question or "上个季度" in question:
        current_quarter_start = today.replace(
            month=_quarter_start_month(today.month),
            day=1,
        )
        last_quarter_start = _shift_date_by_months(current_quarter_start, -3)
        return {"start": last_quarter_start.isoformat(), "end": current_quarter_start.isoformat()}
    if "今年" in question:
        start = date(today.year, 1, 1)
        end = date(today.year + 1, 1, 1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if "本年" in question:
        start = date(today.year, 1, 1)
        end = date(today.year + 1, 1, 1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if "去年" in question and "同期" not in question:
        start = date(today.year - 1, 1, 1)
        end = date(today.year, 1, 1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    explicit_month_range = _parse_explicit_month_range(question=question, today=today)
    if explicit_month_range is not None:
        return explicit_month_range
    quarter_range = _parse_half_year_range(question=question, today=today)
    if quarter_range is not None:
        # "上半年"/"下半年" 先于单季度解析，避免误伤含 q 的上下文表达
        return quarter_range
    quarter_range = _parse_quarter_signature(question=question, today=today)
    if quarter_range is not None:
        return quarter_range

    relative_day_match = re.search(
        r"(?:最近|近|过去|往前)?\s*([0-9一二三四五六七八九十百两]+)\s*(?:天|日)", question
    )
    if relative_day_match:
        n = _parse_zh_int(relative_day_match.group(1))
        if isinstance(n, int) and 1 <= n <= 3650:
            start = today - timedelta(days=n)
            end = today + timedelta(days=1)
            return {"start": start.isoformat(), "end": end.isoformat()}
    relative_month_match = re.search(
        r"(?:(?:最近|近|过去|往前)\s*([0-9一二三四五六七八九十百两]+)\s*个?月|([0-9一二三四五六七八九十百两]+)\s*个月)",
        question,
    )
    if relative_month_match:
        n = _parse_zh_int(relative_month_match.group(1) or relative_month_match.group(2) or "")
        if isinstance(n, int) and 1 <= n <= 60:
            end = today.replace(day=1)
            start = _shift_date_by_months(end, -n)
            return {"start": start.isoformat(), "end": end.isoformat()}
    relative_year_match = re.search(
        r"(?:最近|近|过去|往前)?\s*([0-9一二三四五六七八九十百两]+)\s*(?:个?年)",
        question,
    )
    if relative_year_match:
        n = _parse_zh_int(relative_year_match.group(1))
        if isinstance(n, int) and 1 <= n <= 20:
            start = date(today.year - n, 1, 1)
            end = date(today.year, 1, 1)
            return {"start": start.isoformat(), "end": end.isoformat()}
    relative_week_match = re.search(
        r"(?:最近|近|过去|往前)?\s*([0-9一二三四五六七八九十百两]+)\s*(?:周|星期)", question
    )
    if relative_week_match:
        n = _parse_zh_int(relative_week_match.group(1))
        if isinstance(n, int) and 1 <= n <= 520:
            start = today - timedelta(days=7 * n)
            end = today + timedelta(days=1)
            return {"start": start.isoformat(), "end": end.isoformat()}

    quarter_match = re.search(
        r"(?:最近|近|过去|往前)?\s*([0-9一二三四五六七八九十百两]+)\s*(?:个?季度)", question
    )
    if quarter_match:
        n = _parse_zh_int(quarter_match.group(1))
        if isinstance(n, int) and 1 <= n <= 12:
            end = _shift_date_by_months(today.replace(day=1), 0)
            start = _shift_date_by_months(end, -3 * n)
            return {"start": start.isoformat(), "end": end.isoformat()}

    recent_match = re.search(r"最近\s*(\d{1,3})\s*天", question)
    if recent_match:
        days = int(recent_match.group(1))
        start = today - timedelta(days=days)
        end = today + timedelta(days=1)
        return {"start": start.isoformat(), "end": end.isoformat()}

    return None


def _parse_explicit_month_range(question: str, *, today: date) -> dict[str, str] | None:
    """Parse standalone month references like "3月" as calendar months.

    The relative-month parser intentionally requires "最近/过去/个月" evidence so
    "3月和2月对比" is not mistaken for "recent 3 months".
    """

    month_pair_match = re.search(
        r"(?:(20\d{2})\s*年)?\s*(\d{1,2})\s*月"
        r".{0,8}?(?:和|与|及|跟|同|比|对比|相比)"
        r".{0,8}?(?:(20\d{2})\s*年)?\s*(\d{1,2})\s*月",
        question,
    )
    if month_pair_match:
        year = int(month_pair_match.group(1) or month_pair_match.group(3) or today.year)
        month = int(month_pair_match.group(2))
        if 1 <= month <= 12:
            start = date(year, month, 1)
            end = _shift_date_by_months(start, 1)
            return {"start": start.isoformat(), "end": end.isoformat()}

    single_month_match = re.search(r"(?:(20\d{2})\s*年)?\s*(\d{1,2})\s*月", question)
    if single_month_match:
        year = int(single_month_match.group(1) or today.year)
        month = int(single_month_match.group(2))
        if 1 <= month <= 12:
            start = date(year, month, 1)
            end = _shift_date_by_months(start, 1)
            return {"start": start.isoformat(), "end": end.isoformat()}
    return None


def _normalize_explicit_time_range(payload: Any) -> dict[str, str] | None:
    if not isinstance(payload, dict):
        return None
    start = _coerce_iso_date(payload.get("start"))
    end = _coerce_iso_date(payload.get("end"))
    if start is None or end is None:
        return None
    if start >= end:
        return None
    return {"start": start.isoformat(), "end": end.isoformat()}


def _coerce_iso_date(raw_value: Any) -> date | None:
    if not isinstance(raw_value, str):
        if isinstance(raw_value, datetime):
            return raw_value.date()
        if isinstance(raw_value, date):
            return raw_value
        return None
    candidate = raw_value.strip()
    if not candidate:
        return None
    try:
        return date.fromisoformat(candidate)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(candidate.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _parse_time_range_from_rules(
    question: str,
    *,
    today: date,
    time_rules: list[Any] | None,
) -> dict[str, str] | None:
    if not isinstance(time_rules, list):
        return None
    matched_rules: list[tuple[int, str, str, int | None]] = []
    for rule in time_rules:
        if not isinstance(rule, dict):
            phrase = getattr(rule, "phrase", None)
            mode = getattr(rule, "mode", None)
            value = getattr(rule, "value", None)
        else:
            phrase = rule.get("phrase")
            mode = rule.get("mode")
            value = rule.get("value")
        if not isinstance(phrase, str) or not phrase:
            continue
        if phrase not in question:
            continue
        if not isinstance(mode, str) or not mode:
            continue
        matched_rules.append((len(phrase), phrase, mode, _coerce_int(value)))
    for _length, _phrase, mode, value in sorted(
        matched_rules, key=lambda item: item[0], reverse=True
    ):
        if mode.strip().lower() == "same_period_last_year":
            continue
        resolved = _resolve_time_rule(mode, today=today, value=value)
        if resolved is not None:
            return resolved
    return None


def _apply_time_rule_modifiers(
    base_range: dict[str, str] | None,
    *,
    question: str,
    today: date,
    time_rules: list[Any] | None,
) -> dict[str, str] | None:
    if base_range is None:
        return None
    modifier_modes = _collect_matched_rule_modes(question, time_rules)
    if "same_period_last_year" in modifier_modes or "去年同期" in question:
        shifted = shift_time_range(base_range, "year_over_year")
        if shifted is not None:
            return shifted
    return base_range


def _collect_matched_rule_modes(question: str, time_rules: list[Any] | None) -> set[str]:
    if not isinstance(time_rules, list):
        return set()
    matched_modes: set[str] = set()
    for rule in time_rules:
        if not isinstance(rule, dict):
            phrase = getattr(rule, "phrase", None)
            mode = getattr(rule, "mode", None)
        else:
            phrase = rule.get("phrase")
            mode = rule.get("mode")
        if not isinstance(phrase, str) or not phrase:
            continue
        if phrase not in question:
            continue
        if not isinstance(mode, str) or not mode.strip():
            continue
        matched_modes.add(mode.strip().lower())
    return matched_modes


def _resolve_time_rule(mode: str, *, today: date, value: int | None) -> dict[str, str] | None:
    normalized_mode = mode.strip().lower()
    if normalized_mode == "previous_month":
        first_day_this_month = today.replace(day=1)
        end = first_day_this_month
        previous_month_end = first_day_this_month - timedelta(days=1)
        start = previous_month_end.replace(day=1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if normalized_mode == "current_month":
        start = today.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if normalized_mode == "current_year":
        start = date(today.year, 1, 1)
        end = date(today.year + 1, 1, 1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if normalized_mode == "previous_year":
        start = date(today.year - 1, 1, 1)
        end = date(today.year, 1, 1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if normalized_mode == "recent_months" and value is not None and value > 0:
        end = today.replace(day=1)
        start = _shift_date_by_months(end, -value)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if normalized_mode == "previous_months" and value is not None and value > 0:
        end = today.replace(day=1)
        start = _shift_date_by_months(end, -(value + 1))
        return {"start": start.isoformat(), "end": end.replace(day=1).isoformat()}
    if normalized_mode == "recent_years" and value is not None and value > 0:
        start = date(today.year - value, 1, 1)
        end = date(today.year, 1, 1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if normalized_mode == "previous_week":
        weekday = today.weekday()
        this_monday = today - timedelta(days=weekday)
        last_monday = this_monday - timedelta(days=7)
        return {"start": last_monday.isoformat(), "end": this_monday.isoformat()}
    if normalized_mode == "recent_days" and isinstance(value, int) and value > 0:
        start = today - timedelta(days=value)
        end = today + timedelta(days=1)
        return {"start": start.isoformat(), "end": end.isoformat()}
    if normalized_mode == "yesterday":
        start = today - timedelta(days=1)
        end = today
        return {"start": start.isoformat(), "end": end.isoformat()}
    if normalized_mode == "same_period_last_year":
        return None
    return None


def detect_comparison_basis(question: str) -> str | None:
    if "同比" in question or "去年同期" in question:
        return "year_over_year"
    if "环比" in question or "上期" in question or "上月" in question:
        return "period_over_period"
    # "上上个月""上上月""前一个月""之前30天""过去30天" 等含明确基线的时间表达
    if any(
        keyword in question
        for keyword in [
            "上上个月",
            "上上月",
            "前一个月",
            "前两个月",
        ]
    ):
        return "period_over_period"
    import re

    if re.search(r"(之前|过去|前)\s*\d+\s*(天|日|周|月)", question):
        return "period_over_period"
    if re.search(
        r"(?:20\d{2}\s*年)?\s*\d{1,2}\s*月.{0,8}?(?:和|与|及|跟|同|比|对比|相比).{0,8}?(?:20\d{2}\s*年)?\s*\d{1,2}\s*月",
        question,
    ):
        return "period_over_period"
    if any(
        keyword in question
        for keyword in [
            "下降",
            "下滑",
            "降低",
            "减少",
            "增长",
            "上涨",
            "提升",
            "增加",
            "变多",
            "变少",
        ]
    ):
        return "period_over_period"
    return None


def shift_time_range(
    time_range: dict[str, str] | None, comparison_basis: str | None
) -> dict[str, str] | None:
    if not time_range or not comparison_basis:
        return None

    start = date.fromisoformat(time_range["start"])
    end = date.fromisoformat(time_range["end"])
    if comparison_basis == "year_over_year":
        return {
            "start": date(start.year - 1, start.month, start.day).isoformat(),
            "end": date(end.year - 1, end.month, end.day).isoformat(),
        }
    if comparison_basis == "period_over_period":
        delta = end - start
        return {"start": (start - delta).isoformat(), "end": start.isoformat()}
    return None
