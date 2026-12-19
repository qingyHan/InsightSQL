from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CURRENT_FILE = Path(__file__).resolve()


def _detect_root_dir() -> Path:
    for candidate in (CURRENT_FILE.parent, *CURRENT_FILE.parents):
        if (candidate / "apps" / "api" / "app").exists() and (
            candidate / "apps" / "api" / "scripts"
        ).exists():
            return candidate
    for candidate in (CURRENT_FILE.parent, *CURRENT_FILE.parents):
        if (candidate / "app").exists() and (candidate / "scripts").exists():
            return candidate
    return CURRENT_FILE.parents[3]


ROOT_DIR = _detect_root_dir()
API_DIR = ROOT_DIR / "apps" / "api" if (ROOT_DIR / "apps" / "api" / "app").exists() else ROOT_DIR
for candidate in (ROOT_DIR, API_DIR):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from evaluation.datasets.enterprise_demo_environment import (  # noqa: E402 - script bootstrap requires sys.path injection before project imports
    ensure_demo_enterprise_sqlite,
    load_demo_enterprise_semantic_config,
)

from app.application.audit.service import (  # noqa: E402
    AuditService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.application.datasource.service import (  # noqa: E402
    DatasourceService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.application.semantic.service import (  # noqa: E402
    SemanticService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.core.database import (  # noqa: E402 - script bootstrap requires sys.path injection before project imports
    Base,
    SessionLocal,
    engine,
)
from app.core.request_context import (  # noqa: E402
    RequestContext,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.models.datasource_schemas import (  # noqa: E402
    DatasourceCreate,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.models.db import (  # noqa: E402
    DatasourceModel,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.models.enums import (  # noqa: E402 - script bootstrap requires sys.path injection before project imports
    AuditEntityType,
    DatasourceStatus,
    DatasourceType,
    UserRole,
)
from app.models.semantic_schemas import (  # noqa: E402 - script bootstrap requires sys.path injection before project imports
    SemanticConfig,
)


def bootstrap_demo_enterprise(
    *,
    datasource_name: str = "demo-enterprise-analytics",
    force_rebuild: bool = False,
    actor_user_id: str = "bootstrap-admin",
) -> dict[str, object]:
    sqlite_path = ensure_demo_enterprise_sqlite(force_rebuild=force_rebuild)
    Base.metadata.create_all(bind=engine)

    actor = RequestContext(user_id=actor_user_id, user_role=UserRole.ADMIN)
    datasource_service = DatasourceService()
    semantic_service = SemanticService()
    audit_service = AuditService()

    with SessionLocal() as db:
        existing = db.query(DatasourceModel).filter_by(name=datasource_name).first()
        if existing is None:
            datasource = datasource_service.create(
                db,
                DatasourceCreate(
                    name=datasource_name,
                    db_type=DatasourceType.SQLITE,
                    database_name=str(sqlite_path),
                    options={"bootstrap": "demo_enterprise", "data_role": "analytics"},
                ),
                actor=actor,
            )
            snapshot = datasource_service.latest_snapshot(db, datasource.id)
        else:
            existing.db_type = DatasourceType.SQLITE.value
            existing.host = None
            existing.port = None
            existing.database_name = str(sqlite_path)
            existing.username = None
            existing.encrypted_password = None
            existing.options_json = {"bootstrap": "demo_enterprise", "data_role": "analytics"}
            existing.status = DatasourceStatus.PENDING.value
            db.flush()
            snapshot = datasource_service.sync_schema(db, existing.id, actor=actor)
            datasource = datasource_service.get(db, existing.id)
            audit_service.record(
                db,
                actor,
                "datasource.bootstrap_refreshed",
                AuditEntityType.DATASOURCE,
                datasource.id,
                datasource_id=datasource.id,
                detail={"name": datasource.name, "database_name": datasource.database_name},
            )
            db.commit()
            db.refresh(datasource)

        semantic_payload = SemanticConfig.model_validate(load_demo_enterprise_semantic_config())
        semantic_model = semantic_service.upsert_config(
            db, datasource.id, semantic_payload, actor=actor
        )

        return {
            "datasource_id": datasource.id,
            "datasource_name": datasource.name,
            "database_name": datasource.database_name,
            "db_type": datasource.db_type,
            "snapshot_version": snapshot.version,
            "table_count": len(snapshot.snapshot_json.get("tables", [])),
            "semantic_model_id": semantic_model.id,
            "metric_count": len(semantic_payload.metrics),
            "dimension_count": len(semantic_payload.dimensions),
        }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bootstrap the demo enterprise analytics datasource into InsightSQL."
    )
    parser.add_argument("--datasource-name", default="demo-enterprise-analytics")
    parser.add_argument("--force-rebuild", action="store_true")
    parser.add_argument("--actor-user-id", default="bootstrap-admin")
    args = parser.parse_args()

    payload = bootstrap_demo_enterprise(
        datasource_name=args.datasource_name,
        force_rebuild=args.force_rebuild,
        actor_user_id=args.actor_user_id,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
