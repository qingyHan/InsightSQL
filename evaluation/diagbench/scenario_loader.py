"""DiagBench 场景加载器：读取场景契约并隔离注入参数与标准答案。

评测协议要求：被测系统只允许接收 public 视图（问题 + 分析窗口 + 难度），
injection 与 ground_truth 只进入评分器，不进入任何被测系统的上下文。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCENARIO_MANIFEST = (
    _ROOT / "datasets" / "demo_enterprise" / "manifests" / "diagbench_scenarios.json"
)


@dataclass(frozen=True)
class ScenarioPublicView:
    """被测系统可见的场景输入。"""

    scenario_id: str
    difficulty: str
    question: str
    analysis_start: str
    analysis_end: str


@dataclass(frozen=True)
class ScenarioGroundTruth:
    """仅评分器可见的标准答案。"""

    scenario_id: str
    root_cause_id: str
    statement: str
    expected_terms: tuple[str, ...]
    expected_direction: str
    key_evidence: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class DiagBenchScenario:
    """一个完整场景：公开视图 + 保密标准答案。"""

    public: ScenarioPublicView
    ground_truth: ScenarioGroundTruth


def load_scenarios(manifest_path: Path | None = None) -> list[DiagBenchScenario]:
    path = manifest_path or DEFAULT_SCENARIO_MANIFEST
    payload = json.loads(path.read_text(encoding="utf-8"))
    scenarios: list[DiagBenchScenario] = []
    for item in payload.get("scenarios", []):
        scenario_id = str(item["scenario_id"])
        window = item.get("analysis_window", {})
        ground_truth = item.get("ground_truth", {})
        scenarios.append(
            DiagBenchScenario(
                public=ScenarioPublicView(
                    scenario_id=scenario_id,
                    difficulty=str(item.get("difficulty", "unknown")),
                    question=str(item["question"]),
                    analysis_start=str(window["start"]),
                    analysis_end=str(window["end"]),
                ),
                ground_truth=ScenarioGroundTruth(
                    scenario_id=scenario_id,
                    root_cause_id=str(ground_truth.get("root_cause_id", "")),
                    statement=str(ground_truth.get("statement", "")),
                    expected_terms=tuple(
                        str(term) for term in ground_truth.get("expected_terms", [])
                    ),
                    expected_direction=str(ground_truth.get("expected_direction", "")),
                    key_evidence=tuple(
                        dict(entry) for entry in ground_truth.get("key_evidence", [])
                    ),
                ),
            )
        )
    return scenarios
