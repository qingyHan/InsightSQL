"""pipeline_config 单元测试。

`PipelineTuningConfig` 集中管理理解 / grounding / insight / planning /
monitor / complexity 的所有阈值；本测试覆盖：
- 默认 dataclass 值（无配置文件场景）
- ``configs/pipeline_tuning.json`` 加载与未知字段过滤
- mtime 缓存命中 / 失效
- JSON 解析失败 / 非 dict / 不存在文件 fallback 到默认
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from app.core.pipeline_config import (
    ComplexityTuning,
    GroundingTuning,
    InsightTuning,
    MonitorTuning,
    PipelineTuningConfig,
    PipelineTuningProvider,
    PlanningTuning,
    UnderstandingTuning,
    _coerce_section,
    _load_from_json,
    get_pipeline_tuning,
)


def test_defaults_match_documented_values() -> None:
    """默认 dataclass 值必须保持稳定，避免主链阈值无声 drift。"""
    cfg = PipelineTuningConfig()
    assert cfg.understanding.llm_adopt_threshold == pytest.approx(0.65)
    assert cfg.understanding.llm_skip_threshold == pytest.approx(0.30)
    assert cfg.understanding.heuristic_fallback_threshold == pytest.approx(0.70)
    assert cfg.grounding.required_table_weight == 8
    assert cfg.grounding.token_budget == 8192
    assert cfg.insight.iqr_multiplier == pytest.approx(1.5)
    assert cfg.planning.suppression_threshold == pytest.approx(0.72)
    assert cfg.monitor.critical_multiplier == pytest.approx(2.5)
    assert cfg.complexity.l2_threshold == 2
    assert cfg.complexity.l3_threshold == 4


def test_coerce_section_returns_default_when_key_missing() -> None:
    cfg = _coerce_section({}, "understanding", UnderstandingTuning)
    assert isinstance(cfg, UnderstandingTuning)
    assert cfg.llm_adopt_threshold == pytest.approx(0.65)


def test_coerce_section_returns_default_when_value_not_dict() -> None:
    cfg = _coerce_section({"understanding": "not-a-dict"}, "understanding", UnderstandingTuning)
    assert cfg.llm_adopt_threshold == pytest.approx(0.65)


def test_coerce_section_filters_unknown_fields() -> None:
    payload = {"understanding": {"llm_adopt_threshold": 0.9, "unknown_field": 42}}
    cfg = _coerce_section(payload, "understanding", UnderstandingTuning)
    assert cfg.llm_adopt_threshold == pytest.approx(0.9)
    assert not hasattr(cfg, "unknown_field")


def test_load_from_json_returns_default_for_missing_file(tmp_path: Path) -> None:
    """读不到文件时回退默认配置而非抛错。"""
    cfg = _load_from_json(tmp_path / "does-not-exist.json")
    assert cfg == PipelineTuningConfig()


def test_load_from_json_returns_default_for_invalid_json(tmp_path: Path) -> None:
    bad = tmp_path / "broken.json"
    bad.write_text("{not valid json", encoding="utf-8")
    cfg = _load_from_json(bad)
    assert cfg == PipelineTuningConfig()


def test_load_from_json_returns_default_for_non_dict_top_level(tmp_path: Path) -> None:
    arr = tmp_path / "arr.json"
    arr.write_text("[1, 2, 3]", encoding="utf-8")
    cfg = _load_from_json(arr)
    assert cfg == PipelineTuningConfig()


def test_load_from_json_applies_overrides(tmp_path: Path) -> None:
    """合法 JSON 应用覆写并保留未声明字段的默认值。"""
    overrides = {
        "understanding": {"llm_adopt_threshold": 0.8},
        "complexity": {"l2_threshold": 3, "l3_threshold": 5, "length_penalty": 60},
    }
    cfg_file = tmp_path / "pipeline_tuning.json"
    cfg_file.write_text(json.dumps(overrides), encoding="utf-8")
    cfg = _load_from_json(cfg_file)
    assert cfg.understanding.llm_adopt_threshold == pytest.approx(0.8)
    # 其它分组保持默认
    assert cfg.understanding.llm_skip_threshold == pytest.approx(0.3)
    assert cfg.complexity.l2_threshold == 3
    assert cfg.complexity.l3_threshold == 5
    assert cfg.complexity.length_penalty == 60


def test_provider_caches_until_mtime_changes(tmp_path: Path) -> None:
    """mtime 不变时复用缓存，mtime 变化后重新加载。"""
    config_file = tmp_path / "configs" / "pipeline_tuning.json"
    config_file.parent.mkdir(parents=True)
    config_file.write_text(
        json.dumps({"complexity": {"l2_threshold": 7}}), encoding="utf-8"
    )

    provider = PipelineTuningProvider()
    with patch.object(PipelineTuningProvider, "_config_path", return_value=config_file):
        first = provider.get()
        assert first.complexity.l2_threshold == 7

        # 重复调用直接命中缓存（同一对象）
        second = provider.get()
        assert second is first

        # 改文件 + 改 mtime → 重新加载
        config_file.write_text(
            json.dumps({"complexity": {"l2_threshold": 10}}), encoding="utf-8"
        )
        future_ns = config_file.stat().st_mtime_ns + 10_000_000_000
        os.utime(config_file, ns=(future_ns, future_ns))
        third = provider.get()
        assert third.complexity.l2_threshold == 10
        assert third is not first


def test_provider_returns_default_when_path_absent() -> None:
    """生产部署可能无 configs/pipeline_tuning.json，应当回退默认。"""
    provider = PipelineTuningProvider()
    with patch.object(PipelineTuningProvider, "_config_path", return_value=None):
        cfg = provider.get()
        assert cfg == PipelineTuningConfig()


def test_provider_returns_default_when_stat_fails(tmp_path: Path) -> None:
    """``Path.stat()`` 抛 OSError 时（如权限错误）回退默认。"""
    bogus = tmp_path / "no-such-file.json"

    provider = PipelineTuningProvider()

    def _missing_path() -> Path:
        return bogus

    with patch.object(PipelineTuningProvider, "_config_path", side_effect=_missing_path):
        cfg = provider.get()
        assert cfg == PipelineTuningConfig()


def test_get_pipeline_tuning_singleton_returns_config() -> None:
    """模块级 singleton 总返回有效 ``PipelineTuningConfig``。"""
    cfg = get_pipeline_tuning()
    assert isinstance(cfg, PipelineTuningConfig)
    # 不强求字段值（取决于是否存在 configs/pipeline_tuning.json），仅校验结构。
    assert isinstance(cfg.understanding, UnderstandingTuning)
    assert isinstance(cfg.grounding, GroundingTuning)
    assert isinstance(cfg.insight, InsightTuning)
    assert isinstance(cfg.planning, PlanningTuning)
    assert isinstance(cfg.monitor, MonitorTuning)
    assert isinstance(cfg.complexity, ComplexityTuning)
