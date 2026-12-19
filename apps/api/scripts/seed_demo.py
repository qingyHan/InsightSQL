# Internal-only helper for automated tests.
from pathlib import Path

from tests.utils.demo_db import seed_sqlite_demo


def main() -> None:
    target = Path(__file__).resolve().parents[2] / ".test-fixtures" / "retail_demo.sqlite"
    path = seed_sqlite_demo(target)
    print(f"Seeded internal sqlite fixture at: {path}")


if __name__ == "__main__":
    main()
