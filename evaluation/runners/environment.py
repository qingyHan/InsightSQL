from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from evaluation.datasets.demo_environment import seed_evaluation_demo
from evaluation.runners.semantic_config import (
    build_semantic_synonym_map,
    load_environment_semantic_config,
    resolve_dataset_path,
)


@dataclass(frozen=True)
class PreparedEvaluationEnvironment:
    datasource: dict[str, Any]
    environment_semantic_base: dict[str, Any] | None
    semantic_synonym_map: dict[str, str]


class EvaluationEnvironmentPreparer:
    """Prepare datasource and semantic state for the default evaluation runner."""

    def __init__(self, *, runtime_dir: Path, root_dir: Path) -> None:
        self.runtime_dir = runtime_dir
        self.root_dir = root_dir

    def prepare(
        self,
        client: Any,
        *,
        mode: str,
        dataset_path: Path,
        environment: dict[str, Any] | None,
        base_semantic_config: Callable[[str], dict[str, Any]],
        upsert_semantic_config: Callable[[Any, str, dict[str, Any]], None],
    ) -> PreparedEvaluationEnvironment:
        resolved_environment = environment or {}
        datasource_config = (
            resolved_environment.get("datasource")
            if isinstance(resolved_environment.get("datasource"), dict)
            else None
        )
        if datasource_config is None:
            datasource_payload, semantic_config = self._default_datasource_payload(
                mode,
                base_semantic_config=base_semantic_config,
            )
            environment_semantic_base = None
        else:
            datasource_payload, semantic_config = self._custom_datasource_payload(
                mode,
                dataset_path=dataset_path,
                environment=resolved_environment,
                datasource_config=datasource_config,
                base_semantic_config=base_semantic_config,
            )
            environment_semantic_base = copy.deepcopy(semantic_config)

        datasource_response = client.post(
            "/api/datasources",
            json=datasource_payload,
        )
        datasource_response.raise_for_status()
        datasource_payload_response = datasource_response.json()
        datasource: dict[str, Any] = (
            datasource_payload_response if isinstance(datasource_payload_response, dict) else {}
        )
        upsert_semantic_config(client, datasource["id"], semantic_config)
        return PreparedEvaluationEnvironment(
            datasource=datasource,
            environment_semantic_base=environment_semantic_base,
            semantic_synonym_map=build_semantic_synonym_map(semantic_config),
        )

    def _default_datasource_payload(
        self,
        mode: str,
        *,
        base_semantic_config: Callable[[str], dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        datasource_suffix = uuid4().hex[:8]
        business_db_path = seed_evaluation_demo(
            self.runtime_dir / f"evaluation-demo-{mode}-{datasource_suffix}.sqlite"
        )
        datasource_payload = {
            "name": f"evaluation-demo-{mode}-{datasource_suffix}",
            "db_type": "sqlite",
            "database_name": str(business_db_path),
        }
        return datasource_payload, base_semantic_config(mode)

    def _custom_datasource_payload(
        self,
        mode: str,
        *,
        dataset_path: Path,
        environment: dict[str, Any],
        datasource_config: dict[str, Any],
        base_semantic_config: Callable[[str], dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        datasource_name = (
            str(datasource_config.get("name") or f"public-benchmark-{mode}").strip()
            or f"public-benchmark-{mode}"
        )
        datasource_suffix = uuid4().hex[:8]
        datasource_payload = {
            "name": f"{datasource_name[:111]}-{datasource_suffix}",
            "db_type": str(datasource_config.get("db_type") or "sqlite"),
            "database_name": str(
                resolve_dataset_path(
                    dataset_path,
                    datasource_config.get("database_name"),
                    root_dir=self.root_dir,
                )
            ),
        }
        if datasource_config.get("host"):
            datasource_payload["host"] = datasource_config["host"]
        if datasource_config.get("port") is not None:
            datasource_payload["port"] = datasource_config["port"]
        if datasource_config.get("username"):
            datasource_payload["username"] = datasource_config["username"]
        if isinstance(datasource_config.get("options"), dict):
            datasource_payload["options"] = datasource_config["options"]

        semantic_config = load_environment_semantic_config(
            dataset_path,
            environment,
            mode=mode,
            default_config=base_semantic_config(mode),
            root_dir=self.root_dir,
        )
        return datasource_payload, semantic_config
