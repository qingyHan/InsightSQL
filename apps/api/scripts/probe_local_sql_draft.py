# ruff: noqa: E402,I001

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
from app.models.semantic_schemas import (  # noqa: E402
    SemanticConfig,
)
from app.infrastructure.llm.local import (  # noqa: E402
    LocalLLMService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.application.planning.service import (  # noqa: E402
    PlanningService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.application.sql.generator_service import (  # noqa: E402
    SQLGeneratorService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.application.understanding.service import (  # noqa: E402
    UnderstandingService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from evaluation.datasets.demo_environment import (  # noqa: E402 - script bootstrap requires sys.path injection before project imports
    DEFAULT_SCHEMA_SNAPSHOT,
    DEFAULT_SEMANTIC_CONFIG,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Probe local LLM understanding and SQL draft generation."
    )
    parser.add_argument(
        "--backend",
        choices=["local", "local_api", "local_hybrid_api"],
        default="local_api",
        help="Temporarily override backend mode for this probe.",
    )
    parser.add_argument(
        "--question",
        default="上个月各门店营收和毛利对比如何？",
        help="Natural-language question to send through understanding/planning/sql draft stages.",
    )
    args = parser.parse_args()

    settings = get_settings()
    settings.llm_backend = args.backend

    status = LocalLLMService().get_status()
    if not status.reachable:
        print(
            json.dumps(
                {
                    "ok": False,
                    "stage": "local_llm_status",
                    "message": status.message,
                    "base_url": status.base_url,
                    "configured_model": status.configured_model,
                    "effective_backend_mode": settings.normalized_llm_backend(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        raise SystemExit(1)

    semantic = SemanticConfig.model_validate(DEFAULT_SEMANTIC_CONFIG)
    understanding = UnderstandingService()
    planning = PlanningService()
    sql_generator = SQLGeneratorService()

    request, summary, clarification_questions, trace = understanding.analyze(
        args.question,
        semantic,
        DEFAULT_SCHEMA_SNAPSHOT,
    )
    grounded_context = planning.ground_schema(
        args.question,
        request,
        DEFAULT_SCHEMA_SNAPSHOT,
        semantic,
    )
    query_plan = planning.build_query_plan(
        args.question,
        request,
        grounded_context,
        semantic,
    )
    sql_draft = sql_generator.generate(
        request,
        query_plan,
        grounded_context,
        semantic,
        row_limit=200,
    )

    payload = {
        "ok": True,
        "effective_backend_mode": settings.normalized_llm_backend(),
        "question": args.question,
        "summary": summary,
        "structured_request": request.model_dump(mode="json"),
        "clarification_questions": [
            item.model_dump(mode="json") for item in clarification_questions
        ],
        "llm_trace": trace,
        "grounded_context": grounded_context,
        "query_plan": query_plan.model_dump(mode="json"),
        "sql_draft": sql_draft.model_dump(mode="json"),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
