from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any

from app.application.execution.service import ExecutionService
from app.application.planning.service import PlanningService
from app.application.sql.generator_service import SQLGeneratorService
from app.application.sql.repair_service import SQLRepairService
from app.application.understanding.service import UnderstandingService
from app.core.errors import DomainError
from app.infrastructure.llm.prompts import PromptService
from app.models.db import DatasourceModel
from app.models.enums import ExecutionErrorType, IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.utils.time_parser import detect_comparison_basis, parse_time_range
from evaluation.datasets.dataset_format import load_evaluation_cases
from evaluation.datasets.demo_environment import (
    DEFAULT_SCHEMA_SNAPSHOT,
    DEFAULT_SEMANTIC_CONFIG,
    seed_evaluation_demo,
)


class TrainingDatasetExporter:
    def __init__(
        self,
        *,
        schema_snapshot: dict[str, Any] | None = None,
        base_semantic_config: dict[str, Any] | None = None,
        repair_datasource_factory: Any | None = None,
    ) -> None:
        self.understanding_service = UnderstandingService()
        self.planning_service = PlanningService()
        self.sql_generator_service = SQLGeneratorService()
        self.prompt_service = PromptService()
        self.execution_service = ExecutionService()
        self.repair_service = SQLRepairService()
        self.schema_snapshot = copy.deepcopy(schema_snapshot or DEFAULT_SCHEMA_SNAPSHOT)
        self.base_semantic_config = copy.deepcopy(base_semantic_config or DEFAULT_SEMANTIC_CONFIG)
        self.repair_datasource_factory = (
            repair_datasource_factory or self._default_repair_datasource_factory
        )

    def export(
        self,
        dataset_path: Path,
        *,
        output_dir: Path,
    ) -> dict[str, Any]:
        _meta, dataset = load_evaluation_cases(dataset_path)

        output_dir.mkdir(parents=True, exist_ok=True)
        nl_ir_records: list[dict[str, Any]] = []
        nl_ir_instruction_records: list[dict[str, Any]] = []
        nl_ir_chat_records: list[dict[str, Any]] = []
        ir_sql_records: list[dict[str, Any]] = []
        error_repair_records: list[dict[str, Any]] = []
        knowledge_boundary_summary = {
            "default_entity_table_case_count": 0,
            "time_rule_case_count": 0,
            "role_policy_case_count": 0,
            "drilldown_rule_case_count": 0,
            "sensitive_field_case_count": 0,
            "business_term_case_count": 0,
        }
        repair_datasource = self.repair_datasource_factory(output_dir / ".runtime")

        for item in dataset:
            if not isinstance(item, dict):
                continue
            semantic_dict = self._case_semantic_config(item)
            semantic = SemanticConfig.model_validate(semantic_dict)
            request = self._build_target_ir(item, semantic)
            grounded_context = self.planning_service.ground_schema(
                str(item.get("question", "")),
                request,
                self.schema_snapshot,
                semantic,
            )
            plan = self.planning_service.build_query_plan(
                str(item.get("question", "")),
                request,
                grounded_context,
                semantic,
            )
            draft = self.sql_generator_service.generate(
                request,
                plan,
                grounded_context,
                semantic,
                row_limit=200,
            )
            compact_schema = self._compact_schema_context(self.schema_snapshot)
            semantic_json = semantic.model_dump(mode="json")
            knowledge_context = self._knowledge_context(semantic_json)
            self._accumulate_knowledge_boundary_summary(
                knowledge_boundary_summary, knowledge_context
            )
            target_ir_json = json.dumps(request.model_dump(mode="json"), ensure_ascii=False)

            nl_ir_records.append(
                {
                    "id": item.get("id"),
                    "task": "nl_to_ir",
                    "question": request.source_question,
                    "schema_context": compact_schema,
                    "semantic_context": semantic_json,
                    "knowledge_context": knowledge_context,
                    "target_ir": request.model_dump(mode="json"),
                    "label_source": "evaluation_expected_plus_heuristic_enrichment",
                    "metadata": item.get("metadata", {}),
                }
            )
            nl_ir_instruction_records.append(
                {
                    "id": item.get("id"),
                    "task": "nl_to_ir_instruction",
                    "instruction": self._build_nl_ir_instruction(),
                    "input": json.dumps(
                        {
                            "question": request.source_question,
                            "schema_context": compact_schema,
                            "semantic_context": semantic_json,
                            "knowledge_context": knowledge_context,
                        },
                        ensure_ascii=False,
                    ),
                    "output": target_ir_json,
                    "metadata": item.get("metadata", {}),
                }
            )
            nl_ir_chat_records.append(
                {
                    "id": item.get("id"),
                    "task": "nl_to_ir_chat",
                    "messages": self._build_nl_ir_chat_messages(
                        question=request.source_question or "",
                        semantic=semantic_json,
                        knowledge_context=knowledge_context,
                        snapshot=compact_schema,
                        request=request.model_dump(mode="json"),
                    ),
                    "knowledge_context": knowledge_context,
                    "metadata": item.get("metadata", {}),
                }
            )
            ir_sql_records.append(
                {
                    "id": item.get("id"),
                    "task": "ir_to_sql",
                    "question": request.source_question,
                    "input_ir": request.model_dump(mode="json"),
                    "schema_context": compact_schema,
                    "semantic_context": semantic_json,
                    "knowledge_context": knowledge_context,
                    "grounded_context": grounded_context,
                    "query_plan": plan.model_dump(mode="json"),
                    "target_sql_draft": draft.model_dump(mode="json"),
                    "target_sql": self._collect_sql_targets(draft),
                    "label_source": "compiler_generated_from_target_ir",
                    "metadata": item.get("metadata", {}),
                }
            )
            error_repair_record = self._build_error_repair_record(
                item=item,
                semantic=semantic,
                request=request,
                knowledge_context=knowledge_context,
                grounded_context=grounded_context,
                plan=plan,
                draft=draft,
                datasource=repair_datasource,
            )
            if error_repair_record is not None:
                error_repair_records.append(error_repair_record)

        nl_ir_path = output_dir / "nl_ir.jsonl"
        nl_ir_instruction_path = output_dir / "nl_ir_instruction.jsonl"
        nl_ir_chat_path = output_dir / "nl_ir_chat.jsonl"
        ir_sql_path = output_dir / "ir_sql.jsonl"
        error_repair_path = output_dir / "error_repair.jsonl"
        nl_ir_path.write_text(self._to_jsonl(nl_ir_records), encoding="utf-8")
        nl_ir_instruction_path.write_text(
            self._to_jsonl(nl_ir_instruction_records), encoding="utf-8"
        )
        nl_ir_chat_path.write_text(self._to_jsonl(nl_ir_chat_records), encoding="utf-8")
        ir_sql_path.write_text(self._to_jsonl(ir_sql_records), encoding="utf-8")
        error_repair_path.write_text(self._to_jsonl(error_repair_records), encoding="utf-8")

        manifest = {
            "dataset_path": str(dataset_path),
            "output_dir": str(output_dir),
            "case_count": len(nl_ir_records),
            "knowledge_boundary_summary": knowledge_boundary_summary,
            "files": {
                "nl_ir": str(nl_ir_path),
                "nl_ir_instruction": str(nl_ir_instruction_path),
                "nl_ir_chat": str(nl_ir_chat_path),
                "ir_sql": str(ir_sql_path),
                "error_repair": str(error_repair_path),
            },
        }
        (output_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest

    def _build_error_repair_record(
        self,
        *,
        item: dict[str, Any],
        semantic: SemanticConfig,
        request: StructuredQueryRequest,
        knowledge_context: dict[str, Any],
        grounded_context: dict[str, Any],
        plan: Any,
        draft: Any,
        datasource: DatasourceModel,
    ) -> dict[str, Any] | None:
        initial_result = self._execute_or_capture_failure(datasource, semantic, draft)
        if (
            initial_result.status == "success"
            and initial_result.error_type != ExecutionErrorType.EMPTY_RESULT
        ):
            return None

        repaired_draft, repaired_result, attempts = self.repair_service.attempt_repair(
            datasource,
            semantic,
            request,
            plan,
            grounded_context,
            draft,
            initial_result,
            row_limit=200,
        )
        if not attempts:
            return None

        return {
            "id": item.get("id"),
            "task": "error_to_repair",
            "question": request.source_question,
            "input_ir": request.model_dump(mode="json"),
            "knowledge_context": knowledge_context,
            "grounded_context": grounded_context,
            "initial_sql_draft": draft.model_dump(mode="json"),
            "initial_compiler_contracts": self._collect_compiler_contracts(draft),
            "initial_failure": initial_result.model_dump(mode="json"),
            "repair_attempts": attempts,
            "repair_categories": self._collect_repair_categories(attempts),
            "runtime_binding_repair_attempted": self._has_repair_category(
                attempts, "runtime_binding"
            ),
            "operator_chain_repair_attempted": self._has_repair_category(
                attempts, "operator_chain"
            ),
            "target_repaired_sql_draft": repaired_draft.model_dump(mode="json")
            if repaired_draft
            else None,
            "target_repaired_sql": self._collect_sql_targets(repaired_draft)
            if repaired_draft
            else [],
            "target_repaired_compiler_contracts": self._collect_compiler_contracts(repaired_draft),
            "final_execution_result": repaired_result.model_dump(mode="json")
            if repaired_result
            else None,
            "repair_succeeded": repaired_result is not None,
            "label_source": "execution_feedback_repair",
            "metadata": item.get("metadata", {}),
        }

    def _execute_or_capture_failure(
        self,
        datasource: DatasourceModel,
        semantic: SemanticConfig,
        draft: Any,
    ) -> ExecutionResult:
        try:
            return self.execution_service.execute(datasource, semantic, draft)
        except DomainError as exc:
            payload = exc.detail if isinstance(exc.detail, dict) else {}
            if not payload:
                payload = {
                    "status": "failed",
                    "error_type": ExecutionErrorType.UNKNOWN.value,
                    "message": exc.message,
                }
            return ExecutionResult.model_validate(payload)

    def _build_target_ir(
        self, item: dict[str, Any], semantic: SemanticConfig
    ) -> StructuredQueryRequest:
        question = str(item.get("question", ""))
        expected = item.get("expected") if isinstance(item.get("expected"), dict) else {}
        clarification_answers = (
            item.get("clarification_answers")
            if isinstance(item.get("clarification_answers"), dict)
            else {}
        )
        metrics = [value for value in expected.get("metrics", []) if isinstance(value, str)]
        dimensions = [value for value in expected.get("dimensions", []) if isinstance(value, str)]
        overrides = {
            key: value for key, value in clarification_answers.items() if isinstance(value, str)
        }
        parsed_time_range = None
        if overrides.get("time_range"):
            parsed_time_range = parse_time_range(
                overrides["time_range"], time_rules=semantic.time_rules
            )
        if parsed_time_range is None:
            parsed_time_range = parse_time_range(question, time_rules=semantic.time_rules)

        comparison_basis = detect_comparison_basis(question)
        metric_map = {metric.name: metric for metric in semantic.metrics}
        business_object = semantic.default_entity_table
        if metrics:
            first_metric = metric_map.get(metrics[0])
            if first_metric is not None:
                business_object = first_metric.source_table

        raw_intent = expected.get("intent_type")
        intent_type = (
            IntentType(raw_intent)
            if isinstance(raw_intent, str) and raw_intent in {intent.value for intent in IntentType}
            else IntentType.UNKNOWN
        )
        drilldown_target = (
            dimensions[-1] if expected.get("strategy") == "multi_step" and dimensions else None
        )
        aggregation_mode = self._derive_aggregation_mode(question, intent_type, comparison_basis)
        evidence_expectation = self._derive_evidence_expectation(intent_type)
        clarified_slots = self._derive_clarified_slots(clarification_answers)
        metric_filters = expected.get("metric_filters", [])
        result_limit = expected.get("result_limit")
        partition_dimensions = expected.get("partition_dimensions", [])
        ranking_order = expected.get("ranking_order")
        ranking_window_function = expected.get("ranking_window_function")

        return StructuredQueryRequest(
            ir_version="1.0",
            source_question=question,
            intent_type=intent_type,
            business_object=business_object,
            metrics=metrics,
            dimensions=dimensions,
            time_range=parsed_time_range,
            filters=[],
            metric_filters=metric_filters,
            result_limit=result_limit,
            partition_dimensions=partition_dimensions,
            ranking_order=ranking_order,
            ranking_window_function=ranking_window_function,
            comparison_basis=comparison_basis,
            drilldown_target=drilldown_target,
            aggregation_mode=aggregation_mode,
            evidence_expectation=evidence_expectation,
            clarified_slots=clarified_slots,
            requires_clarification=bool(expected.get("requires_clarification")),
            assumptions=["训练导出样本基于评测期望标签生成"],
            confidence=0.95,
        )

    def _case_semantic_config(self, item: dict[str, Any]) -> dict[str, Any]:
        config = copy.deepcopy(self.base_semantic_config)
        setup = item.get("setup")
        if not isinstance(setup, dict):
            return config

        semantic_overrides = setup.get("semantic_overrides")
        if not isinstance(semantic_overrides, dict):
            return config

        metric_overrides = semantic_overrides.get("metrics")
        if isinstance(metric_overrides, dict):
            for metric in config.get("metrics", []):
                overrides = metric_overrides.get(metric.get("name"))
                if isinstance(overrides, dict):
                    metric.update(overrides)

        dimension_overrides = semantic_overrides.get("dimensions")
        if isinstance(dimension_overrides, dict):
            for dimension in config.get("dimensions", []):
                overrides = dimension_overrides.get(dimension.get("name"))
                if isinstance(overrides, dict):
                    dimension.update(overrides)

        if "default_entity_table" in semantic_overrides:
            config["default_entity_table"] = semantic_overrides["default_entity_table"]
        return config

    def _default_repair_datasource_factory(self, runtime_dir: Path) -> DatasourceModel:
        repair_demo_db_path = seed_evaluation_demo(runtime_dir / "repair-export.sqlite")
        return DatasourceModel(
            name="training-export-demo",
            db_type="sqlite",
            database_name=str(repair_demo_db_path),
            options_json={},
        )

    def _compact_schema_context(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        return {
            "dialect": snapshot.get("dialect", ""),
            "tables": [
                {
                    "name": table.get("name", ""),
                    "columns": [column.get("name", "") for column in table.get("columns", [])],
                }
                for table in snapshot.get("tables", [])
                if table.get("name")
            ],
        }

    def _knowledge_context(self, semantic: dict[str, Any]) -> dict[str, Any]:
        return {
            "default_entity_table": semantic.get("default_entity_table"),
            "time_rules": semantic.get("time_rules", []),
            "role_policies": semantic.get("role_policies", []),
            "drilldown_rules": semantic.get("drilldown_rules", []),
            "sensitive_fields": semantic.get("sensitive_fields", []),
            "business_terms": semantic.get("business_terms", []),
        }

    def _accumulate_knowledge_boundary_summary(
        self,
        summary: dict[str, int],
        knowledge_context: dict[str, Any],
    ) -> None:
        if knowledge_context.get("default_entity_table"):
            summary["default_entity_table_case_count"] += 1
        if knowledge_context.get("time_rules"):
            summary["time_rule_case_count"] += 1
        if knowledge_context.get("role_policies"):
            summary["role_policy_case_count"] += 1
        if knowledge_context.get("drilldown_rules"):
            summary["drilldown_rule_case_count"] += 1
        if knowledge_context.get("sensitive_fields"):
            summary["sensitive_field_case_count"] += 1
        if knowledge_context.get("business_terms"):
            summary["business_term_case_count"] += 1

    def _collect_sql_targets(self, draft: Any) -> list[dict[str, Any]]:
        return [
            {
                "step_id": step.step_id,
                "execution_mode": step.execution_mode,
                "sql": step.sql,
            }
            for step in draft.steps
        ]

    def _collect_compiler_contracts(self, draft: Any) -> dict[str, list[str]]:
        if draft is None:
            return {
                "dependency_signatures": [],
                "cross_step_input_signatures": [],
                "source_step_graph_signatures": [],
                "wrapper_chain_signatures": [],
                "post_node_chain_signatures": [],
                "step_graph_signatures": [],
                "plan_segment_signatures": [],
            }
        dependency_signatures: list[str] = []
        cross_step_input_signatures: list[str] = []
        source_step_graph_signatures: list[str] = []
        wrapper_chain_signatures: list[str] = []
        post_node_chain_signatures: list[str] = []
        step_graph_signatures: list[str] = []
        plan_segment_signatures: list[str] = []
        for step in getattr(draft, "steps", []):
            derived_spec = getattr(step, "derived_spec", None) or {}
            dependency_signature = str(
                derived_spec.get("compiled_dependency_signature") or ""
            ).strip()
            if dependency_signature:
                dependency_signatures.append(dependency_signature)
            cross_step_signature = self._compiled_cross_step_input_signature(
                derived_spec.get("compiled_cross_step_input_nodes")
            )
            if cross_step_signature:
                cross_step_input_signatures.append(cross_step_signature)
            source_step_graph_signature = str(
                derived_spec.get("compiled_source_step_graph_signature") or ""
            ).strip()
            if source_step_graph_signature:
                source_step_graph_signatures.append(source_step_graph_signature)
            wrapper_signature = self._compiled_chain_signature(
                derived_spec.get("compiled_wrapper_chain")
            )
            if wrapper_signature:
                wrapper_chain_signatures.append(wrapper_signature)
            post_signature = self._compiled_chain_signature(
                derived_spec.get("compiled_post_node_chain")
            )
            if post_signature:
                post_node_chain_signatures.append(post_signature)
            step_graph_signature = str(
                derived_spec.get("compiled_step_graph_signature") or ""
            ).strip()
            if step_graph_signature:
                step_graph_signatures.append(step_graph_signature)
            plan_segment_signature = self._compiled_plan_segment_signature(
                derived_spec.get("compiled_plan_segment")
            )
            if plan_segment_signature:
                plan_segment_signatures.append(plan_segment_signature)
        return {
            "dependency_signatures": list(dict.fromkeys(dependency_signatures)),
            "cross_step_input_signatures": list(dict.fromkeys(cross_step_input_signatures)),
            "source_step_graph_signatures": list(dict.fromkeys(source_step_graph_signatures)),
            "wrapper_chain_signatures": list(dict.fromkeys(wrapper_chain_signatures)),
            "post_node_chain_signatures": list(dict.fromkeys(post_node_chain_signatures)),
            "step_graph_signatures": list(dict.fromkeys(step_graph_signatures)),
            "plan_segment_signatures": list(dict.fromkeys(plan_segment_signatures)),
        }

    def _collect_repair_categories(self, attempts: list[dict[str, Any]]) -> list[str]:
        categories: list[str] = []
        for attempt in attempts:
            payload = attempt.get("categories", []) if isinstance(attempt, dict) else []
            if not isinstance(payload, list):
                continue
            for category in payload:
                if isinstance(category, str) and category:
                    categories.append(category)
        return list(dict.fromkeys(categories))

    def _has_repair_category(self, attempts: list[dict[str, Any]], category_name: str) -> bool:
        return category_name in self._collect_repair_categories(attempts)

    def _compiled_chain_signature(self, payload: Any) -> str | None:
        if not isinstance(payload, list):
            return None
        node_types = [
            str(item.get("node_type") or "").strip()
            for item in payload
            if isinstance(item, dict) and str(item.get("node_type") or "").strip()
        ]
        if not node_types:
            return None
        return " -> ".join(node_types)

    def _compiled_cross_step_input_signature(self, payload: Any) -> str | None:
        if not isinstance(payload, list):
            return None
        parts: list[str] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            node_id = str(item.get("node_id") or "").strip()
            node_type = str(item.get("node_type") or "").strip()
            source_step_id = str(item.get("source_step_id") or "").strip()
            if not node_id or not node_type or not source_step_id:
                continue
            parts.append(f"{node_id}[{node_type}@{source_step_id}]")
        if not parts:
            return None
        return " -> ".join(parts)

    def _compiled_plan_segment_signature(self, payload: Any) -> str | None:
        if not isinstance(payload, dict):
            return None
        signature = str(payload.get("segment_signature") or "").strip()
        if signature:
            return signature
        step_id = str(payload.get("step_id") or "").strip()
        segment_kind = str(payload.get("segment_kind") or "").strip()
        terminal_node_type = str(payload.get("terminal_node_type") or "").strip()
        operation = str(payload.get("operation") or "").strip()
        segment_node_ids = [
            str(node_id).strip()
            for node_id in payload.get("segment_node_ids", [])
            if str(node_id).strip()
        ]
        wrapper_node_ids = [
            str(node_id).strip()
            for node_id in payload.get("wrapper_node_ids", [])
            if str(node_id).strip()
        ]
        post_node_ids = [
            str(node_id).strip()
            for node_id in payload.get("post_node_ids", [])
            if str(node_id).strip()
        ]
        cross_step_input_node_ids = [
            str(node_id).strip()
            for node_id in payload.get("cross_step_input_node_ids", [])
            if str(node_id).strip()
        ]
        source_step_ids = [
            str(step_id_value).strip()
            for step_id_value in payload.get("source_step_ids", [])
            if str(step_id_value).strip()
        ]
        parts: list[str] = []
        if step_id:
            parts.append(step_id)
        segment_label = operation or terminal_node_type or segment_kind
        if segment_label:
            parts.append(segment_label)
        if segment_node_ids:
            parts.append(f"segment={' -> '.join(segment_node_ids)}")
        if wrapper_node_ids:
            parts.append(f"wrapper={' -> '.join(wrapper_node_ids)}")
        if post_node_ids:
            parts.append(f"post={' -> '.join(post_node_ids)}")
        if cross_step_input_node_ids:
            parts.append(f"xstep={' -> '.join(cross_step_input_node_ids)}")
        if source_step_ids:
            parts.append(f"sources={' -> '.join(source_step_ids)}")
        if not parts:
            return None
        return " | ".join(parts)

    def _derive_aggregation_mode(
        self,
        question: str,
        intent: IntentType,
        comparison_basis: str | None,
    ) -> str:
        if any(keyword in question for keyword in ["贡献", "占比", "构成"]):
            return "share_of_total"
        if comparison_basis or intent == IntentType.COMPARISON:
            return "comparison"
        if intent == IntentType.RANKING:
            return "ranking"
        if intent == IntentType.TREND:
            return "trend"
        return "aggregate"

    def _derive_evidence_expectation(self, intent: IntentType) -> str:
        if intent in {IntentType.REASON, IntentType.ANOMALY}:
            return "strict"
        if intent in {IntentType.COMPARISON, IntentType.TREND}:
            return "standard"
        return "basic"

    def _derive_clarified_slots(self, answers: dict[str, Any]) -> list[str]:
        slots: list[str] = []
        slot_aliases = {
            "metric": "metric",
            "dimension": "dimension",
            "business_object": "business_object",
            "time_range": "time_range",
            "time_range_start": "time_range",
            "time_range_end": "time_range",
        }
        for key in answers:
            normalized = slot_aliases.get(key)
            if normalized and normalized not in slots:
                slots.append(normalized)
        return slots

    def _to_jsonl(self, rows: list[dict[str, Any]]) -> str:
        return "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + (
            "\n" if rows else ""
        )

    def _build_nl_ir_instruction(self) -> str:
        return (
            "你是 InsightSQL 的业务理解模型。"
            "请根据输入中的 question、schema_context 和 semantic_context，"
            "输出严格合法的当前 IR JSON，不要输出 JSON 之外的任何内容。"
        )

    def _build_nl_ir_chat_messages(
        self,
        *,
        question: str,
        semantic: dict[str, Any],
        knowledge_context: dict[str, Any],
        snapshot: dict[str, Any],
        request: dict[str, Any],
    ) -> list[dict[str, str]]:
        variables = {
            "semantic_metrics": [
                {
                    "name": metric.get("name"),
                    "display_name": metric.get("display_name"),
                    "source_table": metric.get("source_table"),
                    "default_time_column": metric.get("default_time_column"),
                }
                for metric in semantic.get("metrics", [])
            ],
            "semantic_dimensions": [
                {
                    "name": dimension.get("name"),
                    "display_name": dimension.get("display_name"),
                    "source_table": dimension.get("source_table"),
                    "column": dimension.get("column"),
                }
                for dimension in semantic.get("dimensions", [])
            ],
            "schema_summary": snapshot.get("tables", [])[:5],
            "knowledge_context": knowledge_context,
            "default_entity_table": knowledge_context.get("default_entity_table"),
            "semantic_time_rules": knowledge_context.get("time_rules", []),
            "semantic_role_policies": knowledge_context.get("role_policies", []),
            "semantic_drilldown_rules": knowledge_context.get("drilldown_rules", []),
            "semantic_sensitive_fields": knowledge_context.get("sensitive_fields", []),
            "raw_question": question,
            "current_request": request,
            "clarification_candidates": [],
            "allowed_metrics": [metric.get("name") for metric in semantic.get("metrics", [])],
            "allowed_dimensions": [
                dimension.get("name") for dimension in semantic.get("dimensions", [])
            ],
            "allowed_tables": [
                table.get("name") for table in snapshot.get("tables", []) if table.get("name")
            ],
            "few_shot_examples": [],
        }
        return [
            {
                "role": "system",
                "content": self.prompt_service.render("understanding", "system", variables),
            },
            {
                "role": "user",
                "content": self.prompt_service.render("understanding", "user", variables),
            },
            {
                "role": "assistant",
                "content": json.dumps(request, ensure_ascii=False),
            },
        ]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export NL->IR and IR->SQL JSONL datasets from local evaluation cases."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "sme_suite.json"
        ),
        help="Path to evaluation dataset JSON.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports"),
        help="Directory for exported JSONL files.",
    )
    args = parser.parse_args()

    exporter = TrainingDatasetExporter()
    manifest = exporter.export(Path(args.dataset), output_dir=Path(args.output_dir))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
