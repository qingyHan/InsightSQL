"""统一错误响应格式契约测试。

覆盖 DomainError、HTTPException、RequestValidationError 三条路径，
保证它们
都返回一致的 envelope：{ error, message, status, detail?, path, method, request_id? }。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.testclient import TestClient

from app.core.errors import DomainError, NotFoundError, ValidationError
from app.main import app


def _install_test_endpoints() -> None:
    """在测试期注入几个专用端点，覆盖三条错误路径。

    通过 include_router 一次性挂载，避免重复 route_name 冲突。
    """
    router = APIRouter()

    @router.get("/_err_test/domain")
    def _raise_domain() -> None:
        raise DomainError("domain fail", code="DOMAIN_X", status_code=418)

    @router.get("/_err_test/notfound")
    def _raise_notfound() -> None:
        raise NotFoundError("missing")

    @router.get("/_err_test/validation")
    def _raise_validation() -> None:
        raise ValidationError("bad", detail={"field": "x"})

    @router.get("/_err_test/http")
    def _raise_http() -> None:
        raise HTTPException(status_code=403, detail="custom forbidden")

    @router.get("/_err_test/http_dict")
    def _raise_http_dict() -> None:
        raise HTTPException(status_code=409, detail={"message": "conflict", "extra": 1})

    # 幂等挂载
    if not any(r.path == "/_err_test/domain" for r in app.routes):
        app.include_router(router)


_install_test_endpoints()

client = TestClient(app)


def _assert_envelope(payload: dict, *, status: int, request_path: str, method: str = "GET") -> None:
    assert isinstance(payload, dict)
    assert "error" in payload
    assert "message" in payload
    assert payload.get("status") == status
    assert payload.get("path") == request_path
    assert payload.get("method") == method


def test_domain_error_envelope() -> None:
    resp = client.get("/_err_test/domain")
    assert resp.status_code == 418
    body = resp.json()
    _assert_envelope(body, status=418, request_path="/_err_test/domain")
    assert body["error"] == "DOMAIN_X"
    assert body["message"] == "domain fail"


def test_notfound_error_envelope() -> None:
    resp = client.get("/_err_test/notfound")
    assert resp.status_code == 404
    body = resp.json()
    _assert_envelope(body, status=404, request_path="/_err_test/notfound")
    assert body["error"] == "NOT_FOUND"


def test_validation_error_envelope() -> None:
    resp = client.get("/_err_test/validation")
    assert resp.status_code == 422
    body = resp.json()
    _assert_envelope(body, status=422, request_path="/_err_test/validation")
    assert body["error"] == "VALIDATION_ERROR"
    assert body.get("detail", {}).get("field") == "x"


def test_http_exception_envelope_string_detail() -> None:
    resp = client.get("/_err_test/http")
    assert resp.status_code == 403
    body = resp.json()
    _assert_envelope(body, status=403, request_path="/_err_test/http")
    assert body["error"] == "PERMISSION_DENIED"
    assert body["message"] == "custom forbidden"
    # 当前错误 envelope 契约保留 HTTPException 原始 detail。
    assert body["detail"] == "custom forbidden"


def test_http_exception_envelope_dict_detail() -> None:
    resp = client.get("/_err_test/http_dict")
    assert resp.status_code == 409
    body = resp.json()
    _assert_envelope(body, status=409, request_path="/_err_test/http_dict")
    assert body["error"] == "CONFLICT"
    assert body["message"] == "conflict"
    assert body.get("detail", {}).get("extra") == 1
    assert body.get("detail", {}).get("message") == "conflict"


def test_request_id_echoed_when_present() -> None:
    resp = client.get(
        "/_err_test/notfound", headers={"X-Request-Id": "abc-123"}
    )
    body = resp.json()
    assert body.get("request_id") == "abc-123"


def test_health_endpoint_still_works() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "app" in body
    assert "env" in body
