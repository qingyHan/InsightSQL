"""``app.utils.serializers.to_jsonable`` 单元测试。

`to_jsonable` 是 audit log / api response / report export 的统一序列化层；
保证 SQL 结果集中的 ``Decimal`` / ``datetime`` / ``Enum`` / ``tuple`` 等非
JSON 原生类型能被 ``json.dumps`` 安全消费。本测试覆盖所有分支。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from app.utils.serializers import to_jsonable


class _Color(Enum):
    RED = "red"
    BLUE = "blue"


def test_primitive_passthrough() -> None:
    assert to_jsonable(42) == 42
    assert to_jsonable("hello") == "hello"
    assert to_jsonable(True) is True
    assert to_jsonable(None) is None


def test_nested_dict_recurses() -> None:
    payload = {"a": {"b": Decimal("1.5")}}
    assert to_jsonable(payload) == {"a": {"b": 1.5}}


def test_dict_keys_coerced_to_str() -> None:
    """非 string 字典 key（如 int）必须 str() 化以便 JSON。"""
    assert to_jsonable({1: "x", 2: "y"}) == {"1": "x", "2": "y"}


def test_list_recurses() -> None:
    assert to_jsonable([Decimal("1"), Decimal("2.5")]) == [1.0, 2.5]


def test_tuple_serialized_as_list() -> None:
    """tuple 在 JSON 中无原生类型，应转为 list。"""
    assert to_jsonable((1, 2, 3)) == [1, 2, 3]
    # 嵌套 tuple
    assert to_jsonable((Decimal("1"), [Decimal("2")])) == [1.0, [2.0]]


def test_decimal_serialized_as_float() -> None:
    """SQL ``NUMERIC`` 通过 SQLAlchemy 返回 ``Decimal``；统一转 ``float``。"""
    assert to_jsonable(Decimal("123.456")) == 123.456


def test_datetime_serialized_as_iso_format() -> None:
    moment = datetime(2026, 5, 10, 14, 30, 0)
    assert to_jsonable(moment) == "2026-05-10T14:30:00"


def test_date_serialized_as_iso_format() -> None:
    today = date(2026, 5, 10)
    assert to_jsonable(today) == "2026-05-10"


def test_enum_serialized_as_value() -> None:
    """Enum 值 → 标量值，不是 ``"_Color.RED"`` 字符串表示。"""
    assert to_jsonable(_Color.RED) == "red"


def test_complex_audit_log_payload() -> None:
    """模拟 audit log 多层嵌套混合：tuple + dict + list + Decimal + datetime + Enum。"""
    payload = {
        "rows_affected": Decimal("3"),
        "executed_at": datetime(2026, 5, 10, 12, 0, 0),
        "color": _Color.BLUE,
        "result_set": (
            {"id": 1, "value": Decimal("10.5")},
            {"id": 2, "value": Decimal("12.0")},
        ),
    }
    assert to_jsonable(payload) == {
        "rows_affected": 3.0,
        "executed_at": "2026-05-10T12:00:00",
        "color": "blue",
        "result_set": [
            {"id": 1, "value": 10.5},
            {"id": 2, "value": 12.0},
        ],
    }
