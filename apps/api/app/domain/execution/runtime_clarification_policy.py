from __future__ import annotations

from typing import Any

from app.models.enums import ExecutionErrorType
from app.models.query_contracts import (
    ClarificationQuestion,
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class RuntimeClarificationService:
    """Build user-facing clarification questions after runtime repair stalls."""

    def build_questions(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        failure: ExecutionResult,
        repair_attempts: list[dict[str, Any]],
    ) -> list[ClarificationQuestion]:
        runtime_categories = list(
            dict.fromkeys(
                category
                for attempt in repair_attempts
                if attempt.get("trigger") == "runtime"
                for category in attempt.get("categories", [])
                if isinstance(category, str) and category
            )
        )
        questions: list[ClarificationQuestion] = []

        if (
            "time_range_expand" in runtime_categories
            or failure.error_type == ExecutionErrorType.EMPTY_RESULT
        ):
            questions.append(
                ClarificationQuestion(
                    key="time_range",
                    question="系统已经尝试自动扩窗但结果仍未收敛，请确认是否改用更明确的时间范围。",
                    options=["最近7天", "最近30天", "上个月", "本月", "今年"],
                )
            )

        business_object_options = self.build_business_object_options(
            request, semantic, grounded_context
        )
        if business_object_options and (
            "join_path" in runtime_categories
            or "missing_table" in runtime_categories
            or failure.error_type == ExecutionErrorType.UNREASONABLE_RESULT
        ):
            questions.append(
                ClarificationQuestion(
                    key="business_object",
                    question="当前主体表或关联路径仍不稳定，请确认这次分析最主要的数据主体。",
                    options=business_object_options,
                )
            )

        dimension_options = self.build_dimension_options(request, semantic, grounded_context)
        if dimension_options and (
            "missing_column" in runtime_categories or "join_path" in runtime_categories
        ):
            questions.append(
                ClarificationQuestion(
                    key="dimension",
                    question="当前维度口径仍有歧义，请确认您最想按哪个维度继续分析。",
                    options=dimension_options,
                )
            )

        if (
            failure.error_type == ExecutionErrorType.SYNTAX_ERROR
            and "filter_relaxation" in runtime_categories
            and request.filters
        ):
            filter_descriptions = [
                f"{item.dimension_name}={item.value}"
                for item in request.filters
                if item.dimension_name
            ]
            if filter_descriptions:
                questions.append(
                    ClarificationQuestion(
                        key="filter",
                        question=f"当前过滤条件 {', '.join(filter_descriptions[:3])} 导致语法异常，请确认是否需要保留这些过滤条件。",
                        options=[
                            "移除所有过滤条件",
                            "仅保留第一个过滤条件",
                            *filter_descriptions[:2],
                        ],
                    )
                )

        if (
            failure.error_type == ExecutionErrorType.OBJECT_NOT_FOUND
            and "missing_column" in runtime_categories
            and len(request.metrics) >= 1
        ):
            metric_options = [metric.name for metric in semantic.metrics[:5]]
            if len(metric_options) >= 2:
                questions.append(
                    ClarificationQuestion(
                        key="metric",
                        question="当前指标对应的字段在数据库中未找到，请确认您想分析的核心指标。",
                        options=metric_options,
                    )
                )

        if failure.error_type == ExecutionErrorType.SYNTAX_ERROR and not questions:
            simplify_options = ["仅查看总量（不分维度）", "仅看最近30天"]
            if request.dimensions:
                simplify_options.append(f"仅按 {request.dimensions[0]} 分析")
            simplify_options.append("换一种方式重新提问")
            questions.append(
                ClarificationQuestion(
                    key="simplify",
                    question="SQL 语法修复多次未成功，建议简化查询条件后重试。",
                    options=simplify_options[:4],
                )
            )

        return self._dedupe_questions(questions)

    def build_business_object_options(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
    ) -> list[str]:
        candidate_tables = {
            table.get("name", "")
            for table in grounded_context.get("candidate_tables", [])
            if isinstance(table, dict) and table.get("name")
        }
        options: list[str] = []
        if request.business_object:
            options.append(request.business_object)
        if semantic.default_entity_table:
            options.append(semantic.default_entity_table)
        options.extend(
            metric.source_table
            for metric in semantic.metrics
            if metric.source_table
            and (not candidate_tables or metric.source_table in candidate_tables)
        )
        return list(dict.fromkeys(item for item in options if item))[:5]

    def build_dimension_options(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
    ) -> list[str]:
        candidate_tables = {
            table.get("name", "")
            for table in grounded_context.get("candidate_tables", [])
            if isinstance(table, dict) and table.get("name")
        }
        options: list[str] = list(request.dimensions)
        for dimension in semantic.dimensions:
            if (
                candidate_tables
                and dimension.source_table not in candidate_tables
                and dimension.source_table != request.business_object
            ):
                continue
            options.append(dimension.name)
        return list(dict.fromkeys(item for item in options if item))[:5]

    @staticmethod
    def _dedupe_questions(
        questions: list[ClarificationQuestion],
    ) -> list[ClarificationQuestion]:
        deduped: list[ClarificationQuestion] = []
        seen_keys: set[str] = set()
        for question in questions:
            if question.key in seen_keys or len(question.options) < 2:
                continue
            deduped.append(question)
            seen_keys.add(question.key)
        return deduped[:3]
