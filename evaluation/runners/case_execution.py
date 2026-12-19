from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EvaluationCaseExecution:
    session: dict[str, Any]
    initial_status: str


class EvaluationCaseExecutor:
    """Drive the query-session API interaction for one evaluation case."""

    def execute(
        self,
        client: Any,
        *,
        datasource_id: str,
        question: str,
        clarification_answers: dict[str, Any],
        execute: bool,
    ) -> EvaluationCaseExecution:
        session_response = client.post(
            "/api/query-sessions",
            json={
                "datasource_id": datasource_id,
                "question": question,
            },
        )
        session_response.raise_for_status()
        session_payload = session_response.json()
        session: dict[str, Any] = session_payload if isinstance(session_payload, dict) else {}
        initial_status = session["status"]

        if session["status"] == "clarify_pending" and clarification_answers:
            clarify_response = client.post(
                f"/api/query-sessions/{session['id']}/clarification-responses",
                json={"answers": clarification_answers},
            )
            clarify_response.raise_for_status()
            clarify_payload = clarify_response.json()
            session = clarify_payload if isinstance(clarify_payload, dict) else {}

        if execute and session["status"] == "approval_pending":
            approve_response = client.post(
                f"/api/query-sessions/{session['id']}/approval-decisions",
                json={"approved": True},
            )
            if approve_response.is_success:
                approve_response.raise_for_status()
                approve_payload = approve_response.json()
                session = approve_payload if isinstance(approve_payload, dict) else {}
            else:
                approval_payload = approve_response.json()
                session["_approval_error"] = {
                    "status_code": approve_response.status_code,
                    "message": (
                        approval_payload.get("message", "")
                        if isinstance(approval_payload, dict)
                        else str(approval_payload)
                    ),
                    "error": (
                        approval_payload.get("error", "")
                        if isinstance(approval_payload, dict)
                        else ""
                    ),
                }

        return EvaluationCaseExecution(session=session, initial_status=initial_status)
