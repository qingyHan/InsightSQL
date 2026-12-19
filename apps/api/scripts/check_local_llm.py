from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import (  # noqa: E402
    get_settings,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.infrastructure.llm.local import (  # noqa: E402
    LocalLLMService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check local OpenAI-compatible LLM service status."
    )
    parser.add_argument(
        "--backend",
        choices=[
            "heuristic",
            "local",
            "api",
            "local_api",
            "local_hybrid_api",
            "hybrid",
            "openai",
            "deepseek",
            "compatible_api",
        ],
        default=None,
        help="Temporarily override INSIGHTSQL_LLM_BACKEND for this check.",
    )
    args = parser.parse_args()

    settings = get_settings()
    if args.backend:
        settings.llm_backend = args.backend

    service = LocalLLMService()
    status = service.get_status()
    payload = status.model_dump(mode="json")
    payload["effective_backend_mode"] = settings.normalized_llm_backend()
    if settings.normalized_llm_backend() not in {"local", "local_api"}:
        payload["backend_warning"] = "当前后端模式不是 local/local_api，主链不会优先走本地模型。"
    if status.suggested_model and not status.selected_model_available:
        payload["config_hint"] = {
            "env_key": "INSIGHTSQL_LOCAL_LLM_MODEL",
            "suggested_value": status.suggested_model,
        }
    if status.detected_api_style == "lmstudio_rest_provider":
        payload["compatibility_hint"] = (
            "LM Studio 当前暴露的是 REST provider protocol；请切换到 OpenAI-compatible 端点。"
        )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if not status.reachable:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
