from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.database import (  # noqa: E402
    Base,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
    engine,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.core.system_schema import (  # noqa: E402
    ensure_system_schema_integrity,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)


def main() -> None:
    Base.metadata.create_all(bind=engine)
    result = ensure_system_schema_integrity(db_engine=engine, force_create=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
