# ruff: noqa: E402,I001

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import mkdtemp
from types import SimpleNamespace

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

runtime_dir = BACKEND_ROOT / ".runtime"
runtime_dir.mkdir(parents=True, exist_ok=True)
os.environ.setdefault(
    "INSIGHTSQL_SYSTEM_DATABASE_URL",
    f"sqlite:///{(runtime_dir / 'local-probe-system.db').as_posix()}",
)
os.environ.setdefault("INSIGHTSQL_APP_ENV", "test")

from app.core.config import (  # noqa: E402
    get_settings,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.core.request_context import (  # noqa: E402
    RequestContext,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.models.enums import (  # noqa: E402
    UserRole,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.models.semantic_schemas import (  # noqa: E402
    SemanticConfig,
)
from app.domain.result.chart_service import (  # noqa: E402
    ChartService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.domain.result.result_service import (  # noqa: E402
    ResultService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.application.insight.service import (  # noqa: E402
    InsightService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)
from app.application.execution.service import (  # noqa: E402
    ExecutionService,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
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
    DEFAULT_SEMANTIC_CONFIG,
    seed_evaluation_demo,
)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Probe the full local LLM query chain end-to-end.")
    parser.add_argument(
        "--backend",
        choices=["local", "local_api", "local_hybrid_api"],
        default="local_api",
        help="Temporarily override backend mode for this probe.",
    )
    parser.add_argument(
        "--question",
        default="上个月各门店营收和毛利对比如何？",
        help="Natural-language question to send through the full local chain.",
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
    execution = ExecutionService()
    result_service = ResultService()
    chart_service = ChartService()
    insight_service = InsightService()
    actor = RequestContext(user_id="local-probe", user_role=UserRole.ANALYST)

    temp_dir = Path(mkdtemp(prefix="insightsql-local-probe-"))
    try:
        db_path = seed_evaluation_demo(temp_dir / "probe-demo.sqlite")
        datasource = SimpleNamespace(
            name="local-probe-demo",
            db_type="sqlite",
            database_name=str(db_path),
            options_json={},
            encrypted_password=None,
            host=None,
            port=None,
            username=None,
        )
        snapshot = execution.external_db.inspect_schema(datasource)
        request, summary, clarification_questions, llm_trace = await understanding.analyze(
            args.question,
            semantic,
            snapshot,
        )
        if clarification_questions:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "stage": "clarification_required",
                        "summary": summary,
                        "structured_request": request.model_dump(mode="json"),
                        "clarification_questions": [
                            item.model_dump(mode="json") for item in clarification_questions
                        ],
                        "llm_trace": llm_trace,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            raise SystemExit(2)

        grounded_context = planning.ground_schema(
            args.question,
            request,
            snapshot,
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
        execution_result = execution.execute(datasource, semantic, sql_draft)
        enriched_result = result_service.enrich(
            execution_result, query_plan, request, semantic, actor
        )
        chart_specs = chart_service.build(enriched_result, request, semantic=semantic)
        insight_report, insight_trace = await insight_service.build(enriched_result, request)

        payload = {
            "ok": True,
            "effective_backend_mode": settings.normalized_llm_backend(),
            "question": args.question,
            "summary": summary,
            "structured_request": request.model_dump(mode="json"),
            "llm_trace": llm_trace,
            "grounded_context": grounded_context,
            "query_plan": query_plan.model_dump(mode="json"),
            "sql_draft": sql_draft.model_dump(mode="json"),
            "execution_result": enriched_result.model_dump(mode="json"),
            "chart_specs": [chart.model_dump(mode="json") for chart in chart_specs],
            "insight_report": insight_report.model_dump(mode="json"),
            "insight_trace": insight_trace,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
