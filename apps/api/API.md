# InsightSQL API Standard

本文档是 API 服务目录下的公开 API 标准入口，面向后端治理、前端建设和后续接口优化。它不是临时盘点文档，也不是替代 OpenAPI 的手写契约；所有实现必须同时满足本文规则、后端 Pydantic/OpenAPI 契约和前端生成类型。

## 1. 权威来源

- 应用 API 统一挂载在 `/api/*`，不允许新增 `/api/v1`、`/api/v2` 或任何并行应用版本前缀。
- 后端配置 `Settings.api_prefix` 固定默认值为 `/api`，FastAPI 只能通过 `app.include_router(api_router, prefix=settings.api_prefix)` 挂载业务路由。
- 根级 `/health` 是唯一稳定例外，用于探活，不属于业务 API。
- OpenAPI 文件是前后端契约同步源：`packages/contracts/openapi/openapi.json`。
- 前端生成类型是 OpenAPI 的直接产物：`apps/web/src/types/api.gen.ts`。
- 后端路由入口是 `apps/api/app/api/router.py`，业务实现必须落在明确的 application/domain/infrastructure owner 中，route 只做 HTTP 编排、权限和 DTO 边界。
- 本文档负责规定 API 命名、前端调用、变更准入和当前接口目录；接口字段细节以 OpenAPI schema 为准。

## 2. 当前契约快照

当前 OpenAPI 快照：

- OpenAPI path 数：110。
- HTTP operation 数：122。
- 方法分布：`GET=91`、`POST=21`、`PUT=5`、`DELETE=5`。
- 业务前缀：`/api/*`。
- 探活例外：`GET /health`。
- 当前无应用级 `/api/v*` 路径。
- 实时通道数：1；当前通道为 `WS /api/query-sessions/{session_id}/events`，归属 `query-sessions`。

按 bounded domain 分组：

| 分组 | path 数 | 定位 |
| --- | ---: | --- |
| `/health` | 1 | 根级探活 |
| `auth` | 2 | 演示会话创建、当前会话读取和删除 |
| `datasources` | 5 | 数据源接入、更新、归档、同步、画像、demo 初始化 |
| `semantic-models` | 6 | 语义模型、修订、建议、bootstrap |
| `query-sessions` | 22 | 查询会话主链路、审批、执行、反馈、导出 |
| `monitor-rules` | 4 | 监控规则和运行任务 |
| `alerts` | 2 | 告警列表与状态流转 |
| `tasks` | 11 | 后台任务中心、摘要、交接、导出 |
| `audit` | 1 | 审计日志 |
| `local-llm` | 2 | 本地 LLM 状态与运行配置 |
| `access-control` | 9 | 权限与安全治理快照 |
| `system-runtime` | 10 | 系统运行态、修正库、运行交付导出 |
| `runtime-feedback` | 12 | 运行反馈、训练包、刷新运行、导出 |
| `training-ops` | 13 | 训练运营快照、刷新运行、报告导出 |
| `delivery-center` | 10 | 交付中心快照、刷新运行、交付导出 |

## 3. 命名硬规则

### 3.1 路径

- 路径段使用小写 kebab-case：`query-sessions`、`delivery-center`。
- 集合资源使用复数名词：`/api/datasources`、`/api/tasks`、`/api/monitor-rules`。
- 单资源使用 `{resource_id}`：`/api/tasks/{task_id}`。
- 当前集合型顶层域：`alerts`、`datasources`、`monitor-rules`、`query-sessions`、`semantic-models`、`tasks`；这类域可以出现 `{id}` 资源定位，顶层命名必须保持复数资源语义。
- 当前单例/运营型顶层域：`access-control`、`audit`、`auth`、`delivery-center`、`local-llm`、`runtime-feedback`、`system-runtime`、`training-ops`；这类域表达运营工作区、单例能力或聚合快照，不允许未经准入卡直接演变为 `{id}` 集合资源。
- 导出统一放在 `/export/*` 下。
- 后台任务创建统一使用 `*-tasks`：`/run-tasks`、`/approval-tasks`。
- 刷新触发统一使用 `refresh-runs` 或更具体的运行资源：`/refresh-runs`、`/offline-refresh-runs`。
- schema 同步触发统一使用 `schema-sync-runs`。
- demo 数据源初始化统一使用 `demo-enterprise-bootstrap-runs`。
- 修订恢复统一使用 `restorations` 资源。
- 生成可复核冷启动配置统一使用 `bootstrap-drafts` 资源。
- 派生只读资源允许使用稳定单数或快照名词：`summary`、`briefing`、`handoff`、`dashboard`、`training-pack`、`profile`、`result`、`logs`、`correction-repository`、`status`；这类资源只能使用 GET，不承担创建或更新语义。
- 不允许新增裸动词路径作为默认设计，例如新的 `/refresh`、`/sync-now`、`/do-*`。
- 带动作语义的路径段必须资源化，只允许使用已定义的资源段：`refresh-runs`、`offline-refresh-runs`、`schema-sync-runs`、`demo-enterprise-bootstrap-runs`、`run-tasks`、`approval-tasks`、`approval-decisions`、`clarification-responses`、`follow-up-sessions`、`bootstrap-drafts`、`archive-manifest` 和 `/export/*`。

