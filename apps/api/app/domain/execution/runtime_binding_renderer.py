from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models.result_schemas import (
    ExecutionDataset,
)


@dataclass(frozen=True)
class RuntimeBoundSQL:
    sql: str
    bind_params: dict[str, Any]


class RuntimeBindingRenderer:
    """Render cross-step runtime placeholders as SQLAlchemy named parameters."""

    def render(
        self,
        sql: str,
        runtime_bindings: list[Any],
        dataset_map: dict[str, ExecutionDataset],
    ) -> RuntimeBoundSQL:
        rendered_sql = sql
        bind_params: dict[str, Any] = {}
        for binding in runtime_bindings:
            source_dataset = dataset_map.get(binding.source_step_id)
            if source_dataset is None:
                raise ValueError(f"运行时绑定失败：缺少前置步骤 {binding.source_step_id} 的结果")
            if not source_dataset.rows:
                raise ValueError(
                    f"运行时绑定失败：前置步骤 {binding.source_step_id} 结果为空，无法继续下钻"
                )

            source_row = source_dataset.rows[0]
            if binding.source_field not in source_row:
                raise ValueError(
                    f"运行时绑定失败：前置步骤 {binding.source_step_id} 不包含字段 {binding.source_field}"
                )

            raw_name = f"{binding.source_step_id}_{binding.source_field}"
            param_name = "".join(c if c.isalnum() else "_" for c in raw_name)
            placeholder = "{{" + f"{binding.source_step_id}.{binding.source_field}" + "}}"
            rendered_sql = rendered_sql.replace(placeholder, f":{param_name}")
            bind_params[param_name] = source_row.get(binding.source_field)

        return RuntimeBoundSQL(sql=rendered_sql, bind_params=bind_params)
