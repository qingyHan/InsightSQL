"""训练样本导出测试。

覆盖 NL-IR、IR-SQL JSONL 生成和 semantic time rule 进入 target IR。"""

from __future__ import annotations

import json
from pathlib import Path

import evaluation.training.training_export as training_export_module
from evaluation.training.training_export import TrainingDatasetExporter


def test_training_export_generates_nl_ir_and_ir_sql_jsonl(tmp_path: Path) -> None:
    exporter = TrainingDatasetExporter()
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    output_dir = tmp_path / "exports"

    manifest = exporter.export(dataset_path, output_dir=output_dir)

    nl_ir_path = output_dir / "nl_ir.jsonl"
    nl_ir_instruction_path = output_dir / "nl_ir_instruction.jsonl"
    nl_ir_chat_path = output_dir / "nl_ir_chat.jsonl"
    ir_sql_path = output_dir / "ir_sql.jsonl"
    error_repair_path = output_dir / "error_repair.jsonl"
    assert manifest["case_count"] > 0
    assert nl_ir_path.exists()
    assert nl_ir_instruction_path.exists()
    assert nl_ir_chat_path.exists()
    assert ir_sql_path.exists()
    assert error_repair_path.exists()

    nl_ir_rows = [json.loads(line) for line in nl_ir_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    nl_ir_instruction_rows = [json.loads(line) for line in nl_ir_instruction_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    nl_ir_chat_rows = [json.loads(line) for line in nl_ir_chat_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ir_sql_rows = [json.loads(line) for line in ir_sql_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    error_repair_rows = [json.loads(line) for line in error_repair_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    assert len(nl_ir_rows) == manifest["case_count"]
    assert len(nl_ir_instruction_rows) == manifest["case_count"]
    assert len(nl_ir_chat_rows) == manifest["case_count"]
    assert len(ir_sql_rows) == manifest["case_count"]
    assert nl_ir_rows[0]["task"] == "nl_to_ir"
    assert nl_ir_rows[0]["target_ir"]["ir_version"] == "1.0"
    assert "aggregation_mode" in nl_ir_rows[0]["target_ir"]
    assert "knowledge_context" in nl_ir_rows[0]
    assert "default_entity_table" in nl_ir_rows[0]["knowledge_context"]
    assert nl_ir_instruction_rows[0]["task"] == "nl_to_ir_instruction"
    assert "question" in nl_ir_instruction_rows[0]["input"]
    assert "knowledge_context" in nl_ir_instruction_rows[0]["input"]
    assert nl_ir_instruction_rows[0]["output"].startswith("{")
    assert nl_ir_chat_rows[0]["task"] == "nl_to_ir_chat"
    assert nl_ir_chat_rows[0]["messages"][0]["role"] == "system"
    assert nl_ir_chat_rows[0]["messages"][1]["role"] == "user"
    assert nl_ir_chat_rows[0]["messages"][2]["role"] == "assistant"
    assert "knowledge_context" in nl_ir_chat_rows[0]
    assert ir_sql_rows[0]["task"] == "ir_to_sql"
    assert "knowledge_context" in ir_sql_rows[0]
    assert ir_sql_rows[0]["target_sql_draft"]["approval_required"] is True
    assert isinstance(ir_sql_rows[0]["target_sql"], list)
    assert error_repair_rows
    assert error_repair_rows[0]["task"] == "error_to_repair"
    assert "knowledge_context" in error_repair_rows[0]
    assert error_repair_rows[0]["initial_sql_draft"]["approval_required"] is True
    assert "initial_compiler_contracts" in error_repair_rows[0]
    assert "target_repaired_compiler_contracts" in error_repair_rows[0]
    assert "repair_categories" in error_repair_rows[0]
    assert "runtime_binding_repair_attempted" in error_repair_rows[0]
    assert "operator_chain_repair_attempted" in error_repair_rows[0]
    assert isinstance(error_repair_rows[0]["initial_compiler_contracts"]["dependency_signatures"], list)
    assert isinstance(error_repair_rows[0]["initial_compiler_contracts"]["source_step_graph_signatures"], list)
    assert isinstance(error_repair_rows[0]["initial_compiler_contracts"]["plan_segment_signatures"], list)
    assert isinstance(error_repair_rows[0]["target_repaired_compiler_contracts"]["step_graph_signatures"], list)
    assert isinstance(error_repair_rows[0]["target_repaired_compiler_contracts"]["source_step_graph_signatures"], list)
    assert isinstance(error_repair_rows[0]["target_repaired_compiler_contracts"]["plan_segment_signatures"], list)
    assert isinstance(error_repair_rows[0]["repair_categories"], list)
    assert error_repair_rows[0]["repair_attempts"]
    assert "repair_succeeded" in error_repair_rows[0]
    assert "knowledge_boundary_summary" in manifest
    assert manifest["knowledge_boundary_summary"]["default_entity_table_case_count"] == manifest["case_count"]


def test_training_export_build_target_ir_uses_semantic_time_rules(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    exporter = TrainingDatasetExporter(
        base_semantic_config={
            "metrics": [
                {
                    "name": "营收",
                    "expression": "SUM(amount)",
                    "source_table": "sales_orders",
                }
            ],
            "dimensions": [],
            "time_rules": [{"phrase": "财务月", "mode": "recent_days", "value": 30}],
            "sensitive_fields": [],
            "drilldown_rules": [],
            "role_policies": [],
            "default_entity_table": "sales_orders",
        }
    )
    captured: list[tuple[str, object]] = []

    def fake_parse_time_range(question, *, time_rules=None):  # type: ignore[no-untyped-def]
        captured.append((str(question), time_rules))
        return {"start": "2026-02-01", "end": "2026-03-01"}

    monkeypatch.setattr(training_export_module, "parse_time_range", fake_parse_time_range)

    item = {
        "id": "case-time-rule",
        "question": "财务月门店营收怎么样",
        "expected": {
            "intent_type": "overview",
            "metrics": ["营收"],
            "dimensions": [],
        },
    }

    semantic = exporter._case_semantic_config(item)
    request = exporter._build_target_ir(item, training_export_module.SemanticConfig.model_validate(semantic))

    assert request.time_range == {"start": "2026-02-01", "end": "2026-03-01"}
    assert captured
    assert captured[0][0] == "财务月门店营收怎么样"
    assert len(captured[0][1]) == 1
    assert captured[0][1][0].phrase == "财务月"
    assert captured[0][1][0].mode == "recent_days"
    assert captured[0][1][0].value == 30
