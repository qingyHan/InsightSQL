from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import IntentType

FilterOperator = Literal["=", "!=", ">", "<", ">=", "<=", "LIKE", "IN"]


class FilterCondition(BaseModel):
    dimension_name: str
    operator: FilterOperator = "="
    value: Any


class MetricFilterCondition(BaseModel):
    metric_name: str
    operator: FilterOperator = "="
    value: Any


class ClarificationQuestion(BaseModel):
    key: str
    question: str
    options: list[str] = Field(default_factory=list)
    required: bool = True


class StructuredQueryRequest(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    ir_version: str = "1.0"
    intent_type: IntentType = IntentType.UNKNOWN
    source_question: str | None = None
    business_object: str | None = None
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    time_range: dict[str, str] | None = None
    filters: list[FilterCondition] = Field(default_factory=list)
    metric_filters: list[MetricFilterCondition] = Field(default_factory=list)
    result_limit: int | None = None
    partition_dimensions: list[str] = Field(default_factory=list)
    ranking_order: Literal["asc", "desc"] | None = None
    ranking_window_function: Literal["row_number", "rank", "dense_rank"] | None = None
    comparison_basis: str | None = None
    drilldown_target: str | None = None
    aggregation_mode: str = "auto"
    evidence_expectation: str = "standard"
    clarified_slots: list[str] = Field(default_factory=list)
    requires_clarification: bool = False
    assumptions: list[str] = Field(default_factory=list)
    scoped_filters: list[FilterCondition] = Field(default_factory=list)
    confidence: float = 0.0

    @field_validator("filters", mode="before")
    @classmethod
    def _coerce_filters(cls, value: Any) -> list[FilterCondition]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise TypeError("filters must be a list")
        return [
            item if isinstance(item, FilterCondition) else FilterCondition.model_validate(item)
            for item in value
        ]

    @field_validator("metric_filters", mode="before")
    @classmethod
    def _coerce_metric_filters(cls, value: Any) -> list[MetricFilterCondition]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise TypeError("metric_filters must be a list")
        return [
            item
            if isinstance(item, MetricFilterCondition)
            else MetricFilterCondition.model_validate(item)
            for item in value
        ]

    @field_validator("result_limit", mode="before")
    @classmethod
    def _coerce_result_limit(cls, value: Any) -> int | None:
        if value is None or value == "":
            return None
        if isinstance(value, bool):
            raise TypeError("result_limit must be an integer")
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None
            if not value.isdigit():
                raise TypeError("result_limit must be an integer")
            value = int(value)
        if not isinstance(value, int):
            raise TypeError("result_limit must be an integer")
        if value <= 0:
            raise ValueError("result_limit must be positive")
        return value

    @field_validator("partition_dimensions", mode="before")
    @classmethod
    def _coerce_partition_dimensions(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise TypeError("partition_dimensions must be a list")
        normalized: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise TypeError("partition_dimensions items must be strings")
            stripped = item.strip()
            if stripped and stripped not in normalized:
                normalized.append(stripped)
        return normalized

    @field_validator("ranking_order", mode="before")
    @classmethod
    def _coerce_ranking_order(cls, value: Any) -> Literal["asc", "desc"] | None:
        if value is None or value == "":
            return None
        if not isinstance(value, str):
            raise TypeError("ranking_order must be a string")
        normalized = value.strip().lower()
        if normalized not in {"asc", "desc"}:
            raise ValueError("ranking_order must be 'asc' or 'desc'")
        return normalized  # type: ignore[return-value]

    @field_validator("ranking_window_function", mode="before")
    @classmethod
    def _coerce_ranking_window_function(
        cls, value: Any
    ) -> Literal["row_number", "rank", "dense_rank"] | None:
        if value is None or value == "":
            return None
        if not isinstance(value, str):
            raise TypeError("ranking_window_function must be a string")
        normalized = value.strip().lower()
        if normalized not in {"row_number", "rank", "dense_rank"}:
            raise ValueError(
                "ranking_window_function must be one of 'row_number', 'rank', 'dense_rank'"
            )
        return normalized  # type: ignore[return-value]


class PlanStep(BaseModel):
    step_id: str
    name: str
    goal: str
    step_type: str
    depends_on: list[str] = Field(default_factory=list)
    binding_dimensions: list[str] = Field(default_factory=list)
    target_dimension: str | None = None
    time_range: dict[str, str] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


LogicalPlanNodeType = Literal[
    "scan",
    "join",
    "filter",
    "aggregate",
    "group_by",
    "having",
    "sort",
    "limit",
    "compare",
    "window",
    "cte",
    "subquery",
]


class LogicalPlanNode(BaseModel):
    node_id: str
    node_type: LogicalPlanNodeType
    description: str = ""
    inputs: list[str] = Field(default_factory=list)
    source_tables: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[dict[str, Any]] = Field(default_factory=list)
    having: list[dict[str, Any]] = Field(default_factory=list)
    group_by: list[str] = Field(default_factory=list)
    partition_by: list[str] = Field(default_factory=list)
    order_by: list[dict[str, Any]] = Field(default_factory=list)
    time_range: dict[str, str] | None = None
    comparison_basis: str | None = None
    limit: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class LogicalPlan(BaseModel):
    version: str = "0.1"
    strategy: str = "single_sql"
    root_node_id: str | None = None
    nodes: list[LogicalPlanNode] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    guard_flags: list[dict[str, Any]] = Field(default_factory=list)
    downgraded_nodes: list[dict[str, Any]] = Field(default_factory=list)
    fallback_reason: str | None = None
    compiler_supported: bool | None = None
    validation_errors: list[str] = Field(default_factory=list)


class QueryPlan(BaseModel):
    decomposition_score: int = 0
    route_score: int = 0
    strategy: str = "single_sql"
    explanation: str = ""
    steps: list[PlanStep] = Field(default_factory=list)
    planning_signal_trace: list[dict[str, Any]] = Field(default_factory=list)
    logical_plan: LogicalPlan | None = None


class RuntimeBinding(BaseModel):
    source_step_id: str
    source_field: str
    target_dimension_name: str
    operator: FilterOperator = "="
    row_selector: str = "first"
    description: str | None = None


class SqlDraftStep(BaseModel):
    step_id: str
    sql: str
    rationale: str
    execution_mode: str = "sql"
    risk_summary: list[str] = Field(default_factory=list)
    target_tables: list[str] = Field(default_factory=list)
    target_fields: list[str] = Field(default_factory=list)
    risk_level: str = "medium"
    estimated_scan_level: str = "medium"
    sensitive_fields: list[str] = Field(default_factory=list)
    runtime_bindings: list[RuntimeBinding] = Field(default_factory=list)
    derived_spec: dict[str, Any] = Field(default_factory=dict)
    bind_params: dict[str, Any] = Field(default_factory=dict)


class SqlDraft(BaseModel):
    approval_required: bool = True
    steps: list[SqlDraftStep] = Field(default_factory=list)
