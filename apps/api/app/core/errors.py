"""统一领域错误体系 — Service 层抛出 DomainError，由中间件统一转换为 HTTP 响应。"""

from __future__ import annotations


class DomainError(Exception):
    """Service 层业务异常基类。"""

    def __init__(
        self,
        message: str,
        *,
        code: str = "DOMAIN_ERROR",
        status_code: int = 400,
        detail: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.detail = detail or {}


class NotFoundError(DomainError):
    """资源未找到。"""

    def __init__(
        self, message: str = "资源不存在", *, code: str = "NOT_FOUND", detail: dict | None = None
    ) -> None:
        super().__init__(message, code=code, status_code=404, detail=detail)


class ValidationError(DomainError):
    """输入校验失败。"""

    def __init__(
        self,
        message: str = "输入校验失败",
        *,
        code: str = "VALIDATION_ERROR",
        detail: dict | None = None,
    ) -> None:
        super().__init__(message, code=code, status_code=422, detail=detail)


class PermissionDeniedError(DomainError):
    """权限不足。"""

    def __init__(
        self,
        message: str = "权限不足",
        *,
        code: str = "PERMISSION_DENIED",
        detail: dict | None = None,
    ) -> None:
        super().__init__(message, code=code, status_code=403, detail=detail)


class ConflictError(DomainError):
    """资源冲突。"""

    def __init__(
        self, message: str = "资源冲突", *, code: str = "CONFLICT", detail: dict | None = None
    ) -> None:
        super().__init__(message, code=code, status_code=409, detail=detail)