### 3.2 方法

- `GET /resources`：列表或集合读取。
- `GET /resources/{id}`：单资源读取。
- `POST /resources`：创建集合资源；当前只允许 `/api/datasources`、`/api/monitor-rules`、`/api/query-sessions` 三个集合根直接创建资源。
- `PUT /resources/{id}`：整体更新当前资源。
- `DELETE /resources/{id}`：归档或删除资源；当前业务默认偏向软归档。
- `POST /resources/{id}/...-tasks`：创建后台任务。
- `POST /resources/{id}/runs`：创建一次同步运行记录。
- `POST /domains/refresh-runs`：创建一次同步刷新运行，返回刷新后的快照。
- `POST /resources/{id}/schema-sync-runs`：创建一次 schema 同步运行。
- `POST /domains/demo-enterprise-bootstrap-runs`：创建一次 demo enterprise 数据源初始化运行。
- `POST /resources/{id}/revisions/{revision_id}/restorations`：从指定修订创建一次恢复。
- `POST /resources/{id}/bootstrap-drafts`：生成一份可复核冷启动草案，不直接保存当前资源。
- `POST /resources/{id}/closures`：创建一次关闭事件，返回关闭后的当前资源。
- `POST /resources/{id}/follow-up-sessions`：基于当前资源创建一个追问子会话。
- `POST /resources/{id}/resumptions`：创建一次恢复事件，返回恢复后的当前资源。
- `POST /resources/{id}/clarification-responses`：提交一份澄清回答，返回重新分析后的当前资源。
- `POST /resources/{id}/approval-decisions`：提交一份审批决策，返回决策后的当前资源。
- `PUT /resources/{id}/status`：更新单资源状态；请求体必须显式携带目标状态。
- `POST /auth/demo-sessions`：创建演示认证会话，并设置当前会话 cookie。
- `DELETE /auth/session`：删除当前认证会话这类单例资源。
- `GET /domains/export/*`：下载或导出产物。

方法语义守卫：

- 事件、运行、任务、决策、恢复、澄清回答等创建型子资源只能暴露 `POST`。
- `PUT /api/alerts/{alert_id}/status` 是当前状态更新的标准形态。
- `GET,PUT /api/local-llm/runtime-config` 是当前本地 LLM 运行配置单例资源的标准形态。
- `GET,POST /api/monitor-rules/{rule_id}/runs` 是同步运行记录的标准形态。
- `GET,POST /api/query-sessions/{session_id}/feedback` 是当前反馈集合的标准形态。
- `GET,PUT,DELETE /api/semantic-models/{datasource_id}` 是当前语义模型单资源的标准形态。
- `GET,DELETE /api/auth/session` 是当前认证会话单例资源的标准形态。
- `POST /api/datasources`、`POST /api/monitor-rules`、`POST /api/query-sessions` 是当前允许的集合根创建形态；其他领域根不得直接新增 POST。
- `summary`、`briefing`、`handoff`、`dashboard`、`training-pack`、`profile`、`result`、`logs`、`correction-repository`、`status` 这类派生只读资源只能暴露 `GET`。

### 3.3 OpenAPI tags

OpenAPI tag 必须按公开 API 领域划分，每个业务 operation 只允许一个 tag。根级 `/health` 是探活例外，不归入业务 tag。

当前 tag taxonomy：

- `/api/access-control/*` -> `access-control`
- `/api/alerts/*` -> `alerts`
- `/api/audit/*` -> `audit`
- `/api/auth/*` -> `auth`
- `/api/datasources/*` -> `datasources`
- `/api/delivery-center/*` -> `delivery-center`
- `/api/local-llm/*` -> `local-llm`
- `/api/monitor-rules/*` -> `monitor-rules`
- `/api/query-sessions/*` -> `query-sessions`
- `/api/runtime-feedback/*` -> `runtime-feedback`
- `/api/semantic-models/*` -> `semantic`
- `/api/system-runtime/*` -> `system-runtime`
- `/api/tasks/*` -> `tasks`
- `/api/training-ops/*` -> `training-ops`

