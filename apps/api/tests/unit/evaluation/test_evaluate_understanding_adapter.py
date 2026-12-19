"""Understanding adapter 评测测试。

覆盖 served model 覆盖、handoff dataset 默认值、artifact backend 和候选 JSON 停止条件。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.adapters.evaluate_understanding_adapter import (
    ArtifactBackedProvider,
    UnderstandingAdapterEvaluationRunner,
)

from app.infrastructure.llm.provider import LLMProviderResponse


def test_evaluate_understanding_adapter_overrides_served_model(tmp_path: Path) -> None:
    dataset_path = tmp_path / "nl_ir.jsonl"
    dataset_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "case_1",
                        "question": "最近30天各门店营收情况怎么样？",
                        "semantic_context": {
                            "metrics": [
                                {"name": "营收", "expression": "SUM(order_amount)", "source_table": "sales_orders"}
                            ],
                            "dimensions": [
                                {"name": "门店", "source_table": "sales_orders", "column": "store_name"}
                            ],
                            "business_terms": [],
                            "time_rules": [],
                            "drilldown_rules": [],
                            "default_entity_table": "sales_orders",
                        },
                        "schema_context": {
                            "dialect": "sqlite",
                            "tables": [
                                {
                                    "name": "sales_orders",
                                    "columns": [{"name": "order_amount"}, {"name": "store_name"}, {"name": "order_date"}],
                                    "foreign_keys": [],
                                }
                            ],
                        },
                        "target_ir": {
                            "ir_version": "1.0",
                            "source_question": "最近30天各门店营收情况怎么样？",
                            "intent_type": "overview",
                            "business_object": "sales_orders",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "time_range": {"start": "2026-02-14", "end": "2026-03-15"},
                            "filters": [],
                            "comparison_basis": None,
                            "drilldown_target": None,
                            "aggregation_mode": "group_by_dimension",
                            "evidence_expectation": "summary",
                            "clarified_slots": [],
                            "requires_clarification": False,
                            "assumptions": [],
                            "confidence": 0.95,
                        },
                    },
                    ensure_ascii=False,
                )
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    handoff_path = tmp_path / "adapter_handoff.json"
    handoff_path.write_text(
        json.dumps(
            {
                "served_model_id": "nl-ir-qwen-7b-lora-current",
                "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
                "variant": "chat",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    runner = UnderstandingAdapterEvaluationRunner()
    output_path = tmp_path / "report.json"
    report = runner.run(
        handoff_path=handoff_path,
        dataset_path=dataset_path,
        backend="heuristic",
        output_path=output_path,
    )

    assert report["served_model_id"] == "nl-ir-qwen-7b-lora-current"
    assert report["summary"]["intent_accuracy"] == 1.0
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()


def test_evaluate_understanding_adapter_uses_handoff_dataset_when_missing_arg(tmp_path: Path) -> None:
    dataset_path = tmp_path / "nl_ir.jsonl"
    dataset_path.write_text(
        json.dumps(
            {
                "id": "case_1",
                "question": "最近30天各门店营收情况怎么样？",
                "semantic_context": {
                    "metrics": [{"name": "营收", "expression": "SUM(order_amount)", "source_table": "sales_orders"}],
                    "dimensions": [{"name": "门店", "source_table": "sales_orders", "column": "store_name"}],
                    "business_terms": [],
                    "time_rules": [],
                    "drilldown_rules": [],
                    "default_entity_table": "sales_orders",
                },
                "schema_context": {
                    "dialect": "sqlite",
                    "tables": [{"name": "sales_orders", "columns": [{"name": "order_amount"}, {"name": "store_name"}], "foreign_keys": []}],
                },
                "target_ir": {
                    "ir_version": "1.0",
                    "source_question": "最近30天各门店营收情况怎么样？",
                    "intent_type": "overview",
                    "business_object": "sales_orders",
                    "metrics": ["营收"],
                    "dimensions": ["门店"],
                    "time_range": None,
                    "filters": [],
                    "comparison_basis": None,
                    "drilldown_target": None,
                    "aggregation_mode": "group_by_dimension",
                    "evidence_expectation": "summary",
                    "clarified_slots": [],
                    "requires_clarification": False,
                    "assumptions": [],
                    "confidence": 0.95,
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    handoff_path = tmp_path / "adapter_handoff.json"
    handoff_path.write_text(
        json.dumps(
            {
                "served_model_id": "nl-ir-qwen-7b-lora-current",
                "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
                "variant": "chat",
                "dataset_path": str(dataset_path),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    runner = UnderstandingAdapterEvaluationRunner()
    report = runner.run(
        handoff_path=handoff_path,
        dataset_path=None,
        backend="heuristic",
    )
    assert not Path(report["dataset_path"]).is_absolute()
    assert report["dataset_path"].endswith("nl_ir.jsonl")
    assert report["summary"]["intent_accuracy"] == 1.0


def test_evaluate_understanding_adapter_supports_artifact_backend(tmp_path: Path) -> None:
    dataset_path = tmp_path / "nl_ir.jsonl"
    dataset_path.write_text(
        json.dumps(
            {
                "id": "case_1",
                "question": "最近30天各门店营收情况怎么样？",
                "semantic_context": {
                    "metrics": [{"name": "营收", "expression": "SUM(order_amount)", "source_table": "sales_orders"}],
                    "dimensions": [{"name": "门店", "source_table": "sales_orders", "column": "store_name"}],
                    "business_terms": [],
                    "time_rules": [],
                    "drilldown_rules": [],
                    "default_entity_table": "sales_orders",
                },
                "schema_context": {
                    "dialect": "sqlite",
                    "tables": [{"name": "sales_orders", "columns": [{"name": "order_amount"}, {"name": "store_name"}], "foreign_keys": []}],
                },
                "target_ir": {
                    "ir_version": "1.0",
                    "source_question": "最近30天各门店营收情况怎么样？",
                    "intent_type": "overview",
                    "business_object": "sales_orders",
                    "metrics": ["营收"],
                    "dimensions": ["门店"],
                    "time_range": None,
                    "filters": [],
                    "comparison_basis": None,
                    "drilldown_target": None,
                    "aggregation_mode": "aggregate",
                    "evidence_expectation": "basic",
                    "clarified_slots": [],
                    "requires_clarification": False,
                    "assumptions": [],
                    "confidence": 0.95,
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    adapter_dir = tmp_path / "adapter"
    adapter_dir.mkdir()
    handoff_path = tmp_path / "adapter_handoff.json"
    handoff_path.write_text(
        json.dumps(
            {
                "served_model_id": "nl-ir-smoke-artifact",
                "base_model": "HuggingFaceTB/SmolLM2-135M-Instruct",
                "variant": "chat",
                "adapter_output_dir": str(adapter_dir),
                "dataset_path": str(dataset_path),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class FakeArtifactProvider:
        async def generate(self, *, system_prompt: str, user_prompt: str, model_id: str) -> LLMProviderResponse:
            return LLMProviderResponse(
                provider="local",
                model=model_id,
                content=json.dumps(
                    {
                        "intent": "overview",
                        "business_object": "sales_orders",
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "filters": [],
                        "confidence": 0.91,
                    },
                    ensure_ascii=False,
                ),
                prompt_tokens=10,
                completion_tokens=10,
                total_tokens=20,
            )

    runner = UnderstandingAdapterEvaluationRunner()
    runner._build_artifact_provider = lambda **_: FakeArtifactProvider()
    report = runner.run(
        handoff_path=handoff_path,
        dataset_path=None,
        backend="adapter_artifact",
        output_path=tmp_path / "adapter-eval.json",
    )

    assert report["backend"] == "adapter_artifact"
    assert report["summary"]["provider_distribution"]["local"] == 1
    assert report["summary"]["fallback_case_count"] == 0
    payload = json.loads((tmp_path / "adapter-eval.json").read_text(encoding="utf-8"))
    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert str(tmp_path) not in serialized_payload
    assert not Path(payload["handoff_path"]).is_absolute()
    assert not Path(payload["dataset_path"]).is_absolute()
    assert payload["dataset_path"].endswith("nl_ir.jsonl")


def test_artifact_provider_extracts_current_request_prefix() -> None:
    provider = ArtifactBackedProvider(
        base_model="HuggingFaceTB/SmolLM2-135M-Instruct",
        adapter_output_dir=Path("."),
        served_model_id="nl-ir-smoke-artifact",
    )

    prefix = provider._extract_current_request_prefix(
        "前文\n当前启发式理解草案：\n"
        '{"ir_version":"1.0","intent_type":"overview","business_object":"sales_orders"}'
        "\n\n当前候选澄清问题：\n[]"
    )

    assert prefix == '{"ir_version":"1.0","intent_type":"overview","business_object":"sales_orders"'


def test_artifact_provider_requires_non_empty_json_candidate_before_stopping() -> None:
    provider = ArtifactBackedProvider(
        base_model="HuggingFaceTB/SmolLM2-135M-Instruct",
        adapter_output_dir=Path("."),
        served_model_id="nl-ir-smoke-artifact",
    )

    assert provider._has_usable_json_candidate("{}") is False
    assert provider._has_usable_json_candidate('{"intent":"overview"}') is True
