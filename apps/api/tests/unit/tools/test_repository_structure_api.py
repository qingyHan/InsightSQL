"""API 结构守卫解析测试。

职责边界：覆盖生成 TypeScript 中 paths 区块的提取，防止响应 MIME 键被误报为 API 路径。
不覆盖：完整仓库结构扫描和 OpenAPI 生成过程。
"""

from __future__ import annotations

from tools.ci.repository_structure_api import _generated_openapi_paths


def test_generated_openapi_paths_ignore_operation_response_content_keys() -> None:
    generated_types = """
export interface paths {
    "/api/query-sessions": {
        post: operations["create_query_session"];
    };
}
export type webhooks = Record<string, never>;
export interface components {}
export interface operations {
    create_query_session: {
        responses: {
            200: {
                content: {
                    "application/json": {
                        id: string;
                    };
                };
            };
        };
    };
}
"""

    assert _generated_openapi_paths(generated_types) == {"/api/query-sessions"}