### 3.4 Route owner 与 tag 归属

公开 prefix/tag 只在 `apps/api/app/api/router.py` 的 `api_router.include_router()` 中声明。`apps/api/app/api/routes/*.py` 只声明模块内 `router = APIRouter()` 和本领域 handler，不在 route 模块内重复声明公开 prefix 或 OpenAPI tag。

`API_ROUTE_OWNER_TAXONOMY` 是 route module、公开 prefix 和 OpenAPI tag 的结构守卫来源。新增顶层 API 领域必须先明确 route owner、公开 prefix、OpenAPI tag、资源类型和前端 service 接入方式，再进入实现。

Route 模块如果持有可替换的应用服务实例，必须显式暴露 `get_*_service()` dependency provider，handler 通过 `Depends(...)` 注入；API 测试通过 `app.dependency_overrides` 替换 provider，不直接改写 route 模块全局 service 状态。

当前 route owner taxonomy：

| route module | prefix | tag |
| --- | --- | --- |
| `access_control` | `/access-control` | `access-control` |
| `alerts` | `/alerts` | `alerts` |
| `audit` | `/audit` | `audit` |
| `auth` | `/auth` | `auth` |
| `datasources` | `/datasources` | `datasources` |
| `delivery_center` | `/delivery-center` | `delivery-center` |
| `local_llm` | `/local-llm` | `local-llm` |
| `monitor_rules` | `/monitor-rules` | `monitor-rules` |
| `query_sessions` | `/query-sessions` | `query-sessions` |
| `runtime_feedback` | `/runtime-feedback` | `runtime-feedback` |
| `semantic` | `/semantic-models` | `semantic` |
| `system_runtime` | `/system-runtime` | `system-runtime` |
| `tasks` | `/tasks` | `tasks` |
| `training_ops` | `/training-ops` | `training-ops` |

### 3.5 实时通道

实时通道属于应用 API 标准，但不进入 OpenAPI HTTP operation 统计。当前只允许 `WS /api/query-sessions/{session_id}/events`，用于查询会话事件流，owner 为 `query-sessions`。

实时通道规则：

- 后端只能在已登记 route owner 下声明 `@router.websocket()`，公开路径必须跟随 `api_router.include_router()` 的领域 prefix。
- WebSocket 路径同样禁止新增 `/api/v1`、`/api/v2`、裸动词和退役 alias。
- 前端 WebSocket URL 只能由 `apps/web/src/services/api.ts` 的 `getSessionEventsUrl(sessionId)` 生成；feature/component 可以创建 `WebSocket`，但不得自行拼接 `/api/.../events`。
- 实时通道的认证、租户和角色解析必须复用后端 RequestContext 规则。
- 新增实时通道必须同步本文档、结构守卫和前端 service helper。

### 3.6 OpenAPI operationId

OpenAPI `operationId` 必须是稳定的 route 函数名，不拼接公开 path、HTTP method 或 FastAPI 默认的 `_api_..._{method}` 后缀。

后端通过 `apps/api/app/main.py` 的 `stable_operation_id(route)` 使用 route 函数名生成 OpenAPI `operationId`，并在 `FastAPI(generate_unique_id_function=stable_operation_id)` 中统一启用。Route decorator 不手写 `operation_id`；如需调整 operationId，必须有意识地重命名 route handler，并同步导出 OpenAPI、生成前端类型和更新 API 文档。

规则：

- `operationId` 使用小写 snake_case。
- `operationId` 必须唯一。
- `operationId` 应表达业务动作和资源，例如 `list_sessions`、`create_session_approval_decision`、`download_training_ops_report_markdown`。
- 不允许生成 `create_session_api_query_sessions_post` 这类带 path/method 实现细节的 ID。

### 3.7 当前治理债务

query-session 命令型路径采用资源化子资源命名，auth session 退出表达为当前 session 资源删除，auth demo session 创建表达为复数集合资源创建。后续如发现新的 action 风格或领域命令风格路径，必须先进入 `plan/1.架构治理与API治理执行计划.md` 的准入卡，再按 bounded domain 小批治理，不得作为新接口模板复制。

## 4. 前端调用标准

