"""runtime feedback smoke 采集入口测试。

覆盖本地采集脚本的环境隔离、反馈样本和 refresh summary 落盘，避免治理入口退化成
只能手工运行、无法审计的脚本。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from tools.dev import run_runtime_feedback_smoke


@dataclass(frozen=True)
class FakeLocalStatus:
    configured: bool
    reachable: bool
    configured_model: str | None = None
    message: str = "fake local status"


@dataclass(frozen=True)
class FakeRemoteStatus:
    reachable: bool
    message: str


class FakeSettings:
    def __init__(self, backend: str, remote_profile: Any | None = None) -> None:
        self.backend = backend
        self.remote_profile = remote_profile

    def normalized_llm_backend(self) -> str:
        return self.backend

    def resolve_remote_api_profile(self) -> Any | None:
        return self.remote_profile


def test_configure_environment_defaults_to_isolated_sqlite_database(monkeypatch) -> None:
    for env_name in (
        "INSIGHTSQL_SYSTEM_DATABASE_URL",
        "INSIGHTSQL_APP_ENV",
        "INSIGHTSQL_LLM_BACKEND",
        "INSIGHTSQL_EVENT_BROKER_BACKEND",
        "INSIGHTSQL_SCHEDULER_ENABLED",
        "INSIGHTSQL_SCHEDULER_MODE",
        "INSIGHTSQL_RATE_LIMIT_ENABLED",
        "INSIGHTSQL_REFERENCE_DATE",
    ):
        monkeypatch.delenv(env_name, raising=False)

    effective_url = run_runtime_feedback_smoke.configure_environment(
        system_database_url=None,
        use_current_system_db=False,
    )

    assert effective_url.endswith("/runtime/runtime-feedback-smoke-system.db")
    assert effective_url.startswith("sqlite:///")
    assert run_runtime_feedback_smoke.os.environ["INSIGHTSQL_SYSTEM_DATABASE_URL"] == effective_url
    assert run_runtime_feedback_smoke.os.environ["INSIGHTSQL_LLM_BACKEND"] == "heuristic"
    assert run_runtime_feedback_smoke.os.environ["INSIGHTSQL_RATE_LIMIT_ENABLED"] == "false"


def test_main_require_model_backed_does_not_force_heuristic_backend(monkeypatch) -> None:
    calls: dict[str, Any] = {}
    for env_name in (
        "INSIGHTSQL_SYSTEM_DATABASE_URL",
        "INSIGHTSQL_LLM_BACKEND",
    ):
        monkeypatch.delenv(env_name, raising=False)
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "parse_args",
        lambda: SimpleNamespace(
            target_records=1,
            negative_records=0,
            system_database_url=None,
            use_current_system_db=False,
            require_model_backed=True,
            session_only=False,
            refresh_assets=False,
            refresh_output="unused.json",
        ),
    )

    def fake_preflight() -> dict[str, Any]:
        calls["backend_env"] = run_runtime_feedback_smoke.os.environ.get(
            "INSIGHTSQL_LLM_BACKEND"
        )
        return {"ready": True, "backend_mode": "api"}

    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "run_model_backed_runtime_preflight",
        fake_preflight,
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "load_runtime_imports",
        lambda: object(),
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "collect_runtime_feedback",
        lambda **_kwargs: {"collected": []},
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "export_feedback",
        lambda _imports: {"record_count": 0},
    )

    run_runtime_feedback_smoke.main()

    assert calls["backend_env"] is None


def test_main_require_model_backed_preflight_failure_emits_json_without_collection(
    monkeypatch,
    capsys,
) -> None:
    calls: dict[str, bool] = {}
    for env_name in (
        "INSIGHTSQL_SYSTEM_DATABASE_URL",
        "INSIGHTSQL_LLM_BACKEND",
    ):
        monkeypatch.delenv(env_name, raising=False)
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "parse_args",
        lambda: SimpleNamespace(
            target_records=3,
            negative_records=1,
            system_database_url=None,
            use_current_system_db=False,
            require_model_backed=True,
            session_only=False,
            refresh_assets=True,
            refresh_output="unused.json",
        ),
    )

    def fake_preflight() -> dict[str, Any]:
        calls["preflight"] = True
        raise RuntimeError(
            "--require-model-backed requires a configured remote API profile. "
            "Preflight status: HTTP 403, provider code=30001."
        )

    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "run_model_backed_runtime_preflight",
        fake_preflight,
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "load_runtime_imports",
        lambda: (_ for _ in ()).throw(AssertionError("must not load runtime app")),
    )

    with pytest.raises(SystemExit) as exc_info:
        run_runtime_feedback_smoke.main()

    assert exc_info.value.code == 1
    assert calls == {"preflight": True}
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["stage"] == "model_backed_runtime_preflight"
    assert payload["target_records"] == 3
    assert payload["negative_records"] == 1
    assert payload["collected_record_count"] == 0
    assert payload["collected"] == []
    assert payload["refresh"] is None
    assert payload["refresh_output"] is None
    assert "provider code=30001" in payload["error"]


def test_main_require_model_backed_preflight_failure_preserves_structured_diagnostics(
    monkeypatch,
    capsys,
) -> None:
    for env_name in (
        "INSIGHTSQL_SYSTEM_DATABASE_URL",
        "INSIGHTSQL_LLM_BACKEND",
    ):
        monkeypatch.delenv(env_name, raising=False)
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "parse_args",
        lambda: SimpleNamespace(
            target_records=2,
            negative_records=0,
            system_database_url=None,
            use_current_system_db=False,
            require_model_backed=True,
            session_only=False,
            refresh_assets=True,
            refresh_output="unused.json",
        ),
    )

    def fake_preflight() -> dict[str, Any]:
        raise run_runtime_feedback_smoke.ModelBackedRuntimePreflightError(
            (
                "--require-model-backed requires the configured remote API profile "
                "to be reachable in api mode."
            ),
            preflight={
                "ready": False,
                "backend_mode": "api",
                "remote_api_configured": True,
                "remote_api_reachable": False,
                "remote_api_http_status_code": 403,
                "remote_api_error_code": 30001,
                "message": "远程 API 对话补全预检失败：HTTP 403；远程 API 错误码 30001。",
                "remediation_hint": "远程 API 账户余额或额度不足。",
            },
        )

    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "run_model_backed_runtime_preflight",
        fake_preflight,
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "load_runtime_imports",
        lambda: (_ for _ in ()).throw(AssertionError("must not load runtime app")),
    )

    with pytest.raises(SystemExit) as exc_info:
        run_runtime_feedback_smoke.main()

    assert exc_info.value.code == 1
    payload = json.loads(capsys.readouterr().out)
    preflight = payload["model_backed_runtime_preflight"]
    assert preflight["ready"] is False
    assert preflight["backend_mode"] == "api"
    assert preflight["remote_api_configured"] is True
    assert preflight["remote_api_reachable"] is False
    assert preflight["remote_api_http_status_code"] == 403
    assert preflight["remote_api_error_code"] == 30001
    assert "HTTP 403" in preflight["message"]
    assert "余额或额度不足" in preflight["remediation_hint"]


def test_model_backed_preflight_failure_payload_redacts_non_sqlite_database_url() -> None:
    payload = run_runtime_feedback_smoke.model_backed_preflight_failure_payload(
        system_database_url=(
            "postgresql+psycopg://insightsql:raw-password@127.0.0.1:5432/insightsql"
        ),
        target_records=1,
        negative_records=1,
        error=RuntimeError("HTTP 403"),
    )

    serialized = json.dumps(payload, ensure_ascii=False)
    assert payload["system_database_url"] is None
    assert (
        payload["system_database_url_redacted"]
        == "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
    )
    assert "raw-password" not in serialized


def test_model_backed_preflight_failure_payload_redacts_preflight_error_text() -> None:
    raw_api_key = "sk-testsecret123456789"
    payload = run_runtime_feedback_smoke.model_backed_preflight_failure_payload(
        system_database_url="sqlite:///runtime/runtime-feedback-smoke-system.db",
        target_records=1,
        negative_records=0,
        error=RuntimeError(
            "remote API preflight failed with Authorization="
            f"Bearer {raw_api_key}; retry token {raw_api_key}"
        ),
    )

    serialized = json.dumps(payload, ensure_ascii=False)
    assert payload["model_backed_runtime_preflight"]["ready"] is False
    assert raw_api_key not in serialized
    assert "Bearer sk-testsecret" not in serialized
    assert "[redacted:runtime_feedback_smoke_secret]" in serialized


def test_main_success_payload_redacts_non_sqlite_database_url(
    monkeypatch,
    capsys,
) -> None:
    raw_database_url = (
        "postgresql+psycopg://insightsql:raw-password@127.0.0.1:5432/insightsql"
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "parse_args",
        lambda: SimpleNamespace(
            target_records=1,
            negative_records=0,
            system_database_url=raw_database_url,
            use_current_system_db=False,
            require_model_backed=True,
            session_only=False,
            refresh_assets=False,
            refresh_output="unused.json",
        ),
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "run_model_backed_runtime_preflight",
        lambda: {"ready": True, "backend_mode": "api"},
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "load_runtime_imports",
        lambda: object(),
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "collect_runtime_feedback",
        lambda **_kwargs: {"collected": []},
    )
    monkeypatch.setattr(
        run_runtime_feedback_smoke,
        "export_feedback",
        lambda _imports: {"record_count": 0},
    )

    run_runtime_feedback_smoke.main()

    payload = json.loads(capsys.readouterr().out)
    serialized = json.dumps(payload, ensure_ascii=False)
    assert payload["system_database_url"] is None
    assert (
        payload["system_database_url_redacted"]
        == "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
    )
    assert "raw-password" not in serialized


def test_configure_environment_can_use_current_database(monkeypatch) -> None:
    monkeypatch.setenv("INSIGHTSQL_SYSTEM_DATABASE_URL", "sqlite:///already-set.db")

    effective_url = run_runtime_feedback_smoke.configure_environment(
        system_database_url=None,
        use_current_system_db=True,
    )

    assert effective_url == "sqlite:///already-set.db"


def test_feedback_payload_marks_low_rating_revision_candidates() -> None:
    payload = run_runtime_feedback_smoke.feedback_payload(1, negative_records=3)

    assert payload["helpful"] is False
    assert payload["rating"] == 3
    assert "revision" in payload["tags"]
    assert payload["ui_context"]["collection_mode"] == "batch_smoke"


def test_feedback_payload_marks_positive_accepted_samples() -> None:
    payload = run_runtime_feedback_smoke.feedback_payload(5, negative_records=3)

    assert payload["helpful"] is True
    assert payload["rating"] in {4, 5}
    assert "accepted" in payload["tags"]
    assert payload["ui_context"]["source"] == "runtime_feedback_smoke"


def test_feedback_payload_carries_result_quality_review_action_from_session_context() -> None:
    payload = run_runtime_feedback_smoke.feedback_payload(
        0,
        negative_records=0,
        session_payload={
            "follow_up_context": {
                "result_quality": {
                    "visualization": {
                        "coverage_status": "pass",
                        "warning_codes": ["dataset_without_chart"],
                    },
                    "insight": {
                        "coverage_status": "needs_review",
                        "warning_codes": ["insight_fallback_used"],
                    },
                }
            }
        },
    )

    assert payload["feedback_type"] == "result_quality"
    assert payload["ui_context"]["result_quality_observed"] is True
    assert payload["ui_context"]["result_quality_needs_review"] is True
    assert payload["ui_context"]["result_quality_warning_codes"] == [
        "dataset_without_chart",
        "insight_fallback_used",
    ]
    assert payload["ui_context"]["result_quality_warning_labels"] == [
        "数据集未覆盖",
        "洞察回退",
    ]
    assert payload["ui_context"]["result_quality_review_action"] == {
        "key": "result_quality_review",
        "target": "runtime_feedback_smoke",
        "source": "runtime_feedback_smoke",
    }


def test_write_refresh_summary_persists_refresh_payload(tmp_path: Path) -> None:
    output_path = tmp_path / "runtime-feedback-export-refresh-latest.json"
    payload = {
        "runtime_feedback_manifest": {"record_count": 52},
        "preference_manifest": {"record_count": 52},
        "revision_manifest": {"record_count": 12},
    }

    written_path = run_runtime_feedback_smoke.write_refresh_summary(payload, output_path)

    assert written_path == str(output_path)
    assert json.loads(output_path.read_text(encoding="utf-8")) == payload


def test_runtime_feedback_question_bank_supports_unique_real_holdout_collection() -> None:
    questions = run_runtime_feedback_smoke.questions_for_collection(40)

    assert len(run_runtime_feedback_smoke.QUESTION_BANK) >= 45
    assert len(questions) == 40
    assert len(set(questions)) == 40
    assert all(question.strip() == question and question for question in questions)


def test_runtime_feedback_question_bank_rejects_duplicate_cycling() -> None:
    with pytest.raises(ValueError, match="unique questions"):
        run_runtime_feedback_smoke.questions_for_collection(
            len(run_runtime_feedback_smoke.QUESTION_BANK) + 1
        )


def test_runtime_feedback_question_batches_can_be_disjoint() -> None:
    feedback_questions = run_runtime_feedback_smoke.questions_for_collection(10)
    holdout_only_questions = run_runtime_feedback_smoke.questions_for_collection(30, offset=10)

    assert len(set(feedback_questions) & set(holdout_only_questions)) == 0
    assert len(set([*feedback_questions, *holdout_only_questions])) == 40


def test_runtime_feedback_question_batch_rejects_out_of_range_offset() -> None:
    with pytest.raises(ValueError, match="offset"):
        run_runtime_feedback_smoke.questions_for_collection(1, offset=-1)
    with pytest.raises(ValueError, match="unique questions"):
        run_runtime_feedback_smoke.questions_for_collection(40, offset=10)


def test_collect_runtime_feedback_session_only_does_not_submit_feedback() -> None:
    class FakeResponse:
        def __init__(self, payload: dict[str, Any]) -> None:
            self.payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self.payload

    class FakeClient:
        posts: list[tuple[str, dict[str, Any]]] = []

        def __init__(self, _app: object) -> None:
            self.app = _app

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def post(
            self,
            path: str,
            *,
            json: dict[str, Any],
            headers: dict[str, str],
        ) -> FakeResponse:
            self.posts.append((path, json))
            assert headers == {"x-role": "analyst"}
            if path == "/api/query-sessions":
                return FakeResponse(
                    {
                        "id": "session-1",
                        "status": "completed",
                        "understanding_trace": {"provider": "local"},
                    }
                )
            raise AssertionError(f"unexpected POST {path}")

    imports = run_runtime_feedback_smoke.RuntimeImports(
        app=object(),
        test_client=FakeClient,
        analyst_headers={"x-role": "analyst"},
        build_query_fixture=lambda _client: {"id": "datasource-1"},
        session_local=lambda: None,
        feedback_exporter=lambda: None,
        refresh_assets_from_db=lambda _db: {},
    )

    payload = run_runtime_feedback_smoke.collect_runtime_feedback(
        imports=imports,
        target_records=1,
        negative_records=0,
        require_model_backed=True,
        session_only=True,
    )

    assert [path for path, _body in FakeClient.posts] == ["/api/query-sessions"]
    assert payload["submitted_feedback_count"] == 0
    assert payload["collected"][0]["feedback_submitted"] is False
    assert payload["collected"][0]["feedback_id"] is None
    assert payload["collected"][0]["provider"] == "local"
    assert payload["question_source"] == run_runtime_feedback_smoke.QUESTION_SOURCE
    assert payload["available_question_count"] == len(run_runtime_feedback_smoke.QUESTION_BANK)
    assert payload["unique_question_count"] == 1


@pytest.mark.parametrize("provider", ["heuristic", "heuristic_fast_path", "fallback", "unknown", ""])
def test_require_model_backed_provider_rejects_non_model_backed_providers(
    provider: str,
) -> None:
    with pytest.raises(RuntimeError, match="model-backed"):
        run_runtime_feedback_smoke.require_model_backed_provider(
            provider=provider,
            session_id="s1",
        )


@pytest.mark.parametrize("provider", ["local", "api", "compatible_api"])
def test_require_model_backed_provider_accepts_model_backed_providers(provider: str) -> None:
    run_runtime_feedback_smoke.require_model_backed_provider(
        provider=provider,
        session_id="s1",
    )


def test_model_backed_runtime_preflight_rejects_heuristic_backend() -> None:
    with pytest.raises(RuntimeError, match="INSIGHTSQL_LLM_BACKEND"):
        run_runtime_feedback_smoke.ensure_model_backed_runtime_ready(
            settings=FakeSettings("heuristic"),
            local_status_provider=lambda: FakeLocalStatus(configured=False, reachable=False),
        )


def test_model_backed_runtime_preflight_rejects_api_without_remote_profile() -> None:
    with pytest.raises(RuntimeError, match="remote API"):
        run_runtime_feedback_smoke.ensure_model_backed_runtime_ready(
            settings=FakeSettings("api"),
            local_status_provider=lambda: FakeLocalStatus(configured=False, reachable=False),
        )


def test_model_backed_runtime_preflight_rejects_unreachable_remote_api() -> None:
    with pytest.raises(RuntimeError, match="remote API profile") as exc_info:
        run_runtime_feedback_smoke.ensure_model_backed_runtime_ready(
            settings=FakeSettings("api", remote_profile=object()),
            local_status_provider=lambda: FakeLocalStatus(configured=False, reachable=False),
            remote_status_provider=lambda: FakeRemoteStatus(
                reachable=False,
                message="403 Forbidden",
            ),
        )
    error_text = str(exc_info.value)
    assert "403 Forbidden" in error_text
    assert "reachable local model provider for api mode" not in error_text


def test_model_backed_runtime_preflight_preserves_remote_success_without_local_probe() -> None:
    local_probe_called = False

    def unexpected_local_probe() -> FakeLocalStatus:
        nonlocal local_probe_called
        local_probe_called = True
        raise AssertionError("api mode must not probe a local model")

    result = run_runtime_feedback_smoke.ensure_model_backed_runtime_ready(
        settings=FakeSettings("api", remote_profile=object()),
        local_status_provider=unexpected_local_probe,
        remote_status_provider=lambda: {
            "reachable": True,
            "http_status_code": 200,
            "message": "远程 API 对话补全预检通过。",
        },
    )

    assert local_probe_called is False
    assert result["ready"] is True
    assert result["backend_mode"] == "api"
    assert result["remote_api_configured"] is True
    assert result["remote_api_reachable"] is True
    assert result["remote_api_http_status_code"] == 200


def test_model_backed_runtime_preflight_rejects_local_api_without_available_provider() -> None:
    with pytest.raises(RuntimeError, match="model-backed"):
        run_runtime_feedback_smoke.ensure_model_backed_runtime_ready(
            settings=FakeSettings("local_api"),
            local_status_provider=lambda: FakeLocalStatus(
                configured=True,
                reachable=False,
                configured_model="xiyan",
                message="connection refused",
            ),
        )


def test_model_backed_runtime_preflight_accepts_reachable_local_provider() -> None:
    result = run_runtime_feedback_smoke.ensure_model_backed_runtime_ready(
        settings=FakeSettings("local_api"),
        local_status_provider=lambda: FakeLocalStatus(
            configured=True,
            reachable=True,
            configured_model="xiyan",
        ),
    )

    assert result["ready"] is True
    assert result["backend_mode"] == "local_api"
    assert result["local_configured"] is True
    assert result["local_reachable"] is True
    assert result["local_model"] == "xiyan"
    assert result["remote_api_configured"] is False
