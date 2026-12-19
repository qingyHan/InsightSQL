from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.query_contracts import FilterCondition


class SemanticMetricDefinition(BaseModel):
    name: str
    expression: str
    source_table: str
    display_name: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    description: str | None = None
    default_time_column: str | None = None
    unit: str | None = None
    priority: int = 100


class SemanticDimensionDefinition(BaseModel):
    name: str
    source_table: str
    column: str
    display_name: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    drilldown_to: list[str] = Field(default_factory=list)


class BusinessTermDefinition(BaseModel):
    term: str
    target_type: str
    target_name: str


class TimeRuleDefinition(BaseModel):
    phrase: str
    mode: str
    value: int | None = None


class SensitiveFieldDefinition(BaseModel):
    table: str
    field: str
    access: str = "deny"
    mask_pattern: str | None = None


class DrilldownRuleDefinition(BaseModel):
    metric_name: str
    dimensions: list[str] = Field(default_factory=list)
    description: str | None = None


class RoleScopeFilterDefinition(FilterCondition):
    pass


class RolePolicyDefinition(BaseModel):
    role: str
    user_ids: list[str] = Field(default_factory=list)
    filters: list[RoleScopeFilterDefinition] = Field(default_factory=list)
    description: str | None = None


class JoinColumnMapping(BaseModel):
    """A single column-pair used in a join ON clause."""

    from_column: str = Field(alias="from")
    to_column: str = Field(alias="to")

    model_config = ConfigDict(populate_by_name=True)


class JoinRelationDefinition(BaseModel):
    """Declares a joinable relationship between two tables in the semantic layer."""

    from_table: str
    to_table: str
    on: list[JoinColumnMapping] = Field(default_factory=list)
    type: str = "left"
    description: str | None = None


class SemanticConfig(BaseModel):
    metrics: list[SemanticMetricDefinition] = Field(default_factory=list)
    dimensions: list[SemanticDimensionDefinition] = Field(default_factory=list)
    business_terms: list[BusinessTermDefinition] = Field(default_factory=list)
    time_rules: list[TimeRuleDefinition] = Field(default_factory=list)
    sensitive_fields: list[SensitiveFieldDefinition] = Field(default_factory=list)
    drilldown_rules: list[DrilldownRuleDefinition] = Field(default_factory=list)
    role_policies: list[RolePolicyDefinition] = Field(default_factory=list)
    join_relations: list[JoinRelationDefinition] = Field(default_factory=list)
    default_entity_table: str | None = None


class SemanticModelUpdate(BaseModel):
    config: SemanticConfig


class SemanticModelRead(BaseModel):
    datasource_id: str
    config: SemanticConfig
    updated_at: datetime | None = None
    current_revision: int | None = None


class SemanticDiffBucketRead(BaseModel):
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    updated: list[str] = Field(default_factory=list)


class SemanticConfigDiffRead(BaseModel):
    metrics: SemanticDiffBucketRead = Field(default_factory=SemanticDiffBucketRead)
    dimensions: SemanticDiffBucketRead = Field(default_factory=SemanticDiffBucketRead)
    business_terms: SemanticDiffBucketRead = Field(default_factory=SemanticDiffBucketRead)
    time_rules: SemanticDiffBucketRead = Field(default_factory=SemanticDiffBucketRead)
    sensitive_fields: SemanticDiffBucketRead = Field(default_factory=SemanticDiffBucketRead)
    drilldown_rules: SemanticDiffBucketRead = Field(default_factory=SemanticDiffBucketRead)
    role_policies: SemanticDiffBucketRead = Field(default_factory=SemanticDiffBucketRead)
    default_entity_table_change: dict[str, str | None] | None = None
    change_count: int = 0


class SemanticRevisionSummaryRead(BaseModel):
    id: str
    datasource_id: str
    semantic_model_id: str
    revision_number: int
    operation: str = "upsert"
    based_on_revision_id: str | None = None
    diff_summary: SemanticConfigDiffRead = Field(default_factory=SemanticConfigDiffRead)
    created_by_user_id: str | None = None
    created_by_role: str | None = None
    created_at: datetime


class SemanticRevisionDetailRead(SemanticRevisionSummaryRead):
    config: SemanticConfig


class SemanticRevisionListRead(BaseModel):
    datasource_id: str
    current_revision: int | None = None
    revisions: list[SemanticRevisionSummaryRead] = Field(default_factory=list)


class SemanticMetricSuggestion(BaseModel):
    name: str
    expression: str
    source_table: str
    display_name: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    default_time_column: str | None = None
    confidence: float = 0.0
    reasons: list[str] = Field(default_factory=list)


class SemanticDimensionSuggestion(BaseModel):
    name: str
    source_table: str
    column: str
    display_name: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    drilldown_to: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    reasons: list[str] = Field(default_factory=list)


class SemanticSuggestionRead(BaseModel):
    datasource_id: str
    snapshot_version: int | None = None
    generated_at: datetime
    suggested_config: SemanticConfig
    metric_suggestions: list[SemanticMetricSuggestion] = Field(default_factory=list)
    dimension_suggestions: list[SemanticDimensionSuggestion] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    profile_summary: dict[str, Any] = Field(default_factory=dict)


class SemanticBootstrapRequest(BaseModel):
    industry_template: str | None = None
    dictionary_text: str | None = None


class SemanticAnalysisTemplateRead(BaseModel):
    key: str
    title: str
    question: str
    goal: str


class SemanticRecommendedActionRead(BaseModel):
    key: str
    label: str
    description: str
    target: str


class SemanticBootstrapRead(BaseModel):
    datasource_id: str
    generated_at: datetime
    industry_template: str | None = None
    industry_template_label: str | None = None
    suggested_config: SemanticConfig
    lightweight_starter_config: SemanticConfig
    notes: list[str] = Field(default_factory=list)
    readiness_summary: dict[str, Any] = Field(default_factory=dict)
    lightweight_readiness_summary: dict[str, Any] = Field(default_factory=dict)
    starter_questions: list[str] = Field(default_factory=list)
    analysis_templates: list[SemanticAnalysisTemplateRead] = Field(default_factory=list)
    recommended_actions: list[SemanticRecommendedActionRead] = Field(default_factory=list)
