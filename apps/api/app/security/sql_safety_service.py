from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# sqlglot 是必选依赖（pyproject.toml 已声明），直接 import。
# 若 import 失败（依赖损坏），进程应在启动时立即崩溃，不允许静默降级到
# 无字段级白名单的状态，那样会打破 SQL 注入防护面。
import sqlglot
from sqlglot import expressions as sql_exp

from app.models.semantic_schemas import SemanticConfig

_READONLY_REMEDIATION = "请改写为 SELECT 或 WITH 只读查询，并移除写入、DDL 或多语句片段。"
_FIELD_WHITELIST_REMEDIATION = "请在语义层补充字段定义，或移除未授权字段引用后重试。"


@dataclass
class SQLSafetyResult:
    warnings: list[str]
    decisions: list[dict[str, Any]]


class SQLSafetyViolation(ValueError):
    """Raised when SQL safety blocks execution while preserving a user-facing decision."""

    def __init__(
        self,
        reason: str,
        *,
        policy: str,
        risk_level: str = "high",
        visible_to_user: bool = True,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(reason)
        self.decision = {
            "decision": "block",
            "reason": reason,
            "policy": policy,
            "visible_to_user": visible_to_user,
            "risk_level": risk_level,
            **(details or {}),
        }
        self.decisions = [self.decision]


class SQLSafetyService:
    banned_patterns = [
        r"\bINSERT\b",
        r"\bUPDATE\b",
        r"\bDELETE\b",
        r"\bDROP\b",
        r"\bALTER\b",
        r"\bTRUNCATE\b",
        r";.+\S",
    ]

    def validate(
        self, sql: str, semantic: SemanticConfig, grounded_context: dict[str, Any] | None = None
    ) -> SQLSafetyResult:
        upper_sql = sql.upper().strip()
        for pattern in self.banned_patterns:
            match = re.search(pattern, upper_sql)
            if match:
                raise SQLSafetyViolation(
                    "仅允许 SELECT / CTE 查询，检测到高风险语句",
                    policy="readonly_query",
                    risk_level="critical",
                    details={
                        "blocked_statement": self._blocked_statement_from_match(pattern, match),
                        "remediation": _READONLY_REMEDIATION,
                    },
                )

        referenced_columns = self._extract_columns(sql)
        neutralized_sql = self._neutralize_bind_params(sql)
        try:
            expression = sqlglot.parse_one(neutralized_sql)
        except sqlglot.errors.ParseError:
            # LLM 生成的 SQL 可能包含 sqlglot 无法解析的语法，降级为 regex 校验
            expression = None
        if expression is not None and expression.key not in {"select", "with"}:
            raise SQLSafetyViolation(
                "仅支持 SELECT 或 WITH 查询",
                policy="readonly_query",
                risk_level="critical",
                details={
                    "blocked_statement": expression.key.upper(),
                    "remediation": _READONLY_REMEDIATION,
                },
            )

        warnings: list[str] = []
        if " WHERE " not in upper_sql:
            warnings.append("未检测到 WHERE 条件，请确认扫描范围是否过大")
        if " LIMIT " not in upper_sql:
            warnings.append("查询未设置 LIMIT，系统将按执行层限制返回行数")

        for policy in semantic.sensitive_fields:
            access = policy.access.lower()
            if not self._matches_policy(referenced_columns, sql, policy.table, policy.field):
                continue
            if access == "deny":
                raise SQLSafetyViolation(
                    f"查询命中了敏感字段 {policy.field}，默认不允许访问",
                    policy="sensitive_field",
                    risk_level="high",
                    details={
                        "blocked_fields": [
                            {
                                "table": policy.table,
                                "field": policy.field,
                                "access": policy.access,
                            }
                        ],
                        "remediation": (
                            f"请移除敏感字段 {policy.field}，或在语义层为该字段配置脱敏访问策略。"
                        ),
                    },
                )
            if access == "mask":
                warnings.append(f"查询命中了需脱敏字段 {policy.field}，结果展示阶段应进行脱敏")

        # P0-C 修复（加强版）：字段级白名单校验，裸列名通过语义层元数据反推来源表
        # 校验失败直接 raise ValueError（不是 warning），因为这属于安全拦截层的强制边界。
        self._validate_column_whitelist(referenced_columns, semantic, sql, grounded_context)

        return SQLSafetyResult(
            warnings=warnings,
            decisions=[
                {
                    "decision": "allow",
                    "reason": "SQL 通过只读、敏感字段和字段白名单校验",
                    "policy": "sql_safety",
                    "visible_to_user": False,
                    "risk_level": "low",
                }
            ],
        )

    def _validate_column_whitelist(
        self,
        referenced_columns: set[tuple[str | None, str]],
        semantic: SemanticConfig,
        sql: str,
        grounded_context: dict[str, Any] | None = None,
    ) -> None:
        """P0-C 字段级白名单校验。

        对所有列引用做白名单检查：
        - 有真实表前缀（table.column）：直接查语义层白名单
        - 别名前缀（t0/t1 等）或裸列名：只检查列名是否在白名单中
        """
        if not semantic.dimensions and not semantic.metrics:
            return

        # 构建语义层白名单
        whitelist_table_col: set[tuple[str, str]] = set()
        whitelist_col_only: set[str] = set()
        known_table_names: set[str] = set()

        for dim in semantic.dimensions:
            known_table_names.add(dim.source_table.lower())
            whitelist_table_col.add((dim.source_table.lower(), dim.column.lower()))
            whitelist_col_only.add(dim.column.lower())
            # display_name / name 可能作为 AS alias 出现在 SQL 中
            whitelist_col_only.add(dim.name.lower())
        for metric in semantic.metrics:
            known_table_names.add(metric.source_table.lower())
            if metric.default_time_column:
                whitelist_table_col.add(
                    (metric.source_table.lower(), metric.default_time_column.lower())
                )
                whitelist_col_only.add(metric.default_time_column.lower())
            # metric name/display_name 作为 SELECT alias
            whitelist_col_only.add(metric.name.lower())
            if hasattr(metric, "display_name") and metric.display_name:
                whitelist_col_only.add(metric.display_name.lower())
            # metric expression 中引用的列（如 SUM(order_amount) 中的 order_amount）
            for col_match in re.findall(r"[A-Za-z_]\w*", metric.expression):
                whitelist_col_only.add(col_match.lower())
                whitelist_table_col.add((metric.source_table.lower(), col_match.lower()))

        # 允许 SQL 自身派生出的投影别名（例如窗口函数 AS 排名、占比计算 AS 占比）。
        # 这不会放开底层字段访问，因为别名表达式里引用的真实列仍会单独进入 referenced_columns 校验。
        whitelist_col_only.update(self._extract_projection_aliases(sql))

        # 允许快照元数据里声明的外键/主键 join 键参与 ON 关联条件，
        # 但不放开候选表的全部列，避免把字段级白名单退化成全表放行。
        for table in (grounded_context or {}).get("candidate_tables", []):
            table_name = table.get("name")
            if not isinstance(table_name, str) or not table_name:
                continue
            known_table_names.add(table_name.lower())
            for foreign_key in table.get("foreign_keys", []):
                constrained_columns = foreign_key.get("constrained_columns", []) or []
                referred_table = foreign_key.get("referred_table")
                referred_columns = foreign_key.get("referred_columns", []) or []
                for column_name in constrained_columns:
                    if not isinstance(column_name, str) or not column_name:
                        continue
                    whitelist_table_col.add((table_name.lower(), column_name.lower()))
                    whitelist_col_only.add(column_name.lower())
                if isinstance(referred_table, str) and referred_table:
                    for column_name in referred_columns:
                        if not isinstance(column_name, str) or not column_name:
                            continue
                        whitelist_table_col.add((referred_table.lower(), column_name.lower()))
                        whitelist_col_only.add(column_name.lower())

        # SQL 聚合函数和内置关键字不参与校验
        _system_keywords = {
            "count",
            "sum",
            "avg",
            "min",
            "max",
            "distinct",
            "record_count",
            "coalesce",
            "ifnull",
            "nullif",
            "cast",
            "convert",
        }
        # 自动生成的别名模式（t0, t1, ...）
        _alias_pattern = re.compile(r"^t\d+$", re.IGNORECASE)

        out_of_whitelist: list[str] = []

        for table_ref, col_name in referenced_columns:
            col_lower = col_name.lower()
            if col_lower in _system_keywords:
                continue
            if col_lower.startswith("__"):
                continue

            if table_ref is not None:
                table_ref_lower = table_ref.lower()
                if _alias_pattern.match(table_ref) or table_ref_lower not in known_table_names:
                    # 别名前缀（t0/t1/src/a0/CTE alias 等）：只检查列名是否在白名单中。
                    # 如果 table_ref 不是语义层或候选 schema 中的真实表名，它只是 SQL alias；
                    # 仍然必须命中列级白名单，不能借 alias 放开未知字段。
                    if col_lower not in whitelist_col_only:
                        out_of_whitelist.append(f"{table_ref}.{col_name}")
                else:
                    # 真实表前缀：精确匹配
                    if (table_ref_lower, col_lower) not in whitelist_table_col:
                        out_of_whitelist.append(f"{table_ref}.{col_name}")
            else:
                if col_lower not in whitelist_col_only:
                    out_of_whitelist.append(col_name)

        if out_of_whitelist:
            raise SQLSafetyViolation(
                f"查询引用了语义层未定义的字段：{', '.join(out_of_whitelist)}，"
                "疑似非法字段访问，请确认语义配置或联系管理员",
                policy="field_whitelist",
                risk_level="high",
                details={
                    "blocked_fields": [
                        {"field": field, "access": "undefined"} for field in out_of_whitelist
                    ],
                    "remediation": _FIELD_WHITELIST_REMEDIATION,
                },
            )

    def _blocked_statement_from_match(self, pattern: str, match: re.Match[str]) -> str:
        if pattern == r";.+\S":
            return "MULTI_STATEMENT"
        return match.group(0).strip()

    def _extract_columns(self, sql: str) -> set[tuple[str | None, str]]:
        neutralized = self._neutralize_bind_params(sql)
        try:
            expression = sqlglot.parse_one(neutralized)
        except sqlglot.errors.ParseError:
            # sqlglot 解析失败时降级为 regex 提取列引用
            return self._extract_columns_regex(sql)
        columns: set[tuple[str | None, str]] = set()
        for column in expression.find_all(sql_exp.Column):
            columns.add((column.table or None, column.name))
        return columns

    def _extract_projection_aliases(self, sql: str) -> set[str]:
        neutralized = self._neutralize_bind_params(sql)
        try:
            expression = sqlglot.parse_one(neutralized)
        except sqlglot.errors.ParseError:
            return set()
        aliases: set[str] = set()
        for alias in expression.find_all(sql_exp.Alias):
            alias_name = alias.alias
            if isinstance(alias_name, str) and alias_name.strip():
                aliases.add(alias_name.strip().lower())
        return aliases

    @staticmethod
    def _neutralize_bind_params(sql: str) -> str:
        """将 :named_param 占位符替换为字符串字面值，使 sqlglot 能正常解析。"""
        return re.sub(r"(?<!:):([A-Za-z_]\w*)", r"'__PARAM_\1__'", sql)

    @staticmethod
    def _extract_columns_regex(sql: str) -> set[tuple[str | None, str]]:
        """sqlglot 解析失败时的降级方案：用正则提取 table.column 和裸列名。"""
        columns: set[tuple[str | None, str]] = set()
        for match in re.finditer(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)\b", sql):
            table, col = match.group(1), match.group(2)
            columns.add((table, col))
        for select_match in re.finditer(
            r"\bSELECT\b(?P<body>.*?)\bFROM\b",
            sql,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            projection = select_match.group("body")
            for identifier in re.findall(r"\b([A-Za-z_]\w*)\b", projection):
                lowered = identifier.lower()
                if lowered in {
                    "as",
                    "case",
                    "when",
                    "then",
                    "else",
                    "end",
                    "distinct",
                    "count",
                    "sum",
                    "avg",
                    "min",
                    "max",
                    "coalesce",
                    "ifnull",
                    "nullif",
                    "cast",
                    "convert",
                }:
                    continue
                columns.add((None, identifier))
        return columns

    def _matches_policy(
        self, columns: set[tuple[str | None, str]], sql: str, table: str, field: str
    ) -> bool:
        lowered_field = field.lower()
        lowered_table = table.lower()
        for column_table, column_name in columns:
            if column_name.lower() != lowered_field:
                continue
            if column_table is None or column_table.lower() == lowered_table:
                return True
        pattern = rf"(?<![A-Za-z0-9_])(?:{re.escape(table)}\.)?{re.escape(field)}(?![A-Za-z0-9_])"
        return re.search(pattern, sql, flags=re.IGNORECASE) is not None
