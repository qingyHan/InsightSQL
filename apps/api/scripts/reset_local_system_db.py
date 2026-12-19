from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.database import (  # noqa: E402 - script bootstrap requires sys.path injection before project imports
    Base,
    engine,
)


def main() -> None:
    db_url = str(engine.url)
    if not db_url.startswith("sqlite:///"):
        raise SystemExit(f"当前 system db 不是 sqlite，本脚本拒绝执行：{db_url}")

    db_path = Path(db_url.replace("sqlite:///", "", 1))
    if db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    print(f"已重建本地系统库：{db_path}")


if __name__ == "__main__":
    main()
