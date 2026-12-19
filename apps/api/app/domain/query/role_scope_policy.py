from __future__ import annotations

from app.models.query_contracts import (
    FilterCondition,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class RoleScopePolicy:
    def apply_request_scope(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        *,
        actor_role: str,
        actor_user_id: str,
    ) -> tuple[StructuredQueryRequest, list[dict[str, object]]]:
        scoped_request = request.model_copy(deep=True)
        # 合并 user filters + 已有 scoped_filters 用于去重判断
        all_existing = [*scoped_request.filters, *scoped_request.scoped_filters]
        dimension_names = {dimension.name for dimension in semantic.dimensions}
        applied_entries: list[dict[str, object]] = []
        new_scoped: list[FilterCondition] = list(scoped_request.scoped_filters)

        for policy in semantic.role_policies:
            if policy.role != actor_role:
                continue
            if policy.user_ids and actor_user_id not in policy.user_ids:
                continue

            applied_filters: list[dict[str, object]] = []
            skipped_filters: list[dict[str, object]] = []
            for filter_definition in policy.filters:
                filter_payload = {
                    "dimension_name": filter_definition.dimension_name,
                    "operator": filter_definition.operator,
                    "value": filter_definition.value,
                }
                if filter_definition.dimension_name not in dimension_names:
                    skipped_filters.append({**filter_payload, "reason": "dimension_not_found"})
                    continue
                if any(
                    current.dimension_name == filter_payload["dimension_name"]
                    and (current.operator or "=") == filter_payload["operator"]
                    and current.value == filter_payload["value"]
                    for current in all_existing
                ):
                    skipped_filters.append({**filter_payload, "reason": "duplicate"})
                    continue
                validated = FilterCondition.model_validate(filter_payload)
                new_scoped.append(validated)
                all_existing.append(validated)
                applied_filters.append(filter_payload)

            if applied_filters or skipped_filters:
                applied_entries.append(
                    {
                        "role": policy.role,
                        "user_ids": policy.user_ids,
                        "description": policy.description,
                        "applied_filters": applied_filters,
                        "skipped_filters": skipped_filters,
                    }
                )

        scoped_request.scoped_filters = new_scoped
        applied_count = 0
        for entry in applied_entries:
            applied_filters_payload = entry.get("applied_filters")
            if isinstance(applied_filters_payload, list):
                applied_count += len(applied_filters_payload)
        if applied_count:
            scoped_request.assumptions = list(
                dict.fromkeys(
                    [
                        *scoped_request.assumptions,
                        f"已按角色 {actor_role} 自动附加 {applied_count} 个数据范围过滤条件",
                    ]
                )
            )
        return scoped_request, applied_entries
