from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, cast


def semantic_config_for_mode(base_config: dict[str, Any], mode: str) -> dict[str, Any]:
    config: dict[str, Any] = copy.deepcopy(base_config)
    if mode != "semantic_minimal":
        return config

    config["business_terms"] = []
    config["time_rules"] = []
    config["drilldown_rules"] = []
    config["default_entity_table"] = None
    for metric in config.get("metrics", []):
        metric["synonyms"] = []
        metric["display_name"] = None
    for dimension in config.get("dimensions", []):
        dimension["synonyms"] = []
        dimension["display_name"] = None
        dimension["drilldown_to"] = []
    return config


def apply_case_semantic_overrides(
    base_config: dict[str, Any],
    item: dict[str, Any],
) -> dict[str, Any]:
    config: dict[str, Any] = copy.deepcopy(base_config)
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

    for field in ("default_entity_table",):
        if field in semantic_overrides:
            config[field] = semantic_overrides[field]
    return config


def load_environment_semantic_config(
    dataset_path: Path,
    environment: dict[str, Any],
    *,
    mode: str,
    default_config: dict[str, Any],
    root_dir: Path,
) -> dict[str, Any]:
    semantic_config = environment.get("semantic_config")
    if isinstance(semantic_config, dict):
        return semantic_config
    semantic_config_path = environment.get("semantic_config_path")
    if semantic_config_path:
        resolved_path = resolve_dataset_path(dataset_path, semantic_config_path, root_dir=root_dir)
        payload = json.loads(resolved_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("语义层配置文件必须是 JSON 对象")
        return payload
    return semantic_config_for_mode(default_config, mode)


def resolve_dataset_path(dataset_path: Path, raw_path: Any, *, root_dir: Path) -> Path:
    candidate = Path(str(raw_path))
    if candidate.is_absolute():
        return candidate
    dataset_relative = (dataset_path.parent / candidate).resolve()
    if dataset_relative.exists():
        return dataset_relative
    return cast(Path, (root_dir / candidate).resolve())


def build_semantic_synonym_map(
    semantic_config: dict[str, Any],
    *,
    enterprise_config_path: Path | None = None,
) -> dict[str, str]:
    synonym_map: dict[str, str] = {}
    for item_list_key in ("metrics", "dimensions"):
        for item in semantic_config.get(item_list_key, []):
            canonical = item.get("name", "")
            if not canonical:
                continue
            synonym_map[canonical] = canonical
            for syn in item.get("synonyms", []):
                if syn and syn not in synonym_map:
                    synonym_map[syn] = canonical

    for business_term in semantic_config.get("business_terms", []):
        term = business_term.get("term", "")
        target = business_term.get("target_name", "")
        if term and target and term not in synonym_map:
            synonym_map[term] = target

    _merge_enterprise_reference_synonyms(
        synonym_map,
        enterprise_config_path=enterprise_config_path or _default_enterprise_config_path(),
    )
    return synonym_map


def _default_enterprise_config_path() -> Path:
    return (
        Path(__file__).resolve().parents[2]
        / "configs"
        / "semantic"
        / "demo-enterprise-analytics.json"
    )


def _merge_enterprise_reference_synonyms(
    synonym_map: dict[str, str],
    *,
    enterprise_config_path: Path,
) -> None:
    if not enterprise_config_path.exists():
        return
    try:
        enterprise_config = json.loads(enterprise_config_path.read_text(encoding="utf-8"))
        for item_list_key in ("metrics", "dimensions"):
            for item in enterprise_config.get(item_list_key, []):
                enterprise_canonical = item.get("name", "")
                if not enterprise_canonical or enterprise_canonical in synonym_map:
                    continue
                for synonym in item.get("synonyms", []):
                    if synonym in synonym_map:
                        synonym_map[enterprise_canonical] = synonym_map[synonym]
                        break
    except Exception:
        return
