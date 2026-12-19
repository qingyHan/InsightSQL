from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any


@dataclass
class ComparePolicy:
    numeric_abs_tol: float = 1e-6
    numeric_rel_tol: float = 1e-6
    ignore_row_order: bool = True
    strict_column_set: bool = True
    # ranking 类 case 的软匹配 policy。数据集参考 SQL 通常写
    # ``ORDER BY metric DESC LIMIT 200``（列出完整排名），而系统对"哪个X最高"
    # 自然生成 ``LIMIT 1``（只返回冠军），两者都是合法答案，但 row_count
    # 不等会被严格 evaluator 判 fail。该 policy 开启后，若 observed
    # 是 expected 的有序前缀（即 observed == expected[:len(observed)]），判 PASS。
    # 仅 evaluation/run.py 在识别到 ranking intent + LIMIT N≥2 reference 时开启。
    allow_observed_prefix_of_expected: bool = False


def build_row_signature(rows: list[dict[str, Any]], columns: list[str] | None = None) -> str:
    normalized = _normalize_rows(rows, columns=columns, ignore_row_order=True)
    payload = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compare_datasets(
    observed_rows: list[dict[str, Any]],
    observed_columns: list[str] | None,
    expected_rows: list[dict[str, Any]],
    expected_columns: list[str] | None,
    *,
    policy: ComparePolicy | None = None,
) -> tuple[bool, dict[str, Any]]:
    effective_policy = policy or ComparePolicy()

    if effective_policy.strict_column_set:
        observed_set = set(observed_columns or _union_columns(observed_rows))
        expected_set = set(expected_columns or _union_columns(expected_rows))
        if observed_set != expected_set:
            return False, {
                "reason": "column_set_mismatch",
                "observed_columns": sorted(observed_set),
                "expected_columns": sorted(expected_set),
            }

    left = _normalize_rows(
        observed_rows,
        columns=observed_columns or expected_columns,
        ignore_row_order=effective_policy.ignore_row_order,
    )
    right = _normalize_rows(
        expected_rows,
        columns=expected_columns or observed_columns,
        ignore_row_order=effective_policy.ignore_row_order,
    )
    if len(left) != len(right):
        # ranking 类前缀软匹配：当 observed 行数 < expected 行数，且开启
        # ``allow_observed_prefix_of_expected``，则按 row 出现顺序逐行对比 observed
        # 与 expected 的前缀。如果 observed 是 expected 的合法前缀，判 PASS
        #（带特殊 reason 便于审计）。
        if (
            effective_policy.allow_observed_prefix_of_expected
            and 0 < len(left) < len(right)
        ):
            # 前缀比对必须按 ranking 输出顺序（ORDER BY DESC 决定的"top K"语义），
            # 不能复用 ignore_row_order 归一化结果，需重新生成保序行集。
            ordered_left = _normalize_rows(
                observed_rows,
                columns=observed_columns or expected_columns,
                ignore_row_order=False,
            )
            ordered_right = _normalize_rows(
                expected_rows,
                columns=expected_columns or observed_columns,
                ignore_row_order=False,
            )
            prefix_matched = True
            mismatch_index = None
            mismatch_diff: dict[str, Any] = {}
            for idx, (l_row, r_row) in enumerate(
                zip(ordered_left, ordered_right[: len(ordered_left)], strict=False)
            ):
                ok, diff = _rows_equal(l_row, r_row, effective_policy)
                if not ok:
                    prefix_matched = False
                    mismatch_index = idx
                    mismatch_diff = diff
                    break
            if prefix_matched:
                return True, {
                    "reason": "matched_observed_prefix",
                    "observed": len(left),
                    "expected": len(right),
                }
            return False, {
                "reason": "row_value_mismatch_in_prefix",
                "observed": len(left),
                "expected": len(right),
                "row_index": mismatch_index,
                "diff": mismatch_diff,
            }
        return False, {
            "reason": "row_count_mismatch",
            "observed": len(left),
            "expected": len(right),
        }

    for idx, (l_row, r_row) in enumerate(zip(left, right, strict=False)):
        ok, diff = _rows_equal(l_row, r_row, effective_policy)
        if not ok:
            return False, {"reason": "row_value_mismatch", "row_index": idx, "diff": diff}
    return True, {"reason": "matched"}


def _rows_equal(
    left: dict[str, Any], right: dict[str, Any], policy: ComparePolicy
) -> tuple[bool, dict[str, Any]]:
    all_keys = sorted(set(left.keys()) | set(right.keys()))
    for key in all_keys:
        l_val = left.get(key)
        r_val = right.get(key)
        if _is_number(l_val) and _is_number(r_val):
            if not math.isclose(
                float(l_val),
                float(r_val),
                rel_tol=policy.numeric_rel_tol,
                abs_tol=policy.numeric_abs_tol,
            ):
                return False, {key: {"observed": l_val, "expected": r_val}}
            continue
        if l_val != r_val:
            return False, {key: {"observed": l_val, "expected": r_val}}
    return True, {}


def _normalize_rows(
    rows: list[dict[str, Any]],
    *,
    columns: list[str] | None,
    ignore_row_order: bool,
) -> list[dict[str, Any]]:
    ordered_columns = columns or _union_columns(rows)
    normalized: list[dict[str, Any]] = []
    for row in rows:
        clean_row: dict[str, Any] = {}
        for column in ordered_columns:
            clean_row[column] = _normalize_scalar(row.get(column))
        normalized.append(clean_row)
    if ignore_row_order:
        normalized.sort(key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True))
    return normalized


def _union_columns(rows: list[dict[str, Any]]) -> list[str]:
    keys: set[str] = set()
    for row in rows:
        keys.update(str(key) for key in row.keys())
    return sorted(keys)


def _normalize_scalar(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return str(value)
    if isinstance(value, (int, float, bool, str)):
        return value
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