- 前端请求入口只能通过 `apps/web/src/services/httpClient.ts` 和 `apps/web/src/services/api.ts` 维护。
- `VITE_API_BASE_URL` 默认值为 `/api`；业务 service 传入 `apiRequest()` 的 path 必须是去掉 `/api` 后的相对业务路径，例如 `"/query-sessions"`。
- 不要在组件里直接 `fetch()` 业务 API。
- 不要在组件里拼接 `/api/...`，除非是在处理后端返回的下载链接并且 service 已做统一归一化。
- `fetch()` 只允许出现在 `services/httpClient.ts` 这类 HTTP 基础设施中。
- `apiRequest()` 和 `apiDownloadBlob()` 只允许由 `services/api.ts` 封装成业务函数后供 feature/component 调用。
- `getSessionEventsUrl(sessionId)` 是当前 WebSocket 事件流 URL 的唯一前端生成入口。
- 后端返回的动态下载 path 必须先通过 `services/api.ts` 的统一归一化函数去掉 API base，再传给 `apiDownloadBlob()`。
- 不允许保留泛化 artifact 下载入口；下载能力必须暴露为明确领域函数，例如 training-ops report 下载。
- `services/api.ts` 中传给 `apiRequest()` / `apiDownloadBlob()` 的手写路径必须能匹配 OpenAPI path 模板。
- `services/api.ts` 必须覆盖全部 `/api/*` OpenAPI operation；覆盖口径是 `METHOD + path`，不能只按 path 粗略视为已接入。
- 后端返回的动态下载入口必须有明确领域函数和结构守卫覆盖；当前只允许 training-ops report 动态下载通过 `normalizeApiDownloadPath()` 进入 `apiDownloadBlob()`。
- `apps/web/src/types/api.gen.ts` 是生成契约，允许保留完整 `/api/*` path；手写业务调用不允许复制生成类型里的 `/api` 前缀。
- `apps/web/src/types/api.gen.ts` 不是业务导入面；除 `apps/web/src/types/api.ts` 外，生产代码不得直接导入它。
- `apps/web/src/types/api.ts` 只从生成契约提取 `components` schema，不暴露 `paths` 或 `operations` 作为 feature/service 调用依据。
- feature/component 只能导入 `services/api.ts` 暴露的业务函数和 `types/api.ts` 暴露的 DTO，不能直接绑定生成 OpenAPI path map。
- 新增或修改 API 后必须执行：
  - `cd apps/api && uv run python -m scripts.export_openapi`
  - `cd apps/web && npm run gen:types`
  - `cd apps/web && npm run check:types`
- 前端 DTO 类型优先引用 `apps/web/src/types/api.ts` 中由生成契约派生的类型，禁止让组件自行猜测后端字段。
- 下载接口统一用 `apiDownloadBlob()`；JSON 业务接口统一用 `apiRequest<T>()`。
- `apiRequest<T>()` 必须支持 `204 No Content`，删除类接口的成功响应不得因空 body 解析失败。

## 5. 认证、身份和请求上下文

角色枚举：

- `admin`
- `analyst`
- `auditor`
- `business_user`

身份来源按运行模式解析：

- 演示会话 cookie：由 `/api/auth/demo-sessions` 创建，通过 `DELETE /api/auth/session` 清除，前端请求必须 `credentials: "include"`。
- 受信代理身份头：由网关注入，包含用户、角色、租户和代理认证令牌。
- 开发/测试默认身份：仅在配置允许时使用。

请求头规则：

- `X-Request-Id` 可由客户端传入；后端会在响应头回写。
- 前端错误上报、下载失败、长任务轮询必须保留 `X-Request-Id`，便于后端审计和日志追踪。
- `Authorization` 目前不是前端默认业务会话的主要入口；如接入真实认证代理，应通过 dependencies 层收敛，不在组件里散落鉴权逻辑。

## 6. 错误响应标准

后端错误响应统一使用 envelope：

```json
{
  "error": "VALIDATION_ERROR",
  "message": "请求参数校验失败",
  "status": 422,
  "detail": {},
  "path": "/api/example",
  "method": "POST",
  "request_id": "abc123"
}
```

字段规则：

- `error`：稳定机器码，使用大写 snake case。
- `message`：面向用户或前端 toast 的简短文本。
- `status`：HTTP status code。
- `detail`：保留原始错误上下文；前端不要依赖未文档化的深层结构作为业务状态。
- `path`、`method`、`request_id`：由异常处理器按请求上下文补充。

