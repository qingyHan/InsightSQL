from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.models.db import QuerySessionFeedbackModel, QuerySessionModel

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "modeling" / "exports" / "runtime_feedback" / "runtime_feedback.jsonl"
LEGACY_RESULT_QUALITY_WARNING_LABELS = {
    "洞察 fallback": RESULT_QUALITY_WARNING_LABELS["insight_fallback_used"],
}


def _normalize_result_quality_warning_labels(value: object) -> object:
    if isinstance(value, str):
        return LEGACY_RESULT_QUALITY_WARNING_LABELS.get(value, value)
    if isinstance(value, list):
        return [_normalize_result_quality_warning_labels(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _normalize_result_quality_warning_labels(item)
            for key, item in value.items()
        }
    return value


class RuntimeFeedbackExporter:
    def export(
        self, *, db: Session, output_path: Path, limit: int | None = None
    ) -> dict[str, object]:
        query = (
            db.query(QuerySessionFeedbackModel, QuerySessionModel)
            .join(QuerySessionModel, QuerySessionModel.id == QuerySessionFeedbackModel.session_id)
            .order_by(QuerySessionFeedbackModel.created_at.desc())
        )
        if limit is not None:
            query = query.limit(limit)
        rows = query.all()

        tenant_ids: set[str] = set()
        for feedback, session in rows:
            if feedback.tenant_id != session.tenant_id:
                raise ValueError(
                    "runtime feedback tenant mismatch: "
                    f"feedback={feedback.id}, session={session.id}"
                )
            tenant_ids.add(session.tenant_id)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as handle:
            for feedback, session in rows:
                payload = {
                    "feedback_id": feedback.id,
                    "session_id": session.id,
                    "tenant_id": session.tenant_id,
                    "raw_question": session.raw_question,
                    "status": session.status,
                    "approval_status": session.approval_status,
                    "datasource_id": session.datasource_id,
                    "actor_user_id": feedback.actor_user_id,
                    "actor_role": feedback.actor_role,
                    "feedback_type": feedback.feedback_type,
                    "helpful": feedback.helpful,
                    "rating": feedback.rating,
                    "comment": feedback.comment,
                    "tags": feedback.tags_json or [],
                    "ui_context": feedback.ui_context_json or {},
                    "trace": feedback.trace_json or {},
                    "structured_request": session.structured_request_json or {},
                    "query_plan": session.query_plan_json or {},
                    "created_at": feedback.created_at.isoformat() if feedback.created_at else None,
                }
                payload = _normalize_result_quality_warning_labels(payload)
                handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

        manifest = {
            "output_path": str(output_path),
            "record_count": len(rows),
            "tenant_count": len(tenant_ids),
            "has_comments": sum(1 for feedback, _ in rows if feedback.comment),
            "helpful_count": sum(1 for feedback, _ in rows if feedback.helpful),
            "unhelpful_count": sum(1 for feedback, _ in rows if not feedback.helpful),
        }
        manifest_path = output_path.with_name(f"{output_path.stem}_manifest.json")
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export runtime query feedback for later fine-tuning analysis."
    )
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    db = SessionLocal()
    try:
        payload = RuntimeFeedbackExporter().export(
            db=db, output_path=Path(args.output), limit=args.limit
        )
    finally:
        db.close()
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
