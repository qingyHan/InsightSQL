from __future__ import annotations

from typing import Any

from app.domain.execution.contract_validator import ExecutionContractValidator
from app.domain.execution.errors import DependencyContractDriftError
from app.models.result_schemas import (
    ExecutionDataset,
)


class DerivedDatasetExecutor:
    """Execute in-memory derived dataset operations over prior step outputs."""

    def __init__(self, contract_validator: ExecutionContractValidator | None = None) -> None:
        self.contract_validator = contract_validator or ExecutionContractValidator()

    def execute(
        self,
        step: Any,
        dataset_map: dict[str, ExecutionDataset],
    ) -> ExecutionDataset:
        derived_spec = step.derived_spec or {}
        operation = derived_spec.get("operation")
        if operation == "share_of_total":
            return self.execute_share_of_total(step, dataset_map, derived_spec)
        if operation == "compare_datasets":
            return self.execute_dataset_comparison(step, dataset_map, derived_spec)
        raise ValueError(f"暂不支持的派生执行操作: {operation}")

    def dependencies(self, step: Any) -> list[str]:
        derived_spec = step.derived_spec or {}
        dependency_contract = self.contract_validator.compiled_dependency_contract(derived_spec)
        if dependency_contract:
            dependency_ids = [
                str(item.get("source_step_id") or "").strip()
                for item in dependency_contract
                if isinstance(item, dict) and str(item.get("source_step_id") or "").strip()
            ]
            if dependency_ids:
                return list(dict.fromkeys(dependency_ids))
        operation = derived_spec.get("operation")
        if operation == "share_of_total":
            source_step_id = str(derived_spec.get("source_step_id") or "")
            return [source_step_id] if source_step_id else []
        if operation == "compare_datasets":
            dependencies = [
                str(derived_spec.get("current_step_id") or "main"),
                str(derived_spec.get("baseline_step_id") or "comparison"),
            ]
            return [item for item in dependencies if item]
        return []

    def execute_share_of_total(
        self,
        step: Any,
        dataset_map: dict[str, ExecutionDataset],
        derived_spec: dict[str, Any],
    ) -> ExecutionDataset:
        source_step_id, dimension_field = self.resolve_share_of_total_dependency(
            step, derived_spec
        )
        source_dataset = dataset_map.get(source_step_id)
        if source_dataset is None:
            raise ValueError(f"派生汇总失败：缺少前置步骤 {source_step_id} 的结果")
        if not source_dataset.rows:
            raise ValueError(f"派生汇总失败：前置步骤 {source_step_id} 结果为空")

        if not dimension_field:
            dimension_field = str(source_dataset.columns[0] if source_dataset.columns else "")
        metric_field = str(derived_spec.get("metric_field") or self.first_numeric_column(source_dataset))
        if metric_field not in source_dataset.columns:
            raise ValueError(
                f"派生汇总失败：前置步骤 {source_step_id} 不包含指标字段 {metric_field}"
            )

        numeric_rows = [
            row for row in source_dataset.rows if isinstance(row.get(metric_field), (int, float))
        ]
        if not numeric_rows:
            raise ValueError(f"派生汇总失败：前置步骤 {source_step_id} 不包含可汇总的数值指标")

        total = sum(float(row.get(metric_field, 0)) for row in numeric_rows)
        sorted_rows = sorted(
            numeric_rows, key=lambda row: float(row.get(metric_field, 0)), reverse=True
        )
        metric_values = [round(float(row.get(metric_field, 0)), 4) for row in sorted_rows]
        share_ratios = [
            round(metric_value / total, 4) if total else 0.0 for metric_value in metric_values
        ]
        if total and share_ratios:
            residual = round(1.0 - sum(share_ratios), 4)
            if residual:
                adjustment_index = max(
                    range(len(metric_values)),
                    key=lambda index: abs(metric_values[index]),
                )
                share_ratios[adjustment_index] = round(
                    share_ratios[adjustment_index] + residual,
                    4,
                )

        derived_rows: list[dict[str, Any]] = []
        for row, metric_value, share_ratio in zip(
            sorted_rows,
            metric_values,
            share_ratios,
            strict=False,
        ):
            derived_rows.append(
                {
                    dimension_field: row.get(dimension_field),
                    metric_field: metric_value,
                    "贡献占比": share_ratio,
                }
            )

        return ExecutionDataset(
            step_id=step.step_id,
            title=step.rationale,
            columns=[dimension_field, metric_field, "贡献占比"],
            rows=derived_rows,
            row_count=len(derived_rows),
        )

    def execute_dataset_comparison(
        self,
        step: Any,
        dataset_map: dict[str, ExecutionDataset],
        derived_spec: dict[str, Any],
    ) -> ExecutionDataset:
        current_step_id, baseline_step_id, dimension_field = (
            self.resolve_dataset_comparison_dependencies(
                step,
                derived_spec,
            )
        )
        current_dataset = dataset_map.get(current_step_id)
        baseline_dataset = dataset_map.get(baseline_step_id)
        if current_dataset is None:
            raise ValueError(f"变化拆解失败：缺少当前步骤 {current_step_id} 的结果")
        if baseline_dataset is None:
            raise ValueError(f"变化拆解失败：缺少对比步骤 {baseline_step_id} 的结果")
        if not current_dataset.rows and not baseline_dataset.rows:
            raise ValueError("变化拆解失败：当前结果和对比结果都为空")

        if not dimension_field:
            dimension_field = str(current_dataset.columns[0] or baseline_dataset.columns[0])
        metric_field = str(
            derived_spec.get("metric_field")
            or self.resolve_metric_field(current_dataset, baseline_dataset)
        )
        baseline_metric_field = (
            metric_field
            if metric_field in baseline_dataset.columns
            else self.first_numeric_column(baseline_dataset)
        )
        if metric_field not in current_dataset.columns:
            raise ValueError(
                f"变化拆解失败：当前步骤 {current_step_id} 不包含指标字段 {metric_field}"
            )

        ordered_keys = self.ordered_dimension_keys(
            current_dataset, baseline_dataset, dimension_field
        )
        derived_rows: list[dict[str, Any]] = []
        for label in ordered_keys:
            current_row = self.find_row_by_dimension(current_dataset, dimension_field, label)
            baseline_row = self.find_row_by_dimension(baseline_dataset, dimension_field, label)
            current_value = self.coerce_numeric(
                current_row.get(metric_field) if current_row else None
            )
            baseline_value = self.coerce_numeric(
                baseline_row.get(baseline_metric_field) if baseline_row else None
            )
            delta = round(current_value - baseline_value, 4)
            ratio = round(delta / baseline_value, 4) if baseline_value else None
            derived_rows.append(
                {
                    dimension_field: label,
                    metric_field: round(current_value, 4),
                    "对比基线": round(baseline_value, 4),
                    "变化值": delta,
                    "变化率": ratio,
                }
            )

        if not derived_rows:
            raise ValueError("变化拆解失败：当前结果和对比结果中均未找到可比维度")

        total_absolute_delta = sum(abs(float(row["变化值"])) for row in derived_rows)
        for row in derived_rows:
            row["变化贡献"] = (
                round(float(row["变化值"]) / total_absolute_delta, 4)
                if total_absolute_delta
                else 0.0
            )

        derived_rows.sort(key=lambda row: abs(float(row.get("变化值", 0))), reverse=True)
        return ExecutionDataset(
            step_id=step.step_id,
            title=step.rationale,
            columns=[dimension_field, metric_field, "对比基线", "变化值", "变化率", "变化贡献"],
            rows=derived_rows,
            row_count=len(derived_rows),
        )

    def first_numeric_column(self, dataset: ExecutionDataset) -> str:
        for column in dataset.columns[1:]:
            if any(isinstance(row.get(column), (int, float)) for row in dataset.rows):
                return column
        raise ValueError(f"派生汇总失败：数据集 {dataset.step_id} 不存在可用数值字段")

    def resolve_metric_field(
        self,
        current_dataset: ExecutionDataset,
        baseline_dataset: ExecutionDataset,
    ) -> str:
        for column in current_dataset.columns[1:]:
            if column in baseline_dataset.columns and any(
                isinstance(row.get(column), (int, float))
                for row in [*current_dataset.rows, *baseline_dataset.rows]
            ):
                return column
        return self.first_numeric_column(current_dataset)

    def ordered_dimension_keys(
        self,
        current_dataset: ExecutionDataset,
        baseline_dataset: ExecutionDataset,
        dimension_field: str,
    ) -> list[Any]:
        ordered: list[Any] = []
        for dataset in (current_dataset, baseline_dataset):
            for row in dataset.rows:
                label = row.get(dimension_field)
                if label not in ordered:
                    ordered.append(label)
        return ordered

    def find_row_by_dimension(
        self,
        dataset: ExecutionDataset,
        dimension_field: str,
        label: Any,
    ) -> dict[str, Any] | None:
        return next((row for row in dataset.rows if row.get(dimension_field) == label), None)

    def coerce_numeric(self, value: Any) -> float:
        if isinstance(value, (int, float)):
            return float(value)
        return 0.0

    def resolve_share_of_total_dependency(
        self,
        step: Any,
        derived_spec: dict[str, Any],
    ) -> tuple[str, str]:
        source_step_id = str(derived_spec.get("source_step_id") or "").strip()
        dimension_field = str(derived_spec.get("dimension_field") or "").strip()
        dependency_contract = self.contract_validator.compiled_dependency_contract(derived_spec)
        if not dependency_contract:
            return source_step_id, dimension_field

        source_binding = next(
            (
                item
                for item in dependency_contract
                if isinstance(item, dict)
                and str(item.get("role") or "").strip() == "source"
                and str(item.get("source_step_id") or "").strip()
            ),
            None,
        )
        if source_binding is None:
            source_binding = next(
                (
                    item
                    for item in dependency_contract
                    if isinstance(item, dict) and str(item.get("source_step_id") or "").strip()
                ),
                None,
            )
        if source_binding is None:
            return source_step_id, dimension_field

        contract_source_step_id = str(source_binding.get("source_step_id") or "").strip()
        contract_dimension_field = str(source_binding.get("binding_dimension") or "").strip()
        self.contract_validator.raise_dependency_contract_drift(
            step,
            derived_spec,
            expected_value=contract_source_step_id,
            observed_value=source_step_id,
            field_name="source_step_id",
        )
        self.contract_validator.raise_dependency_contract_drift(
            step,
            derived_spec,
            expected_value=contract_dimension_field,
            observed_value=dimension_field,
            field_name="dimension_field",
        )
        return (
            contract_source_step_id or source_step_id,
            contract_dimension_field or dimension_field,
        )

    def resolve_dataset_comparison_dependencies(
        self,
        step: Any,
        derived_spec: dict[str, Any],
    ) -> tuple[str, str, str]:
        current_step_id = str(derived_spec.get("current_step_id") or "main").strip()
        baseline_step_id = str(derived_spec.get("baseline_step_id") or "comparison").strip()
        dimension_field = str(derived_spec.get("dimension_field") or "").strip()
        dependency_contract = self.contract_validator.compiled_dependency_contract(derived_spec)
        if not dependency_contract:
            return current_step_id, baseline_step_id, dimension_field

        contract_items = {
            str(item.get("role") or "").strip(): item
            for item in dependency_contract
            if isinstance(item, dict) and str(item.get("role") or "").strip()
        }
        current_item = contract_items.get("current")
        baseline_item = contract_items.get("baseline")
        if current_item is not None:
            contract_current_step_id = str(current_item.get("source_step_id") or "").strip()
            self.contract_validator.raise_dependency_contract_drift(
                step,
                derived_spec,
                expected_value=contract_current_step_id,
                observed_value=current_step_id,
                field_name="current_step_id",
            )
            if contract_current_step_id:
                current_step_id = contract_current_step_id
        if baseline_item is not None:
            contract_baseline_step_id = str(baseline_item.get("source_step_id") or "").strip()
            self.contract_validator.raise_dependency_contract_drift(
                step,
                derived_spec,
                expected_value=contract_baseline_step_id,
                observed_value=baseline_step_id,
                field_name="baseline_step_id",
            )
            if contract_baseline_step_id:
                baseline_step_id = contract_baseline_step_id

        contract_dimensions = list(
            dict.fromkeys(
                str(item.get("binding_dimension") or "").strip()
                for item in dependency_contract
                if isinstance(item, dict) and str(item.get("binding_dimension") or "").strip()
            )
        )
        if len(contract_dimensions) > 1:
            raise DependencyContractDriftError(
                self.contract_validator.dependency_contract_drift_message(
                    step_id=str(getattr(step, "step_id", "") or ""),
                    observed_signature=self.contract_validator.dependency_contract_signature(
                        derived_spec
                    ),
                    detail=(
                        "compiled_dependency_contract 对同一个 compare_datasets 步骤给出了多个 binding_dimension："
                        + "、".join(contract_dimensions)
                    ),
                )
            )
        if contract_dimensions:
            contract_dimension_field = contract_dimensions[0]
            self.contract_validator.raise_dependency_contract_drift(
                step,
                derived_spec,
                expected_value=contract_dimension_field,
                observed_value=dimension_field,
                field_name="dimension_field",
            )
            dimension_field = contract_dimension_field

        return current_step_id, baseline_step_id, dimension_field
