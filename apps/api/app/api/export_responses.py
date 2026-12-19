from __future__ import annotations

from typing import Any

from fastapi.responses import Response

from app.models.operation_schemas import OperationalArchiveManifestRead

type APIResponseSpec = dict[int | str, dict[str, Any]]

OPERATIONAL_MARKDOWN_RESPONSE: APIResponseSpec = {
    200: {
        "content": {"text/markdown": {"schema": {"type": "string"}}},
        "description": "Successful Response",
    }
}

OPERATIONAL_ARCHIVE_ZIP_RESPONSE: APIResponseSpec = {
    200: {
        "content": {
            "application/zip": {"schema": {"type": "string", "format": "binary"}}
        },
        "description": "Successful Response",
    }
}

OPERATIONAL_DYNAMIC_ARTIFACT_RESPONSE: APIResponseSpec = {
    200: {
        "content": {
            "application/json": {
                "schema": {"type": "object", "additionalProperties": True}
            },
            "application/octet-stream": {
                "schema": {"type": "string", "format": "binary"}
            },
            "text/csv": {"schema": {"type": "string"}},
            "text/markdown": {"schema": {"type": "string"}},
        },
        "description": "Successful Response",
    }
}

QUERY_SESSION_PDF_RESPONSE: APIResponseSpec = {
    200: {
        "content": {
            "application/pdf": {"schema": {"type": "string", "format": "binary"}}
        },
        "description": "Successful Response",
    }
}

QUERY_SESSION_ARCHIVE_MANIFEST_RESPONSE: APIResponseSpec = {
    200: {
        "content": {"application/json": {"schema": {"type": "object"}}},
        "description": "Successful Response",
    }
}

OPERATIONAL_ARCHIVE_MANIFEST_RESPONSE: APIResponseSpec = {
    200: {
        "model": OperationalArchiveManifestRead,
        "description": "Successful Response",
    }
}


def operational_json_response(model: Any) -> APIResponseSpec:
    return {
        200: {
            "model": model,
            "description": "Successful Response",
        }
    }


def attachment_response(
    *,
    content: str | bytes,
    filename: str,
    media_type: str,
) -> Response:
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
