"""Evaluation utilities for InsightSQL.

The evaluation package lives at the repository root while the FastAPI backend
package lives in ``apps/api``. Keep this bootstrap thin so every
``python -m evaluation.*`` entry point can import backend code without each
module duplicating path setup.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
API_DIR = ROOT_DIR / "apps" / "api"

for candidate in (ROOT_DIR, API_DIR):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))
