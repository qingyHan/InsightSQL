from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.application.query_service_registry import (  # noqa: E402
    query_service_registry,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.core.database import (  # noqa: E402
    SessionLocal,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.core.request_context import (  # noqa: E402
    RequestContext,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.models.enums import (  # noqa: E402
    UserRole,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Reconcile historical async query failures with stale session states."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist reconciliation changes. Default is dry-run only.",
    )
    parser.add_argument(
        "--session-id",
        action="append",
        dest="session_ids",
        default=[],
        help="Only reconcile the specified session id. Can be repeated.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    service = query_service_registry.query_runtime_recovery_service
    actor = RequestContext(
        user_id="system-reconcile",
        user_role=UserRole.ADMIN,
        auth_mode="system_script",
        tenant_id="default",
    )
    with SessionLocal() as db:
        payload = service.reconcile_async_failure_state_drift(
            db,
            actor=actor,
            session_ids=args.session_ids,
            dry_run=not args.apply,
        )
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
