"""IR schema 工具测试。

覆盖 schema 导出以及 base/instruction/chat/session 数据集校验契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.datasets import validate_ir_datasets
from evaluation.datasets.export_ir_schema import export_ir_schema
from evaluation.datasets.validate_ir_datasets import IRDatasetValidator


def test_export_ir_schema_writes_contract(tmp_path: Path) -> None:
    output = tmp_path / "structured_query_request.ir-v1.schema.json"
    payload = export_ir_schema(output)
    schema = json.loads(output.read_text(encoding="utf-8"))
    assert payload["ir_version"] == "1.0"
    assert schema["title"] == "StructuredQueryRequest"
    assert "metrics" in schema["properties"]
    assert "clarified_slots" in schema["properties"]
    assert "metric_filters" in schema["properties"]
    assert "result_limit" in schema["properties"]
    assert "partition_dimensions" in schema["properties"]
    assert "ranking_order" in schema["properties"]
    assert "ranking_window_function" in schema["properties"]


def test_validate_ir_datasets_supports_base_instruction_chat_and_session(tmp_path: Path) -> None:
    base_path = tmp_path / "nl_ir.jsonl"
    instruction_path = tmp_path / "nl_ir_instruction.jsonl"
    chat_path = tmp_path / "nl_ir_chat.jsonl"
    session_path = tmp_path / "session_nl_ir.jsonl"

    payload = {
        "ir_version": "1.0",
        "intent_type": "comparison",
        "source_question": "上个月各门店营收如何",
        "business_object": "sales_orders",
        "metrics": ["营收"],
        "dimensions": ["门店"],
        "filters": [],
        "aggregation_mode": "comparison",
        "evidence_expectation": "standard",
        "clarified_slots": [],
        "assumptions": [],
        "confidence": 0.9,
    }
    base_path.write_text(json.dumps({"id": "case-1", "target_ir": payload}, ensure_ascii=False) + "\n", encoding="utf-8")
    instruction_path.write_text(
        json.dumps({"id": "case-2", "output": json.dumps(payload, ensure_ascii=False)}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    chat_path.write_text(
        json.dumps(
            {"id": "case-3", "messages": [{"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)}]},
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    session_path.write_text(
        json.dumps({"id": "case-4", "structured_request": payload}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    report = IRDatasetValidator().validate([base_path, instruction_path, chat_path, session_path])
    assert report["summary"]["valid_count"] == 4
    assert report["summary"]["invalid_count"] == 0


def test_validate_ir_datasets_defaults_use_current_combined_and_session_exports(
    tmp_path: Path,
) -> None:
    root = tmp_path / "InsightSQL"

    assert validate_ir_datasets.default_dataset_paths(root) == [
        root / "modeling" / "exports" / "combined" / "nl_ir.jsonl",
        root / "modeling" / "exports" / "combined" / "nl_ir_instruction.jsonl",
        root / "modeling" / "exports" / "combined" / "nl_ir_chat.jsonl",
        root / "modeling" / "exports" / "sessions" / "session_nl_ir.jsonl",
    ]
