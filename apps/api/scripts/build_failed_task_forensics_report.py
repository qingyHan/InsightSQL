# ruff: noqa: E402,I001

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.database import (  # noqa: E402
    SessionLocal,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.core.project_paths import (  # noqa: E402
    resolve_project_root,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.application.tasks.background_task_forensics_service import (  # noqa: E402
    background_task_forensics_service,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from evaluation.reporting.report_metadata import (  # noqa: E402
    stamp_report_metadata,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)

ROOT = resolve_project_root(
    Path(__file__).resolve(), required_markers=("modeling", "configs", "doc")
)
OUTPUT_PATH = ROOT / "modeling" / "reports" / "task-failure-forensics-latest.json"


def main() -> None:
    with SessionLocal() as db:
        payload = background_task_forensics_service.build_failed_query_execution_forensics(
            db, tenant_id="default"
        )
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    stamp_report_metadata(OUTPUT_PATH, report_kind="task_failure_forensics_report")
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
