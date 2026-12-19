from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.application.query.session_repair_attempts import (  # noqa: E402
    SessionRepairAttemptService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.core.config import (  # noqa: E402
    get_settings,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.core.database import (  # noqa: E402
    SessionLocal,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill historical repair_attempts_json into session_repair_attempts."
    )
    parser.add_argument("--tenant-id", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    service = SessionRepairAttemptService(settings)
    with SessionLocal() as db:
        payload = service.backfill_attempts(
            db,
            tenant_id=args.tenant_id or settings.default_tenant_id,
            limit=args.limit,
            commit=not args.dry_run,
        )
        if args.dry_run:
            db.rollback()
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