前端错误显示必须通过统一错误处理工具读取 `message` 或 `detail.message`，不要在组件中硬编码后端异常格式分支。

实现边界：

- `DomainError`、`HTTPException` / `StarletteHTTPException`、`RequestValidationError` 必须统一经 `apps/api/app/main.py` 的 `_build_error_envelope()` 返回错误 envelope。
- 前端错误文案只能经 `apps/web/src/services/httpClient.ts` 的 `extractErrorMessageFromPayload()` 提取，feature/component 不直接解析后端错误 payload。
- 错误 envelope 是当前 API 契约，不是兼容 FastAPI 默认错误格式的过渡层。

## 7. 导出接口标准

导出类接口统一形态：

- Markdown：`GET /api/{domain}/export/*.md`
- JSON：`GET /api/{domain}/export/{resource}` 或 `GET /api/{domain}/export/handoff`
- Archive manifest：`GET /api/{domain}/export/archive-manifest`
- Archive zip：`GET /api/{domain}/export/archive.zip`

标准运营导出域：`access-control`、`delivery-center`、`runtime-feedback`、`system-runtime`、`tasks`、`training-ops`。这类导出属于领域根工作区，路径必须保持 `/api/{domain}/export/*`。

资源实例导出域：`query-sessions/{session_id}`。这类导出属于单个查询会话资源，路径必须保持 `/api/query-sessions/{session_id}/export/*`，不得迁到领域根。

标准运营域 export leaf 只允许：

- `briefing.md`
- `handoff`
- `handoff.md`
- `share.md`
- `archive-manifest`
- `archive.zip`

明确例外：

- `query-sessions/{session_id}` 允许额外导出 `html`、`pdf`、`evidence`。
- `runtime-feedback` 允许额外通过 `{artifact_key}` 下载已登记的运行反馈治理产物。
- `system-runtime` 允许额外导出 `startup-guide.md`。
- `training-ops` 允许额外通过 `{report_key}` 和 `{report_key}.md` 下载已登记的训练运营报告。

后端 API route 必须使用 `app.api.export_responses.attachment_response()` 生成下载响应，不得重复手写 `Content-Disposition`。

导出内容生成归 application 层 owner；route 只负责权限、调用 owner、返回 HTTP attachment。

## 8. 后台任务与刷新运行标准

后台异步任务：

- 创建任务：`POST /api/{domain}/{id}/...-tasks`
- 查询任务：`GET /api/tasks/{task_id}`
- 任务中心列表：`GET /api/tasks`
- 任务状态使用 `pending`、`running`、`succeeded`、`failed`。

同步刷新运行：

- 刷新交付中心：`POST /api/delivery-center/refresh-runs`
- 刷新运行反馈：`POST /api/runtime-feedback/refresh-runs`
- 刷新训练运营：`POST /api/training-ops/refresh-runs`
- 离线刷新训练运营：`POST /api/training-ops/offline-refresh-runs`

命名规则：

- `*-tasks` 创建接口的 `operationId` 必须使用 `create_*_task`。
- `*-runs` 创建接口的 `operationId` 必须使用 `create_*_run`。
- 前端 service 函数名称必须跟随 OpenAPI `operationId` 的资源语义，使用 `create...Task` 或 `create...Run`，不使用裸 `refresh*`、`runAsync*`、`approveAsync*` 作为公开业务函数名。

如果刷新过程变成长耗时后台执行，必须迁移为 `*-tasks` 或显式刷新运行资源，不允许回退到 `/refresh`。

## 9. API 变更准入

任何公开 API 变更必须满足：

1. 先在 `plan/1.架构治理与API治理执行计划.md` 增加准入卡。
2. 明确 owner：route、application service、domain policy、infrastructure adapter、frontend service。
3. 明确是否影响 OpenAPI、前端类型、权限、审计、导出文件名、缓存和后台任务。
4. 不新增并行退役路径 alias；确需阶段性承接外部迁移时，只能在准入卡中定义非公开迁移适配器，不进入公开 OpenAPI。
5. 不新增测试文件；优先复用 `apps/api/tests/unit/api/` 中对应 bounded domain 测试。
6. 修改后必须重新导出 OpenAPI 并生成前端类型。
7. 必须运行与变更匹配的 API 测试、前端类型检查和治理门禁。

最低验证命令：

```bash
cd apps/api && uv run python -m scripts.export_openapi --check
cd apps/web && npm run check:types
make batch0-verify
```

涉及公开 API 契约变更时必须重新生成契约产物：

