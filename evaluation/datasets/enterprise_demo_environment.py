from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import uuid4

CURRENT_FILE = Path(__file__).resolve()


def _detect_root_dir() -> Path:
    for candidate in (CURRENT_FILE.parent, *CURRENT_FILE.parents):
        if (candidate / "apps" / "api" / "app").exists() and (
            candidate / "evaluation"
        ).exists():
            return candidate
    for candidate in (CURRENT_FILE.parent, *CURRENT_FILE.parents):
        if (candidate / "app").exists() and (candidate / "evaluation").exists():
            return candidate
    return CURRENT_FILE.parents[2]


ROOT_DIR = _detect_root_dir()
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

API_DIR = ROOT_DIR / "apps" / "api" if (ROOT_DIR / "apps" / "api" / "app").exists() else ROOT_DIR
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from tools.data.demo_enterprise.build_demo_enterprise_raw_sqlite import (  # noqa: E402
    build_raw_sqlite_database,
)
from tools.data.demo_enterprise.build_demo_enterprise_sqlite import (  # noqa: E402
    build_sqlite_database,
)
from tools.data.demo_enterprise.generate_demo_enterprise_raw_seed import (  # noqa: E402
    build_raw_seed_bundle,
)
from tools.data.demo_enterprise.generate_demo_enterprise_seed import (  # noqa: E402
    generate_seed_bundle,
)

from tests.utils.client import TestClient  # noqa: E402

DEMO_ENTERPRISE_ROOT = ROOT_DIR / "runtime" / "demo_enterprise"
DEMO_ENTERPRISE_GENERATED = DEMO_ENTERPRISE_ROOT / "generated"
DEMO_ENTERPRISE_SQLITE = DEMO_ENTERPRISE_GENERATED / "demo_enterprise_analytics.sqlite"
DEMO_ENTERPRISE_SEED_MANIFEST = DEMO_ENTERPRISE_GENERATED / "manifests" / "seed_manifest.json"
DEMO_ENTERPRISE_RAW_GENERATED = DEMO_ENTERPRISE_GENERATED / "raw"
DEMO_ENTERPRISE_RAW_SQLITE = DEMO_ENTERPRISE_GENERATED / "demo_enterprise_raw.sqlite"
DEMO_ENTERPRISE_RAW_SEED_MANIFEST = (
    DEMO_ENTERPRISE_RAW_GENERATED / "manifests" / "raw_seed_manifest.json"
)
DEMO_ENTERPRISE_SEMANTIC = ROOT_DIR / "configs" / "semantic" / "demo-enterprise-analytics.json"


def ensure_demo_enterprise_sqlite(*, force_rebuild: bool = False) -> Path:
    if force_rebuild or not DEMO_ENTERPRISE_SEED_MANIFEST.exists():
        generate_seed_bundle(output_dir=DEMO_ENTERPRISE_GENERATED)
    if force_rebuild or not DEMO_ENTERPRISE_SQLITE.exists():
        build_sqlite_database(output_db=DEMO_ENTERPRISE_SQLITE, force=True)
    return DEMO_ENTERPRISE_SQLITE


def ensure_demo_enterprise_raw_sqlite(*, force_rebuild: bool = False) -> Path:
    if force_rebuild or not DEMO_ENTERPRISE_RAW_SEED_MANIFEST.exists():
        build_raw_seed_bundle(output_dir=DEMO_ENTERPRISE_RAW_GENERATED)
    if force_rebuild or not DEMO_ENTERPRISE_RAW_SQLITE.exists():
        build_raw_sqlite_database(output_db=DEMO_ENTERPRISE_RAW_SQLITE, force=True)
    return DEMO_ENTERPRISE_RAW_SQLITE


def load_demo_enterprise_semantic_config() -> dict:
    return json.loads(DEMO_ENTERPRISE_SEMANTIC.read_text(encoding="utf-8"))


def prepare_demo_enterprise_via_api(
    client: TestClient,
    *,
    datasource_name: str | None = None,
    force_rebuild: bool = False,
) -> dict:
    sqlite_path = ensure_demo_enterprise_sqlite(force_rebuild=force_rebuild)
    datasource_response = client.post(
        "/api/datasources",
        json={
            "name": datasource_name or f"demo-enterprise-{uuid4().hex[:8]}",
            "db_type": "sqlite",
            "database_name": str(sqlite_path),
        },
    )
    datasource_response.raise_for_status()
    datasource = datasource_response.json()
    semantic_response = client.put(
        f"/api/semantic-models/{datasource['id']}",
        json={"config": load_demo_enterprise_semantic_config()},
    )
    semantic_response.raise_for_status()
    return datasource


def prepare_demo_enterprise_raw_via_api(
    client: TestClient,
    *,
    datasource_name: str | None = None,
    force_rebuild: bool = False,
) -> dict:
    sqlite_path = ensure_demo_enterprise_raw_sqlite(force_rebuild=force_rebuild)
    datasource_response = client.post(
        "/api/datasources",
        json={
            "name": datasource_name or f"demo-enterprise-raw-{uuid4().hex[:8]}",
            "db_type": "sqlite",
            "database_name": str(sqlite_path),
        },
    )
    datasource_response.raise_for_status()
    return datasource_response.json()
