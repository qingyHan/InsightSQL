"""Demo enterprise eval runner 测试。

覆盖 prepare_environment 基类签名一致性和 enterprise semantic config 注入。"""

from __future__ import annotations

from pathlib import Path

from evaluation.runners.run_demo_enterprise_eval import DemoEnterpriseEvaluationRunner

from app.main import app
from tests.utils.client import TestClient


def test_demo_enterprise_runner_accepts_base_prepare_environment_signature() -> None:
    runner = DemoEnterpriseEvaluationRunner()
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "demo_enterprise_suite.json"

    with TestClient(app) as client:
        datasource = runner._prepare_environment(
            client,
            mode="full",
            dataset_path=dataset_path,
            environment=None,
        )

    assert datasource["id"]


def test_demo_enterprise_runner_keeps_enterprise_semantic_config_for_cases() -> None:
    runner = DemoEnterpriseEvaluationRunner()
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "demo_enterprise_suite.json"

    with TestClient(app) as client:
        runner._prepare_environment(
            client,
            mode="full",
            dataset_path=dataset_path,
            environment=None,
        )

    case_config = runner._case_semantic_config({}, mode="full")

    assert "退款金额" in [metric["name"] for metric in case_config["metrics"]]
    assert "会员等级" in [dimension["name"] for dimension in case_config["dimensions"]]