```bash
cd apps/api && uv run python -m scripts.export_openapi
cd apps/web && npm run gen:types
```

涉及前端调用时必须显式检查前端入口：

```bash
cd apps/web && npm run lint
```

## 10. API 治理完成判定

API 治理不是只看命名是否顺眼，而是必须同时满足以下可验证条件：

- 公开 OpenAPI 只保留 `/api/*` 和 `GET /health`，不得出现应用级 `/api/v*` 并行版本前缀。
- 后端 `Settings.api_prefix`、FastAPI `include_router` 挂载点、前端 `VITE_API_BASE_URL` 默认值必须共同指向 `/api`。
- OpenAPI 当前快照、本文档接口目录、前端生成类型和 `apps/web/src/services/api.ts` 必须同步。
- `apps/web/src/services/api.ts` 覆盖全部 `/api/*` OpenAPI operation，业务组件不得直接 `fetch()` 后端业务 API。
- 生产代码只能通过 `apps/web/src/types/api.ts` 消化生成类型；feature/service 不得直接依赖 `apps/web/src/types/api.gen.ts` 的 `paths` 或 `operations`。
- `DomainError`、`HTTPException` / `StarletteHTTPException`、`RequestValidationError` 必须统一返回错误 envelope，前端必须通过统一 HTTP client 提取错误文案。
- 退役公开路径不得出现在 OpenAPI、后端 route、前端 service、evaluation/modeling 可执行代码或开发脚本中。
- 外部 provider protocol 版本号必须明确归类为外部协议，不进入应用 API 版本治理。
- `tools/ci/repository_structure_api.py` 是 API 契约治理守卫 owner，必须覆盖稳定前缀、退役路径、前端调用、API 标准文档、operationId、path/tag/method/export taxonomy。
- API 变更合入前必须运行 OpenAPI drift、前端类型、结构守卫和测试治理门禁；涉及前端调用时追加前端 lint 或相关 service 测试。

## 11. 当前接口目录

### `/health`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/health` | 根级探活 |

### `auth`

| Method | Path | 说明 |
| --- | --- | --- |
| POST | `/api/auth/demo-sessions` | 创建演示会话 |
| GET | `/api/auth/session` | 读取当前身份会话 |
| DELETE | `/api/auth/session` | 清除当前身份会话 |

### `datasources`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/datasources` | 列出数据源 |
| POST | `/api/datasources` | 创建数据源 |
| PUT | `/api/datasources/{datasource_id}` | 更新数据源 |
| DELETE | `/api/datasources/{datasource_id}` | 归档数据源 |
| GET | `/api/datasources/{datasource_id}/profile` | 读取字段画像 |
| POST | `/api/datasources/{datasource_id}/schema-sync-runs` | 创建 schema 同步运行 |
| POST | `/api/datasources/demo-enterprise-bootstrap-runs` | 创建 demo enterprise 数据源初始化运行 |

### `semantic-models`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/semantic-models/{datasource_id}` | 读取语义模型 |
| PUT | `/api/semantic-models/{datasource_id}` | 保存或覆盖语义模型 |
| DELETE | `/api/semantic-models/{datasource_id}` | 删除语义模型 |
| POST | `/api/semantic-models/{datasource_id}/bootstrap-drafts` | 生成语义冷启动草案 |
| GET | `/api/semantic-models/{datasource_id}/revisions` | 列出修订 |
| GET | `/api/semantic-models/{datasource_id}/revisions/{revision_id}` | 读取单个修订 |
| POST | `/api/semantic-models/{datasource_id}/revisions/{revision_id}/restorations` | 从修订恢复当前语义模型 |
| GET | `/api/semantic-models/{datasource_id}/suggestions` | 获取语义建议 |

### `query-sessions`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/query-sessions` | 列出查询会话 |
| POST | `/api/query-sessions` | 创建查询会话 |
| GET | `/api/query-sessions/suggestions` | 获取查询建议 |
| GET | `/api/query-sessions/{session_id}` | 读取查询会话 |
| DELETE | `/api/query-sessions/{session_id}` | 归档查询会话 |
| POST | `/api/query-sessions/{session_id}/approval-decisions` | 提交同步审批决策 |
| POST | `/api/query-sessions/{session_id}/approval-tasks` | 创建审批执行后台任务 |
| POST | `/api/query-sessions/{session_id}/clarification-responses` | 提交澄清回答 |
| POST | `/api/query-sessions/{session_id}/closures` | 创建会话关闭事件 |
| POST | `/api/query-sessions/{session_id}/follow-up-sessions` | 创建追问子会话 |
| POST | `/api/query-sessions/{session_id}/resumptions` | 创建会话恢复事件 |
| GET | `/api/query-sessions/{session_id}/result` | 读取查询结果 |
| GET | `/api/query-sessions/{session_id}/feedback` | 列出会话反馈 |
| POST | `/api/query-sessions/{session_id}/feedback` | 提交会话反馈 |
| GET | `/api/query-sessions/{session_id}/briefing` | 读取会话简报 |
| GET | `/api/query-sessions/{session_id}/handoff` | 读取会话交接 |
| GET | `/api/query-sessions/{session_id}/export/briefing.md` | 导出会话简报 Markdown |
| GET | `/api/query-sessions/{session_id}/export/handoff` | 导出会话交接 JSON |
| GET | `/api/query-sessions/{session_id}/export/handoff.md` | 导出会话交接 Markdown |
| GET | `/api/query-sessions/{session_id}/export/share.md` | 导出会话分享 Markdown |
| GET | `/api/query-sessions/{session_id}/export/evidence` | 导出证据 JSON |
| GET | `/api/query-sessions/{session_id}/export/html` | 导出 HTML |
| GET | `/api/query-sessions/{session_id}/export/pdf` | 导出 PDF |
| GET | `/api/query-sessions/{session_id}/export/archive-manifest` | 导出归档清单 |
| GET | `/api/query-sessions/{session_id}/export/archive.zip` | 导出完整归档 |

### `monitor-rules`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/monitor-rules` | 列出监控规则 |
| POST | `/api/monitor-rules` | 创建监控规则 |
| PUT | `/api/monitor-rules/{rule_id}` | 更新监控规则 |
| DELETE | `/api/monitor-rules/{rule_id}` | 归档监控规则 |
| POST | `/api/monitor-rules/{rule_id}/runs` | 创建同步监控运行记录 |
| POST | `/api/monitor-rules/{rule_id}/run-tasks` | 创建监控运行后台任务 |
| GET | `/api/monitor-rules/{rule_id}/runs` | 列出监控运行记录 |

### `alerts`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/alerts` | 列出告警 |
| PUT | `/api/alerts/{alert_id}/status` | 更新告警状态 |

### `tasks`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/tasks` | 列出后台任务 |
| GET | `/api/tasks/{task_id}` | 读取后台任务 |
| GET | `/api/tasks/summary` | 读取任务中心摘要 |
| GET | `/api/tasks/briefing` | 读取任务中心简报 |
| GET | `/api/tasks/handoff` | 读取任务中心交接 |
| GET | `/api/tasks/export/briefing.md` | 导出任务中心简报 Markdown |
| GET | `/api/tasks/export/handoff` | 导出任务中心交接 JSON |
| GET | `/api/tasks/export/handoff.md` | 导出任务中心交接 Markdown |
| GET | `/api/tasks/export/share.md` | 导出任务中心分享 Markdown |
| GET | `/api/tasks/export/archive-manifest` | 导出任务中心归档清单 |
| GET | `/api/tasks/export/archive.zip` | 导出任务中心归档 |

### `audit`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/audit/logs` | 查询审计日志 |

### `local-llm`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/local-llm/status` | 读取本地 LLM 状态 |
| GET | `/api/local-llm/runtime-config` | 读取本地 LLM 运行配置 |
| PUT | `/api/local-llm/runtime-config` | 更新本地 LLM 运行配置 |

### `access-control`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/access-control/summary` | 读取权限治理摘要 |
| GET | `/api/access-control/briefing` | 读取权限治理简报 |
| GET | `/api/access-control/handoff` | 读取权限治理交接 |
| GET | `/api/access-control/export/briefing.md` | 导出权限简报 Markdown |
| GET | `/api/access-control/export/handoff` | 导出权限交接 JSON |
| GET | `/api/access-control/export/handoff.md` | 导出权限交接 Markdown |
| GET | `/api/access-control/export/share.md` | 导出权限分享 Markdown |
| GET | `/api/access-control/export/archive-manifest` | 导出权限归档清单 |
| GET | `/api/access-control/export/archive.zip` | 导出权限归档 |

### `system-runtime`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/system-runtime/briefing` | 读取系统运行简报 |
| GET | `/api/system-runtime/handoff` | 读取系统运行交接 |
| GET | `/api/system-runtime/correction-repository` | 读取修正库 |
| GET | `/api/system-runtime/export/briefing.md` | 导出系统运行简报 Markdown |
| GET | `/api/system-runtime/export/handoff` | 导出系统运行交接 JSON |
| GET | `/api/system-runtime/export/handoff.md` | 导出系统运行交接 Markdown |
| GET | `/api/system-runtime/export/share.md` | 导出系统运行分享 Markdown |
| GET | `/api/system-runtime/export/startup-guide.md` | 导出启动指南 Markdown |
| GET | `/api/system-runtime/export/archive-manifest` | 导出系统运行归档清单 |
| GET | `/api/system-runtime/export/archive.zip` | 导出系统运行归档 |

### `runtime-feedback`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/runtime-feedback/dashboard` | 读取运行反馈 dashboard |
| GET | `/api/runtime-feedback/training-pack` | 读取运行反馈训练包 |
| POST | `/api/runtime-feedback/refresh-runs` | 创建运行反馈刷新运行 |
| GET | `/api/runtime-feedback/briefing` | 读取运行反馈简报 |
| GET | `/api/runtime-feedback/handoff` | 读取运行反馈交接 |
| GET | `/api/runtime-feedback/export/briefing.md` | 导出运行反馈简报 Markdown |
| GET | `/api/runtime-feedback/export/handoff` | 导出运行反馈交接 JSON |
| GET | `/api/runtime-feedback/export/handoff.md` | 导出运行反馈交接 Markdown |
| GET | `/api/runtime-feedback/export/share.md` | 导出运行反馈分享 Markdown |
| GET | `/api/runtime-feedback/export/archive-manifest` | 导出运行反馈归档清单 |
| GET | `/api/runtime-feedback/export/archive.zip` | 导出运行反馈归档 |
| GET | `/api/runtime-feedback/export/{artifact_key}` | 导出运行反馈动态治理产物 |

### `training-ops`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/training-ops/summary` | 读取训练运营摘要 |
| GET | `/api/training-ops/briefing` | 读取训练运营简报 |
| GET | `/api/training-ops/handoff` | 读取训练运营交接 |
| POST | `/api/training-ops/refresh-runs` | 创建训练运营刷新运行 |
| POST | `/api/training-ops/offline-refresh-runs` | 创建训练运营离线刷新运行 |
| GET | `/api/training-ops/export/{report_key}` | 下载训练运营 JSON 报告 |
| GET | `/api/training-ops/export/{report_key}.md` | 下载训练运营 Markdown 报告 |
| GET | `/api/training-ops/export/briefing.md` | 导出训练运营简报 Markdown |
| GET | `/api/training-ops/export/handoff` | 导出训练运营交接 JSON |
| GET | `/api/training-ops/export/handoff.md` | 导出训练运营交接 Markdown |
| GET | `/api/training-ops/export/share.md` | 导出训练运营分享 Markdown |
| GET | `/api/training-ops/export/archive-manifest` | 导出训练运营归档清单 |
| GET | `/api/training-ops/export/archive.zip` | 导出训练运营归档 |

### `delivery-center`

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/delivery-center/summary` | 读取交付中心摘要 |
| POST | `/api/delivery-center/refresh-runs` | 创建交付中心刷新运行 |
| GET | `/api/delivery-center/briefing` | 读取交付中心简报 |
| GET | `/api/delivery-center/handoff` | 读取交付中心交接 |
| GET | `/api/delivery-center/export/briefing.md` | 导出交付中心简报 Markdown |
| GET | `/api/delivery-center/export/handoff` | 导出交付中心交接 JSON |
| GET | `/api/delivery-center/export/handoff.md` | 导出交付中心交接 Markdown |
| GET | `/api/delivery-center/export/share.md` | 导出交付中心分享 Markdown |
| GET | `/api/delivery-center/export/archive-manifest` | 导出交付中心归档清单 |
| GET | `/api/delivery-center/export/archive.zip` | 导出交付中心归档 |

## 12. 禁止事项

- 禁止新增 `/api/v1`、`/api/v2`、`api_v1`、`api_v2` 应用 API。
- 禁止在正式业务 API 中用外部 provider protocol 的 `/v1` 命名作为应用路径依据。
- 禁止新增与现有路径并行的退役命名 alias。
- 禁止 route 直接承载复杂业务规则；复杂规则必须有 application/domain owner。
- 禁止前端组件绕过 `services/api.ts` 直接访问业务 API。
- 禁止只改后端 route，不同步 OpenAPI 和前端类型。
- 禁止为一次 API 命名调整新增新的测试文件；先复用现有 bounded domain 测试。
