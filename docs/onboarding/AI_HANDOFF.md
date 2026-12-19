# InsightSQL 源码级 AI 接手文档

> 生成时间：2026-08-09（Asia/Shanghai）
> 原始生成仓库根目录：`/Users/hanqingyang.3/Desktop/project/InsightSQL`
> 当前 Windows 接管根目录：`E:\desktop\InsightSQL`
> 已提交基线：`master@542bff63ca7a30995d3c30066f2ad3a00402beac`
> 事实来源：当前文件系统、Git 工作区、源码、配置、测试、脚本、OpenAPI 和本轮实际命令输出。README 与规划文档只在最后做对照。

## 0. 接手时必须先知道的事实

1. 当前已提交产品是一个可运行的、带语义治理和审批执行链的对话式 Text-to-SQL 平台，不只是 SQL 生成 demo。真实主线是“理解 -> grounding -> 规划 -> SQL draft -> 审批 -> 安全执行 -> 图表/洞察 -> 反馈”。证据入口是 `apps/api/app/api/routes/query_sessions.py` 和 `apps/web/src/features/query-workbench/QueryWorkbench.tsx`。
2. 当前工作区不是干净状态。存在一组尚未提交的 `investigation/diagbench` 变更。它们已经有领域代码、离线运行器、4 个场景和测试，但尚未接入 FastAPI、查询会话、监控告警或前端。不能把它描述成已上线产品能力。
3. 语义配置文件不是线上运行时的最终数据源。`configs/semantic/*.json` 是 bootstrap、评测和示例资产；线上查询从系统数据库中的 `SemanticModel.config_json` 读取，入口是 `SemanticService.get_config()`。
4. 查询创建与查询执行是两个事务阶段。`POST /api/query-sessions` 只完成理解、规划和 SQL 草案，通常停在 `approval_pending`；审批后才进入执行。前端默认通过后台审批任务执行，评测运行器也可调用同步审批端点。
5. LLM 不是唯一 owner。理解和规划先建立规则基线，再把 LLM 当作受校验候选；SQL 先走逻辑计划编译、多源编译或模板编译，只有策略判断基线不足时才走 LLM fallback；洞察也有确定性基线和 LLM 降级路径。
6. 系统有多租户字段、角色权限、审计、SQL 安全、Redis 事件广播和持久化任务记录，但后台 worker 仍是当前 API 进程内的 `ThreadPoolExecutor`，不是独立耐久任务队列。
7. 2026-08-09 当前工作区已在 Windows + Docker Desktop 完成统一验证：后端 `1808 passed, 1 skipped`，前端 `54` 个测试文件、`210 passed`，lint、mypy、OpenAPI 同步、构建、结构守卫和测试治理守卫均通过；PostgreSQL、Redis、MySQL、后端和前端五个 Compose 服务健康，外部数据库 integration 真实通过。
8. `evaluation/reports/full-verify-latest.json` 是 2026-07-19、提交 `542bff6` 的旧验收快照，不覆盖当前未提交的 DiagBench 代码；它的系统步骤全通过，但发布评分卡仍因缺少模型驱动运行反馈而是 `attention`，不能据此宣称完成最终交付。

### 接手文档生成时的未提交工作区

以下状态是 macOS 接手文档生成时的快照；Windows 接管已增加兼容性改动，后续窗口必须先重新执行 `git status --short`，不能把此清单当成当前状态：

```text
 M Makefile
 M docs/architecture/architecture.md
 M tools/ci/repository_structure_evaluation.py
?? apps/api/app/application/investigation/
?? apps/api/app/domain/investigation/
?? apps/api/tests/unit/application/investigation/
?? apps/api/tests/unit/domain/investigation/
?? apps/api/tests/unit/evaluation/test_diagbench_baseline.py
?? apps/api/tests/unit/evaluation/test_diagbench_scoring.py
?? datasets/demo_enterprise/manifests/diagbench_scenarios.json
?? docs/evaluation/insightsql-repositioning-blueprint.md
?? docs/onboarding/
?? evaluation/diagbench/
```

其中 `docs/onboarding/` 是本接手文档本身；其余文件视为用户当前工作。后续窗口不得清理、回退或用 HEAD 覆盖这些改动。

## 1. 项目真实定位与价值

### 1.1 当前已实现定位

当前可运行产品服务四类角色，枚举定义在 `apps/api/app/models/enums.py::UserRole`：

- `business_user`：提问、查看自己的会话、审批自己的查询、查看结果和反馈。
- `analyst`：问数、数据分析和更完整的运营能力。
- `auditor`：审计与治理观察，不能执行所有变更动作。
- `admin`：数据源、语义模型、监控、训练/交付和权限治理。

产品价值不是“把中文交给模型并返回一条 SQL”，而是把自然语言查询变成一个可治理事务：

- 语义层把指标、维度、术语、时间规则、权限和敏感字段变成显式契约。
- `StructuredQueryRequest -> QueryPlan/LogicalPlan -> SqlDraft` 形成可检查的中间表示。
- 审批、SQL 安全、执行修复、状态历史和证据导出提高可审计性。
- 图表、洞察、反馈、评测和训练资产形成能力闭环。

主要证据：

- 查询链：`apps/api/app/application/query/analysis_orchestrator.py`、`execution_orchestrator.py`、`post_execution.py`
- 契约：`apps/api/app/models/query_contracts.py`、`query_session_schemas.py`
- 安全：`apps/api/app/security/sql_safety_service.py`
- 前端产品面：`apps/web/src/app/workspaceRegistry.tsx`
- 离线评测：`evaluation/runners/run.py`

### 1.2 正在形成但尚未集成的定位

当前未提交代码正在增加“经营根因诊断基准 + 参考调查实现 + Evidence-Gate”方向：

- 领域契约：`apps/api/app/domain/investigation/contracts.py`
- 证据门禁：`apps/api/app/domain/investigation/evidence_gate_policy.py`
- 确定性调查编排：`apps/api/app/application/investigation/investigation_runner.py`
- 离线基准：`evaluation/diagbench/`
- 场景：`datasets/demo_enterprise/manifests/diagbench_scenarios.json`

这仍是离线、确定性、4 场景的阶段能力。当前没有：

- `app/api/routes` 下的 investigation 路由；
- Query Workbench 中的调查入口和报告视图；
- Monitor 告警自动触发调查；
- Planner/Critic 的真实 agent 循环；
- 独立 worker 或 MCP server；
- 真实数据轨和大规模公开 benchmark。

因此项目当前真实定位是：成熟度较高的可信问数 L1 平台，加上一条刚进入源码的根因调查/基准化 L2 探索线。

## 2. 真实目录职责地图

| 路径 | 当前真实职责 | 当前状态/边界 |
| --- | --- | --- |
| `apps/api` | FastAPI 后端、迁移、后端脚本和测试 | 当前后端部署单元；入口 `apps/api/app/main.py` |
| `apps/web` | React/Vite 前端和前端测试 | 当前前端部署单元；入口 `apps/web/src/main.tsx` |
| `packages/contracts` | OpenAPI 和 IR JSON Schema | 有实际文件；OpenAPI 是前后端正式契约 |
| `packages/sdk`、`packages/ui` | 预留目录 | 当前为空，不能描述成已有 SDK/UI 包 |
| `configs/semantic` | demo/评测/bootstrap 语义配置 | 不是线上 DB 语义模型的替代品 |
| `configs/prompts` | 四个 LLM 阶段的 system/user prompt 模板 | 由 `PromptService` 加载 |
| `configs/runtime` | 查询管线调优 JSON | 由 `apps/api/app/core/pipeline_config.py` mtime 缓存加载 |
| `configs/evaluation` | suite、holdout、calibration 和 manifest | 当前评测配置入口之一 |
| `datasets` | demo 数据、标签、manifest、raw/staging/processed 资产 | 数据资产，不是在线服务代码 |
| `evaluation` | 评测 runner、metric、report、holdout、feedback、training workflow | 独立离线产品线；主入口 `evaluation/runners/run.py` |
| `evaluation/diagbench` | 当前未提交的根因诊断基准 | 已可离线运行，未接产品主链 |
| `modeling` | 训练、split、export 和生成报告 | 离线建模产品线；很多 report 是生成物 |
| `infra/docker` | Compose、API/Web 镜像、Nginx、demo MySQL 初始化 | 当前唯一有文件的 infra 子域 |
| `infra/deployment`、`infra/monitoring` | 预留目录 | 当前无实际文件，不应声称已有 K8s/监控配置包 |
| `tools/ci` | 架构、契约、测试治理和语法守卫 | `check_repository_structure.py`、`check_test_governance.py` |
| `tools/data` | demo 数据生成和数据库构建 | 真实测试数据源生成入口 |
| `tools/dev` | 本地栈、全量验证、反馈刷新、模型/训练辅助 | 部分脚本有历史命令提示，使用前看源码 |
| `docs` | 架构、决策、运营、评测和学习材料 | 仅辅助；`docs/learn` 不作为架构事实源 |
| `plan`、`作业` | 计划和课程/过程材料 | 非运行时、非核心架构依据 |
| `runtime`、`outputs` | 本地运行产物 | 不属于源码，应被忽略 |
| `.github/workflows/verify.yml` | GitHub CI | 当前只跑 lint/type/security/unit/build/schema/diff hygiene，不跑全部本地治理步骤 |
| `.claude/settings.local.json` | 本机 Claude 工具权限设置 | 开发工具本地配置，不参与 InsightSQL 运行时 |
| `.mypy_cache`、`.pytest_cache`、`.ruff_cache`、`.uv-cache` | 本机验证/依赖缓存 | 可再生，不是源码或交付证据 |
| `.git`、`.DS_Store` | Git 元数据和 macOS 产物 | 不参与产品运行 |

### 四个真实入口

- 前端入口：`apps/web/src/main.tsx::createRoot(...).render(<App />)`。
- 后端入口：`apps/api/app/main.py::app`，Makefile 用 Uvicorn 启动。
- 常规评测入口：`evaluation/runners/run.py::main` / `EvaluationRunner`；demo 包装入口是 `evaluation/runners/run_demo_enterprise_eval.py`。
- 配置入口：运行时环境变量由 `apps/api/app/core/config.py::Settings` 解析；文件配置分布在 `configs/runtime`、`configs/prompts`、`configs/semantic`、`configs/evaluation`。

## 3. 如何启动与验证

### 3.1 依赖和版本 owner

- Python 版本和依赖：`apps/api/pyproject.toml`、`apps/api/uv.lock`，要求 Python `>=3.12`。
- 前端依赖：`apps/web/package.json`、`apps/web/package-lock.json`，CI 使用 Node 20。
- 容器服务：`infra/docker/docker-compose.yml`。
- 常用命令 owner：根目录 `Makefile`。
- 环境变量全集：根目录 `.env.example`；真实 `.env` 包含本地秘密，不应复制到文档或日志。

`Settings` 的读取优先级是构造参数、真实环境变量、`apps/api/.env`/根目录 `.env`、file secrets，证据是 `apps/api/app/core/config.py::settings_customise_sources()`。

### 3.2 开发启动

Windows 是当前主要开发环境，依赖服务和整栈验收优先使用 Docker Desktop：

```powershell
python -m pip install uv
uv sync --project apps/api --extra dev
Set-Location apps/web
npm ci
Set-Location ../..

# API + Vite 开发模式，并自动使用 Docker 依赖服务
pwsh -File tools/dev/start_local_stack.ps1

# 完整容器栈
docker compose -f infra/docker/docker-compose.yml up --build

# Windows batch0 等价门禁
pwsh -File tools/dev/verify_windows.ps1
```

Linux/macOS 的 `make api-dev`、`make web-dev`、`make podman-up` 和 `make batch0-verify` 仍作为兼容入口保留；它们不是 Windows 主入口。

Compose 服务：

- `postgres:16-alpine`：系统元数据库，默认主机端口 5432。
- `redis:7-alpine`：事件总线和分布式锁候选，默认 6379。
- `mysql:8.4`：demo 业务库，默认 3306。
- `backend-app`：FastAPI，默认 8000。
- `frontend-web`：Nginx 托管前端并反代 `/api`，默认主机端口 80。

证据：`infra/docker/docker-compose.yml`、`infra/docker/nginx/default.conf.template`。

### 3.3 数据初始化

容器健康后，管理员可调用：

```text
POST /api/datasources/demo-enterprise-bootstrap-runs
```

路由在 `apps/api/app/api/routes/datasources.py::create_demo_enterprise_bootstrap_run()`，内部调用：

- `apps/api/scripts/bootstrap_demo_enterprise_mysql.py::bootstrap_demo_enterprise_mysql()`
- `apps/api/scripts/bootstrap_demo_enterprise_raw_mysql.py::bootstrap_demo_enterprise_raw_mysql()`

analytics bootstrap 会生成 seed、构建 MySQL、注册数据源、同步 schema，并把 `configs/semantic/demo-enterprise-analytics.json` 校验后写入系统数据库。

### 3.4 开发者必须掌握的验证命令

```bash
# 当前最完整的不依赖外部 LLM 的统一门禁
make batch0-verify

# 按需拆分
make structure-check
make test-governance-check
make api-lint
make api-type
make api-openapi-check
make api-test
make web-lint
make web-types
make web-test
make web-build

# 会生成/刷新评测和交付报告，成本明显更高
make full-verify

# 当前未提交的确定性 DiagBench，不调用 LLM API
make diagbench

# 当前未提交的远程 LLM 对抗基线，会产生真实 API 调用
make diagbench-baseline
```

不要把 `make full-verify` 当作每个小改动的默认命令。它除了测试还会运行评测、刷新运行反馈/训练运营和发布评分卡产物。日常先按修改边界跑定向测试，阶段验收再跑 `batch0-verify` 或 `full-verify`。

### 3.5 已经过时或需谨慎的入口

- `tools/dev/start_local_services.sh` 假定 `/usr/local/postgresql` 和 `/usr/local/redis`，且末尾提示 `make test-llm-api-suite`、`make start-local-stack`，这两个 target 当前不存在。
- `docs/operations/startup.md` 已升级为 Windows 主入口，覆盖 Docker Compose、demo 初始化、OpenAPI 同步和当前完整门禁。
- Windows 使用 `tools/dev/start_local_stack.ps1`，优先 Docker、再兼容 Podman；Linux/macOS 的 `tools/dev/start_local_stack.sh` 保留。容器失败时两者都可降级到 SQLite + memory/thread runtime，但降级结果不等价于企业栈验收。
- `make start-local-llm-vllm`、`make verify-local-llm` 和训练 smoke 都是本地模型/训练入口，不属于普通前后端开发必需项。

## 4. 后端架构地图

### 4.1 分层与依赖

```text
FastAPI route/dependency
  -> application use case/facade/orchestrator
    -> domain policy/compiler
    -> infrastructure DB/LLM/event/file adapter
    -> security/query_runtime
  -> Pydantic response
```

主要目录：

| 路径 | Owner | 不应负责 |
| --- | --- | --- |
| `app/api` | HTTP、Depends、角色检查、DTO、错误映射 | 查询规划、SQL 拼装、洞察算法 |
| `app/application` | 用例、事务、阶段编排、跨领域协作 | HTTP 细节、底层驱动细节 |
| `app/domain` | 规则、策略、IR、compiler、质量判断 | DB session、HTTP、provider 调用 |
| `app/infrastructure` | DB、LLM、Redis、文件、训练/评测适配 | 产品用例编排 |
| `app/models` | ORM、Pydantic 契约、枚举 | 复杂流程控制 |
| `app/security` | SQL 安全边界 | SQL 生成和执行 |
| `app/query_runtime` | pipeline 事件和 runtime contract | 查询业务 owner |

结构守卫会检查这些方向，入口是 `tools/ci/check_repository_structure.py`。

### 4.2 应用启动行为

`apps/api/app/main.py` 在 import 时：

1. 加载 `Settings` 并执行 `validate_runtime()`；生产模式要求非默认 secret、`auth_mode=proxy`、代理共享密钥，并禁止 demo actor fallback。
2. 注册 GZip、Request ID、Prometheus、CORS 和 rate limit middleware。
3. 暴露 `/health`、`/metrics` 和统一 `/api/*` 路由。

lifespan 中：

- SQLite 自动 `create_all`。
- 非生产、非 SQLite 且没有 `alembic_version` 时也会 `create_all`。
- 生产环境不自动建表，必须先跑 Alembic，然后 `ensure_system_schema_integrity()`。
- 启动 scheduler；关闭时停止 scheduler、后台任务执行器和 LLM clients。

迁移当前只有：

- `apps/api/migrations/versions/0001_baseline_baseline_insightsql_schema_0_2_0.py`
- `apps/api/migrations/versions/0002_add_audit_log_request_id.py`

### 4.3 API 面

路由注册 owner 是 `apps/api/app/api/router.py`。当前 OpenAPI 有 110 个 path、122 个 HTTP operation、155 个 schema。主要资源：

- `/api/auth`
- `/api/datasources`
- `/api/semantic-models`
- `/api/query-sessions`
- `/api/tasks`
- `/api/alerts`、`/api/monitor-rules`
- `/api/audit`
- `/api/system-runtime`
- `/api/local-llm`
- `/api/runtime-feedback`
- `/api/training-ops`
- `/api/delivery-center`
- `/api/access-control`

## 5. 一次查询的源码级调用链

### 5.1 总调用链

```text
QueryWorkbenchComposeBar
  -> apps/web/src/services/api.ts::createSession()
  -> POST /api/query-sessions
  -> apps/api/app/api/routes/query_sessions.py::create_session()
  -> QueryCommandUseCases.create_session()
  -> QuerySessionCommandService.create_session()
  -> QueryAnalysisOrchestrator.run_analysis()
  -> UnderstandingService.analyze()
  -> RoleScopePolicy.apply_request_scope()
  -> PlanningService.ground_schema()
  -> PlanningService.build_query_plan_async()
  -> SQLGeneratorService.generate_async()
  -> SQLRepairService.stabilize_before_approval()
  -> QuerySessionRead(status=approval_pending/clarify_pending)

用户批准
  -> POST /api/query-sessions/{id}/approval-tasks
  -> BackgroundTaskService.submit()
  -> QuerySessionCommandService.execute_prepared_session()
  -> QueryExecutionOrchestrator.execute_prepared_session()
  -> ExecutionService.execute()
  -> SQLSafetyService.validate()
  -> SQLExecutor.execute()
  -> QueryResultPostProcessor.post_process_results()
  -> ResultService -> ChartService -> InsightService
  -> SessionProjectionService.serialize_session()
  -> QuerySessionRead(status=completed/failed)
  -> WebSocket /api/query-sessions/{id}/events + session refresh
  -> QueryWorkbenchActiveSessionContent
```

### 5.2 逐阶段 owner

| 步骤 | 文件与符号 | 输入 | 输出 | 为什么存在 | 不负责 |
| --- | --- | --- | --- | --- | --- |
| 前端提交 | `apps/web/src/features/query-workbench/QueryWorkbench.tsx`、`apps/web/src/features/query-workbench/useQueryWorkbenchSessionActions.ts::handleCreateSession()` | datasource、中文问题 | `QuerySession` | 组织用户交互和前端状态 | 理解/SQL 规则 |
| API client | `apps/web/src/services/api.ts::createSession()` | JSON request | typed response | 统一 API 路径和契约 | 页面状态 |
| HTTP route | `apps/api/app/api/routes/query_sessions.py::create_session()` | `QuerySessionCreate` + `RequestContext` | `QuerySessionRead` | 鉴权、LLM 并发限流、session scope | 业务算法 |
| 会话创建 | `apps/api/app/application/query/session_commands.py::create_session()` | payload、actor、DB | 持久化 session | 校验数据源、读取 snapshot/semantic、创建聚合根 | SQL 执行 |
| 分析编排 | `apps/api/app/application/query/analysis_orchestrator.py::run_analysis()` | session、semantic、snapshot | request/grounding/plan/draft 写入 session | 定义审批前流水线和超时边界 | 审批后执行 |
| 理解 | `apps/api/app/application/understanding/service.py::analyze()` | question、semantic、snapshot、feedback | `StructuredQueryRequest`、summary、clarifications、trace | 把自然语言变成结构化槽位 | 选择表连接和生成 SQL |
| 权限范围 | `apps/api/app/domain/query/role_scope_policy.py::apply_request_scope()` | request、role/user、semantic | 加入 `scoped_filters` 的 request | 在规划前固定行级范围 | HTTP 鉴权 |
| grounding | `apps/api/app/domain/semantic/grounding_service.py::ground_schema()` | request、snapshot、semantic | `dict` grounded context/evidence | 选择候选表、字段、join path 并按 token budget 裁剪 | 决定最终 SQL |
| 规划 | `apps/api/app/application/planning/service.py::build_query_plan_async()` | request、grounding、semantic | `QueryPlan`/`LogicalPlan` | 建立步骤、依赖、操作符和策略 | 执行 SQL |
| SQL 生成 | `apps/api/app/application/sql/generator_service.py::generate_async()` | request、plan、grounding、semantic | `SqlDraft` | 统一编译器选择和 LLM fallback | 安全放行和执行 |
| 预审批修复 | `apps/api/app/application/sql/repair_service.py::stabilize_before_approval()` | plan/draft/context | 稳定 draft + repair attempts | 提前修正可确定的 contract/schema 问题 | 用户审批 |
| 审批 | `apps/api/app/application/query/session_commands.py::prepare_async_approval()`、`ApprovalGuardPolicy` | decision、session version | `executing` session/task | 把风险确认与执行分开 | SQL 算法 |
| 执行编排 | `apps/api/app/application/query/execution_orchestrator.py` | 持久化 IR + 当前 semantic/snapshot | execution result | 对齐基线、执行、修复、失败处理、后处理 | HTTP response 细节 |
| 安全 | `apps/api/app/security/sql_safety_service.py::validate()` | SQL、semantic、grounding | allow warnings/decisions 或异常 | 执行前硬边界 | 生成正确业务 SQL |
| 执行 | `apps/api/app/application/execution/service.py::execute()` | draft、datasource、semantic | `ExecutionResult` | 依赖契约、bindings、SQL 调用、错误分类 | 图表/洞察 |
| DB adapter | `apps/api/app/infrastructure/db/sql_executor.py::execute()` | SQL + bind params | rows/columns/truncation | SQLAlchemy 执行和最大行数控制 | 语义判断 |
| 后处理 | `apps/api/app/application/query/post_execution.py::post_process_results()` | execution result | datasets/charts/insight/completed session | 串起结果质量、图表和洞察阶段 | 重新规划 |
| 响应投影 | `apps/api/app/application/query/session_projection.py` | ORM aggregate + dedicated records | `QuerySessionRead` | 把延迟 JSON、历史、repair、结果统一成 API DTO | 改变业务状态 |

### 5.3 状态机真实情况

状态枚举在 `apps/api/app/models/enums.py::QuerySessionStatus`：

```text
created -> understanding -> clarify_pending
                         -> planned -> sql_draft_ready -> approval_pending
                         -> executing -> post_processing -> visualizing
                         -> insight_generating -> completed
任意关键阶段可进入 failed；拒绝进入 cancelled；归档进入 archived
```

`SessionLifecycleService.transition_state()` 统一写 version、状态历史、事件和 actor 信息，但它没有维护合法迁移图，也不会拒绝任意 `current -> new` 组合。合法性目前依赖各 orchestrator/command 的调用顺序，这是当前边界风险。

## 6. 核心领域模型

| 概念 | 定义与核心字段 | 创建者 | 消费者/出现时点 | 清晰度判断 |
| --- | --- | --- | --- | --- |
| QuerySession | ORM `apps/api/app/models/db.py::QuerySessionModel`；DTO `apps/api/app/models/query_session_schemas.py::QuerySessionRead`。字段含 tenant/user、question、status/version、structured request、grounding、plan、draft、result、charts、insight、trace/audit tails | `QuerySessionCommandService.create_session()` | 全链路聚合根，最终投影给前端 | 清晰，但 ORM 同时保存大量 JSON 摘要，复杂度高 |
| StructuredRequest | 实际类名 `StructuredQueryRequest`，`apps/api/app/models/query_contracts.py`；intent、metrics、dimensions、time/filter/ranking/comparison/drilldown/scope/confidence | `UnderstandingService` | role scope、grounding、planning、compiler、insight | 清晰，是核心 IR |
| QueryPlan | `apps/api/app/models/query_contracts.py::QueryPlan`；score、strategy、steps、signal trace、logical plan | `PlanningService` | compiler、repair、approval diagnostics、evaluation | 较清晰，逻辑计划契约丰富 |
| SQLDraft | 实际类名 `SqlDraft`/`SqlDraftStep`；SQL、风险、目标表字段、runtime bindings、derived spec、bind params | `SQLGeneratorService` | repair、安全、execution、审批 UI | 清晰；多个 compiler owner 需要谨慎修改 |
| GroundedContext | 没有 Pydantic/domain class，当前是 `dict[str, Any]`；含 dialect、candidate/required tables/fields、join paths、token stats、evidence | `GroundingService` | planning、compiler、安全、诊断、反馈 trace | 不够清晰，是关键链路中最明显的弱类型边界 |
| SemanticConfig | `apps/api/app/models/semantic_schemas.py::SemanticConfig` | bootstrap/API 保存；运行时由 `SemanticService.get_config()` 反序列化 | 理解、grounding、规划、SQL、安全、结果、权限 | 清晰，但 join relation 治理不完整 |
| Metric | `SemanticMetricDefinition`；name/expression/source table/synonyms/time/unit/priority | 配置编辑/bootstrap | 理解、grounding、compiler、safety、chart/insight | 清晰 |
| Dimension | `SemanticDimensionDefinition`；name/source table/column/synonyms/drilldown | 同上 | 同义词命中、filter、group/join、drilldown、安全 | 清晰 |
| BusinessTerm | `BusinessTermDefinition`；term/target type/target name | 同上 | semantic signal resolver/understanding | 简单清晰 |
| TimeRule | `TimeRuleDefinition`；phrase/mode/value | 同上 | understanding time resolver | 简单，但表达能力偏配置式 |
| Approval | 无独立 Approval aggregate。由 `ApprovalStatus`、`QuerySessionApprove`、session 字段和 `ApprovalGuardPolicy` 共同表达 | 用户/API | command service 和 execution gate | 分散但可追踪 |
| Repair | 无单一 Repair 类。读模型是 `RepairAttemptRead`，持久化是 `SessionRepairAttemptModel`，行为在 `application/sql/repair_service.py` 和 domain policies | analysis/execution repair | diagnostics、feedback、evaluation、前端 operations | 能力完整但 owner 分布广 |
| Feedback | `QuerySessionFeedbackModel`、`QuerySessionFeedbackCreate/Read` | `QueryFeedbackService.submit_feedback()` | runtime feedback 导出、未来理解 feedback signals | 清晰，已形成真实闭环输入 |
| Dataset | `apps/api/app/models/result_schemas.py::ExecutionDataset`，持久化 `QuerySessionResultDatasetModel` | execution/result post processor | chart、insight、API result | 清晰，已从 session 大 JSON 拆出专用存储 |
| ChartSpec | `apps/api/app/models/result_schemas.py::ChartSpec` | `apps/api/app/domain/result/chart_service.py` | Query Workbench chart section/ECharts | 清晰，规则生成，不依赖 LLM |
| InsightReport | `apps/api/app/models/result_schemas.py::InsightReport` | `apps/api/app/application/insight/service.py` | feedback section、export、evidence policy | 清晰，确定性基线 + 可选 LLM |

## 7. 中文问题如何变成 SQL

### 7.1 意图理解

Owner：`apps/api/app/application/understanding/service.py::UnderstandingService`。

处理：

1. `UnderstandingHeuristicProjector` 建立上下文 request、启发式 projection 和证据。
2. feedback adapter 提供历史反馈信号并影响候选重排/置信度。
3. 对占比、歧义原因、排名展示等明确场景走 deterministic fast path。
4. 其他场景调用 LLM candidate runner。
5. LLM candidate 必须经过 parser、semantic/schema validation、slot arbitration 和 heuristic guardrail。
6. finalizer 生成最终 request、clarification 和 trace。

依赖：规则、语义配置、schema、可选 LLM、历史反馈。LLM 缺失/超时/候选无效时回退 heuristic；不因 LLM 不可用而终止整个链路。

### 7.2 Grounding

Owner：`apps/api/app/domain/semantic/grounding_service.py::GroundingService`。

它根据问题词、StructuredRequest、metric/dimension 映射、默认实体表、外键和 `join_relations` 建候选图；必选表字段优先，相关表扩展，最后按 token budget 裁剪。输出仍是字典，并附 `GroundingEvidenceService` 生成的证据。

失败边界：无 schema 时返回空候选上下文；未命中词时保留前几个默认表。它不会自行询问用户，也不直接生成 SQL。

### 7.3 查询规划

Owner：`apps/api/app/application/planning/service.py::PlanningService` 和 `apps/api/app/application/planning/query_plan_workflow.py`。

规则计划始终可生成。异步路径可请求 LLM plan candidate，但必须经过 node type、join path、dependency contract、wrapper/post-node chain 和 logical plan validation。无效候选回退规则计划。规划结果会生成 risk/guard flags，供 approval 和 evaluation contract gate 使用。

### 7.4 SQL draft 生成

Owner：`apps/api/app/application/sql/generator_service.py::SQLGeneratorService`。

真实选择顺序：

1. `apps/api/app/domain/sql/logical_plan_draft_compiler.py::SQLLogicalPlanDraftCompiler`
2. `apps/api/app/domain/sql/multi_source_sql_compiler.py::MultiSourceSQLCompiler`
3. `apps/api/app/domain/sql/template_draft_compiler.py::SQLTemplateDraftCompiler`
4. `apps/api/app/application/sql/llm_fallback.py::SQLLLMFallbackGenerator`，只在异步入口、策略允许且非 heuristic backend 时尝试覆盖 baseline

每个 draft 都会附 generation provenance 和 SQL IR preview。

`MultiSourceSQLCompiler` 只负责多来源指标的确定性 SQL 组合；`SQLGeneratorService` 才是选择 owner 和统一入口。两者不是同级总控。

### 7.5 修复、安全和执行

- 预审批修复和运行时修复总入口：`apps/api/app/application/sql/repair_service.py::SQLRepairService`。
- 策略分散在 `apps/api/app/domain/sql/schema_repair_policy.py`、`apps/api/app/domain/sql/repair_strategy_policy.py`、`apps/api/app/domain/sql/role_scope_repair_policy.py` 等。
- 执行前硬安全入口：`apps/api/app/security/sql_safety_service.py::SQLSafetyService.validate()`。
- 执行用例：`apps/api/app/application/execution/service.py::ExecutionService.execute()`。
- 外部 DB：`apps/api/app/infrastructure/db/external_database.py` 和 `apps/api/app/infrastructure/db/sql_executor.py`。

运行时失败会分类为 syntax/object/permission/timeout/empty/dependency drift/unreasonable/unknown，按预算尝试修复并记录专用 `SessionRepairAttemptModel`。无法恢复则由 `QueryExecutionFailureHandler` 进入 `failed`。

### 7.6 空结果和 schema drift

- 成功但空行会生成 warning，并标记 `ExecutionErrorType.EMPTY_RESULT`，让 repair loop 有机会调整，而不是伪装成正常成功。
- missing column/table 由 `SQLSchemaRepairPolicy` 从错误文本提取标识，结合当前候选表字段做近似映射。
- schema repair 会修改本次执行内存中的 request/semantic 副本，不会自动持久化回语义模型。
- 角色 scope、步骤依赖和 operator chain 的 drift 有独立策略与诊断。

## 8. 语义模型机制

### 8.1 当前 demo 配置

`configs/semantic/demo-enterprise-analytics.json` 当前有：

- 9 metrics
- 9 dimensions
- 5 business terms
- 3 time rules
- 1 sensitive field
- 4 drilldown rules
- 2 role policies
- 0 explicit join relations
- default entity table：`vw_sales_order_item_enriched`

### 8.2 生命周期

```text
JSON/bootstrap 或前端编辑
  -> SemanticConfig Pydantic 校验
  -> SemanticService.validate_config(latest schema snapshot)
  -> SemanticModel.config_json 当前版本
  -> SemanticModelRevision 追加不可变修订
  -> 查询时 SemanticService.get_config()
  -> understanding/grounding/planning/compiler/safety/result
```

保存入口：`apps/api/app/api/routes/semantic.py`。应用 owner：`apps/api/app/application/semantic/service.py`。

已校验：default table、metric table/time column、dimension table/column、drilldown target/cycle、sensitive field、role filter dimension、drilldown rule metric/dimension。

当前缺口：

- `join_relations` 已进入 `SemanticConfig` 并被 grounding/compiler 消费，但 `SemanticService.validate_config()` 没有校验 join table/column。
- `SemanticConfigDiffRead` 和 `_build_diff_summary()` 没有 `join_relations` bucket，join 修改不会进入 change count/diff summary。
- metric `expression` 中的字段没有在 semantic 保存阶段做完整 AST/schema 校验；主要在编译/执行安全阶段暴露。

### 8.3 同义词、术语和时间规则如何生效

- metric/dimension synonyms 和 business terms：`domain/understanding/semantic_signal_resolver.py`、`normalizer.py`。
- time rules：`domain/understanding/time_resolver.py` 及 Understanding 的 time evidence。
- 表字段映射：metric `source_table/expression/default_time_column`，dimension `source_table/column`。
- 敏感字段：执行前 `SQLSafetyService` deny/mask；展示时 `domain/result/result_service.py` 再做角色相关脱敏。
- role policy：`domain/query/role_scope_policy.py` 在 grounding 前加入 scope filter。
- 下钻：dimension `drilldown_to` 和 `drilldown_rules`，由理解、规划和 SQL compiler 消费。
- join：优先 schema snapshot 外键，同时支持 semantic `join_relations`。

判断：当前已经超出“单个 JSON 配置文件”，因为它有 DB 当前版本、修订、rollback、diff、bootstrap、suggestion、schema validation、权限和多阶段消费；它是语义层平台雏形。但其 join relation 和表达式治理尚未达到完整语义平台水平。

## 9. SQL 安全、注入与只读边界

`SQLSafetyService` 当前硬检查：

- 禁止 INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE。
- 禁止多语句。
- sqlglot AST 根必须是 SELECT/WITH。
- 敏感字段 `deny` 直接阻断，`mask` 产生警告并在展示阶段脱敏。
- 字段必须来自 metric/dimension、metric expression、投影 alias 或 grounding 中的外键 join keys。
- bind 参数在 parse 时中和，执行时通过 SQLAlchemy `text(sql)` + params 传入。

执行层再做：

- statement timeout（PostgreSQL `statement_timeout`、MySQL `max_execution_time`）。
- `max_rows + 1` 截断检测。
- step dependency/runtime binding/derived dataset contract validation。

真实边界：

- 规则 compiler 使用 bind params，降低值注入风险。
- LLM SQL 仍必须经过只读、AST、字段白名单和敏感字段校验。
- sqlglot parse 失败会退回 regex 列提取；只读黑名单仍执行，但字段识别精度比 AST 路径弱。
- 外部连接本身没有统一执行 `SET TRANSACTION READ ONLY`。真正的纵深防御依赖 SQLSafetyService 加数据库只读账号；demo 配置确实使用 readonly user。
- 缺少 WHERE/LIMIT 当前是 warning，实际行数由执行层上限兜底。

### Owner callback 耦合

`QueryExecutionOrchestrator` 把 draft alignment、repair、diagnostics 等 callback 交给运行执行协调器。结构守卫对 domain owner callback 有专门检查，但运行时修复仍通过多个 service callback 协作。这种耦合被限制在 execution/repair 边界，没有扩散到 route；理解代码时不要误以为 `ExecutionService` 单独拥有完整修复循环。

## 10. 结果、图表与洞察

### 10.1 结果数据集

`ExecutionService` 产出 `ExecutionResult.datasets`。`SessionResultDatasetService` 把完整数据集写入 `QuerySessionResultDatasetModel`，session 主行可只保留 summary 和兼容 fallback。相关开关在 `Settings` 的 `session_result_*` 字段。

### 10.2 图表

`apps/api/app/domain/result/chart_service.py::ChartService` 是确定性 owner。它根据字段类型、请求 intent、comparison/ranking/derived signal 生成 `ChartSpec`，空数据不生成图表。前端 `apps/web/src/components/ChartView.tsx` 使用 ECharts 展示。

### 10.3 洞察

`apps/api/app/application/insight/service.py::InsightService`：

1. 先用 row count、top row、IQR anomaly、comparison 和 derived signals 生成确定性报告。
2. 满足模型路由和 LLM data policy 时，发送结果摘要而不是原始数据行。
3. LLM 超时/失败回退确定性报告。
4. `InsightEvidencePolicy` 校验 evidence refs，降级无支持语句。

图表与洞察 owner 已分开；它们都只消费执行结果，不反向修改 SQL 计划。

## 11. 反馈、训练运营与交付

### 11.1 反馈闭环

`QueryFeedbackService.submit_feedback()` 持久化 helpful/rating/comment/tags/ui_context，并把理解 trace、SQL draft、安全决策、repair、provider、semantic context 和结果质量汇成反馈 trace。后续查询的 `UnderstandingFeedbackAdapter` 会把可用历史反馈转成理解信号。

因此反馈不只是展示计数，确实进入下一次理解的候选重排和置信度计算。离线 `evaluation/feedback` 再把反馈导出成 preference/revision/training pack。

### 11.2 训练运营/交付中心的真实性质

- `TrainingOpsService` 主要读取和刷新 `evaluation`/`modeling` 生成的报告，再组装 summary、briefing、handoff 和 archive。
- `DeliveryCenterService` 汇总 full verify、readiness、反馈、文档和安全基线产物。
- 两者是“离线证据的产品化控制面”，不是在线训练平台或部署平台。

高复杂度 owner：

- `application/training_ops/builder.py`：3151 行。
- `application/delivery_center/builder.py`：3933 行。
- `models/operation_schemas.py`：1981 行。

这些文件虽有明确领域 owner，但装配职责和展示契约非常密集，是后端当前最不适合新手直接修改的区域。

## 12. 前端架构地图

### 12.1 技术栈与入口

- React 18 + TypeScript 5.7 + Vite 6。
- Ant Design 5、ECharts 5、Zustand 5。
- 单页应用，不使用 React Router；使用 URL hash + localStorage 保存 workspace。
- `apps/web/src/main.tsx` 挂载 `App`。
- `apps/web/src/App.tsx` 负责 auth/shell/theme/runtime summary/workspace composition。

### 12.2 八个 workspace

定义在 `apps/web/src/app/workspaceRegistry.tsx`：

| Workspace | 组件 | 职责 |
| --- | --- | --- |
| 查询工作台 | `features/query-workbench/QueryWorkbench.tsx` | 问题、会话、审批、结果、洞察、反馈 |
| 主动洞察 | `features/alerts/index.tsx` | monitor rule/alert 处理 |
| 数据源 | `features/datasource/DatasourcePanel/` | 创建、编辑、同步、软删除连接 |
| 语义模型 | `features/semantic/SemanticPanel.tsx` | 结构化编辑、版本和治理 |
| 任务中心 | `features/task-center/TaskCenterPanel.tsx` | 后台任务筛选和失败状态 |
| 模型运行时 | `features/local-llm/` | 当前 provider、模型与连通性状态 |
| 权限与审计 | `features/access-control/` | 角色矩阵、安全基线、审计/策略摘要 |
| 训练与交付 | `features/training-ops/TrainingOpsPanel/` | 总览、训练资产、治理、反馈、报告、交付 |

`useAppWorkspaceTabs.tsx` 懒加载各 feature，并按角色隐藏部分 workspace。真正的后端权限仍由 route `require_roles()` 保证，前端隐藏不是安全边界。

### 12.3 Query Workbench

`QueryWorkbench.tsx` 当前 327 行，主要是组合层。重要 owner：

- 输入：`QueryWorkbenchComposeBar.tsx`
- 会话列表：`QueryWorkbenchHistoryRail.tsx`、`useQueryWorkbenchHistoryState.ts`
- canonical state：`stores/queryWorkbenchStore.ts`，Zustand + versioned localStorage
- API/WS 资源：`useQueryWorkbenchSessionResources.ts`
- 用户动作：`useQueryWorkbenchSessionActions.ts`
- 当前会话：`canvas/QueryWorkbenchActiveSessionContent.tsx`
- 审批：`overview/QueryWorkbenchApprovalSection.tsx`
- 数据集/图表：`canvas/QueryWorkbenchCanvasResultsSection.tsx`
- 洞察/反馈：`feedback/QueryWorkbenchFeedbackSection.tsx`
- 执行诊断：`operations/QueryWorkbenchOperationsSection.tsx`

WebSocket：`useQueryWorkbenchSessionResources.ts` 连接 `/{session_id}/events`，最多重连 8 次，指数退避 1s 到 30s，保留最近 50 个事件；事件不是最终状态源，hook 仍会刷新 session detail。

### 12.4 数据源闭环

当前前后端都已实现编辑和删除：

- API：`PUT /api/datasources/{id}`、`DELETE /api/datasources/{id}`。
- client：`apps/web/src/services/api.ts::updateDatasource()`、`archiveDatasource()`。
- UI：`DatasourceInventorySection.tsx` 的编辑/同步/移除；`DatasourcePanel/index.tsx` 的 drawer 和 handlers。
- 删除是 `DatasourceStatus.ARCHIVED` 软删除，不是物理删除。

### 12.5 训练与交付子页面

`TrainingOpsPanel/index.tsx` 统一管理 6 个 section：overview、training、governance、feedback、reports、delivery。`RuntimeFeedbackPanel` 和 `DeliveryCenterPanel` 以 embedded 方式进入同一 workspace。section 使用持久化 state，桌面 Segmented 与移动 Select 共用同一值。

这解决了过去“有些点击在顶层导航更新、有些不更新”的一部分一致性问题，但实现仍跨三个 feature，业务模型并未真正合并。

### 12.6 样式和设计系统真实状态

- AntD theme token 在 `App.tsx`。
- CSS token 在 `styles/tokens.css`。
- 页面同时加载 `styles.css`、`workbench.css`、`foundations.css`、`shell.css`、`features.css`、`responsive.css`。
- `styles.css` 3148 行，`styles/features.css` 1947 行，存在大量全局 selector 和覆盖顺序依赖。
- 全局字体与 AntD `fontFamily` 不完全相同：body 使用 PingFang/Microsoft YaHei/Noto/Source Han，AntD token 优先 Avenir Next。这是有意的字体层级雏形，但仍由两处维护。

前端 feature 边界比早期清晰，Query Workbench 已拆出 state/actions/resources/view；主要剩余风险不是单个大组件，而是全局 CSS 和控制面页面的展示契约复杂度。

### 12.7 前后端契约

```text
FastAPI route/Pydantic
  -> apps/api/scripts/export_openapi.py
  -> packages/contracts/openapi/openapi.json
  -> openapi-typescript
  -> apps/web/src/types/api.gen.ts
  -> apps/web/src/types/api.ts / querySession.ts
  -> services/api.ts
```

`npm run check:types` 会生成临时类型并与当前 `api.gen.ts` diff。前端业务代码不应直接编辑 `api.gen.ts`。

## 13. 持久化、权限与运行基础设施

### 13.1 系统数据库

`apps/api/app/models/db.py` 当前拥有：Datasource、SchemaSnapshot、SemanticModel/Revision、QuerySession、ResultDataset、StateTransition、RepairAttempt、MonitorRule/Run、Alert、AuditLog、BackgroundTask、Feedback、CorrectionRepository。

所有主要业务表带 `tenant_id` mixin。会话访问由 `SessionLifecycleService.ensure_session_access()` 强制租户隔离，business user 还限制为自己的 session。API 有专门的 tenant isolation 测试。

### 13.2 数据源连接

`ExternalDatabaseService` 支持 SQLite/MySQL/PostgreSQL，密码经 `app/core/encryption.py` 加密存储。网络数据库 Engine 有 bounded cache、pre-ping、recycle、pool size/overflow；连接更新时 `DatasourceService` 会使缓存失效。

### 13.3 身份

`app/api/dependencies.py` 支持：

- demo cookie session；
- 开发期 client identity headers；
- trusted proxy headers + HMAC shared secret；
- tenant header。

生产环境只允许 proxy 模式。`require_roles()` 是 route 级 RBAC；语义 `role_policies` 是数据行级 scope，两者职责不同。

### 13.4 事件和任务

- `QueryEventBroker`：Redis pub/sub 可用时支持多实例；不可用时降级进程内 queue。
- `BackgroundTaskService`：任务行持久化，但执行器是进程内 4 线程池。
- 当前没有看到进程重启后自动重新排队 pending/running task 的恢复 worker。
- scheduler 有 Redis/thread lock 策略，入口 `application/monitoring/scheduler.py`。

### 13.5 可观测性

- Request ID middleware。
- structlog 配置。
- Prometheus FastAPI instrumentator，`/metrics` 暴露 RED 指标。
- query pipeline event、state history、repair attempts、audit log 和反馈 trace。

## 14. 常规评测体系

### 14.1 入口和运行方式

`evaluation/runners/run.py::EvaluationRunner` 使用生产 `query_service_registry` 和 FastAPI `TestClient`，不是另写一套假的 Text-to-SQL 实现。单 case 由 `EvaluationCaseExecutor.execute()` 调用真实 query-session API，按数据集要求完成澄清和审批执行。

主要数据集：

- `configs/evaluation/sme_suite.json`：小型 smoke/synthetic。
- `configs/evaluation/demo_enterprise_suite.json`：22 cases。
- `configs/evaluation/demo_enterprise_shadow_holdout.json`：22 cases。
- `configs/evaluation/real_shadow_holdout.json`：真实来源 holdout。
- `configs/evaluation/falcon/`：外部 benchmark 子集。

### 14.2 Runner、metrics、reporting 边界

- runner：case 调度、环境 bootstrap、mode patch、超时、partial snapshot、ablation。
- metrics：slot、SQL result、contract gate、result quality、failure taxonomy、observability。
- reporting：case report、run summary、report writer、readiness/scorecard。

`evaluation/runners/run.py` 仍有 795 行，承担较多总控，但 case execution、semantic setup、session payload、metrics 和 report 已拆出明确 owner。它是大型 coordinator，不是纯脚本集合。

### 14.3 SQL result match

`evaluation/metrics/sql_result_matcher.py` 的优先级：

1. 数据集提供 `expected_result` 时直接比较。
2. 提供 reference SQL 且环境是可执行 SQLite 时，执行参考 SQL 后比较。
3. 否则使用预期 hash/结果策略。

比较器支持列名语义归一、数值容差、顺序策略、精确列集合和 ranking prefix。

### 14.4 Slot-level metric

`evaluation/metrics/slot_level.py::SlotLevelEvaluator.build_match_summary()` 对 metrics、dimensions、time、filters、metric filters 逐 slot 比较。若理解 trace 有最终仲裁值，优先使用 trace decision；否则使用 `StructuredQueryRequest` 观察值。输出 matched/required/rate/mismatched slots。

### 14.5 strict_end_to_end_matched

`evaluation/reporting/case_report.py` 明确把：

```text
strict_end_to_end_matched = case_outcome.contract_end_to_end_matched
```

而 `contract_end_to_end_matched` 来自：

```text
result_end_to_end_matched AND contract_gate_matched
```

普通非澄清 case 的 result match 要求 intent、metrics、dimensions、非 clarification、strategy 和按需 SQL result 全通过；contract gate 再检查所有“被数据集声明为 required”的 dependency、cross-step input、source step graph、wrapper chain、post-node chain、step graph 和 plan segment。plan node/join path 会单独统计，但当前不在 `required_gate_checks` 列表中。

### 14.6 能覆盖与不能覆盖

能覆盖：

- 理解槽位、澄清、规划策略、逻辑计划/多步契约。
- SQL 编译、执行成功、结果等价和修复。
- provider/provenance、trace、结果质量和失败归因。
- holdout 重叠、训练数据和反馈资产治理。

不能充分覆盖：

- 真实长期数据库 schema/数据分布变化。
- 并发、多实例、任务进程崩溃恢复和长期负载。
- 前端完整用户旅程、可访问性和所有 viewport 视觉回归。
- 洞察对业务决策的真实有用性。
- 远程 LLM provider 的稳定性与成本，除非显式运行 API suite。

判断：evaluation 已经是能力评测体系，而不是测试脚本集合；但 release scorecard 把大量离线资产状态组装成产品控制面，复杂度和同源偏差需要持续警惕。

## 15. 当前未提交的 DiagBench

### 15.1 结构

- public/secret 场景隔离：`evaluation/diagbench/scenario_loader.py`。
- 查询预算工具：`application/investigation/query_tool.py`，`SqlIRCompiler -> SQLSafetyService -> executor`，默认 12 queries/500 rows。
- playbooks：毛利、退款、库存三类，`application/investigation/playbooks.py`。
- observer：median baseline trend/segment shift，`domain/investigation/observation_policy.py`。
- Evidence-Gate：claim 必须引用存在且 finding 非空的 evidence。
- reference runner：`evaluation/diagbench/run_diagbench.py`。
- 远程 LLM baseline：`evaluation/diagbench/run_baseline.py`。
- scorer：诊断正确率、证据完整率、幻觉率、查询数。

### 15.2 当前证据

本轮以 `/tmp` 为输出运行 reference：4 scenarios，diagnosis `1.0`，evidence `1.0`，hallucination `0.0`，avg queries `4.25`。26 个 investigation/diagbench 定向测试通过。

### 15.3 不应过度解读

- 4 个场景和 playbook 同仓、同期演化，成绩不能代表一般化能力。
- evidence completeness 是关键词匹配，不是数值或 SQL 回放验证。
- hallucination rate 只检查 claim 是否引用非空 finding。baseline report 的 `EvidenceRecord.sql` 是空字符串，但仍可得到 0 hallucination；所以当前指标不能证明“机器可回放证据链”。
- baseline 旧报告缺少 source revision/provider/model 等完整可复现元数据。
- reference runner 是固定 playbook 和确定性观测，不是规划/反思型 agent。

## 16. 测试与治理体系

### 16.1 测试层级

- API contract/tenant/RBAC：`apps/api/tests/unit/api/`。
- application use case：`tests/unit/application/`。
- domain 规则：`tests/unit/domain/`，SQL/understanding/planning 最密集。
- infrastructure：DB、LLM、event、migration。
- query runtime/integration：`tests/unit/query_runtime`、`tests/unit/integration`。
- external DB integration：`tests/integration/test_external_database_integration.py`。
- evaluation/modeling/tools/scripts：验证离线能力和治理入口。
- 前端组件/feature/hook/service/contract：`apps/web/src/**/*.test.*`。
- Playwright：当前只有 `app-shell-responsive.spec.ts` 和 chart harness/spec，未覆盖全部页面流程。

### 16.2 `check_repository_structure.py`

它不只是目录白名单。当前模块化守卫覆盖：

- root/required files/generated artifact；
- backend layer imports、route/use-case/provider 边界；
- schema owner、service facade、query owner；
- SQL generator/compiler/repair/callback 边界；
- frontend feature/API/generated type 边界；
- evaluation runner/report/layout/current naming；
- 测试目录布局和退役路径回流。

### 16.3 `check_test_governance.py`

它要求后端测试有中文、包含“覆盖”的用途 docstring，禁止 xfail，skip 只允许环境/平台不可用，限制大型测试文件必须说明职责和不覆盖范围；前端和 dev/verification scripts 也有对应用途/命名规则。

### 16.4 当前价值和风险

价值：边界守卫已经把大量架构约定变成可执行规则，OpenAPI 同步和高密度核心链测试对回归有真实价值。

风险：

- 本地 `batch0-verify` 包含结构和治理守卫，但 `.github/workflows/verify.yml` 当前没有执行这两个脚本，也没有执行 `full_verify.py`。
- CI 后端 unit 有 `--cov-fail-under=80`，本地 `make api-test` 没有 coverage gate。
- Windows + Docker Desktop 已真实覆盖 MySQL/PostgreSQL external DB integration；剩余 1 个 skip 是既有环境/平台条件，不再是两个外部数据库用例。
- 前端 210 个测试主要是 jsdom 组件/逻辑测试，不能替代逐页浏览器视觉和交互验收。
- 测试数量大但控制面 builder 的组合爆炸仍可能出现“字段存在、产品含义错误”的问题。

## 17. 当前验证状态

### 17.1 本轮当前工作区验证（2026-08-09）

```text
pwsh -File tools/dev/verify_windows.ps1
  repository structure: OK
  test governance: OK
  ruff: OK
  mypy: 352 source files, 0 issues
  OpenAPI export --check: OK
  Python syntax: OK
  pytest: 1808 passed, 1 skipped
  frontend eslint: OK
  frontend OpenAPI type sync: OK
  Vitest: 54 files, 210 tests passed
  production build: OK

focused investigation/diagbench tests: 26 passed
deterministic DiagBench reference: 4/4, 1.0 / 1.0 / 0.0 / 4.25 queries

Docker Desktop real stack:
  postgres / redis / mysql-demo / backend-app / frontend-web: healthy
  backend /health: HTTP 200
  frontend /: HTTP 200
  frontend proxy /api/datasources: HTTP 200
  demo bootstrap: analytics 26 tables, 9 metrics, 9 dimensions; raw 9 tables
```

未运行：

- 真实远程 LLM API；
- 本地模型；
- Playwright 全页面巡检；
- `make full-verify` 产物刷新。

本轮结束时 Docker 五服务保持运行；80、8000、5432、6379、3306 对应服务均健康。该状态是本地验收事实，不代表部署环境长期可用性。

### 17.2 旧 full-verify 快照

`evaluation/reports/full-verify-latest.json`：

- generated at `2026-07-19T02:24:38Z`
- source revision `542bff63...`
- 34 个 system step 全部 `ok=true`
- overall `status=attention`、`ok=false`
- blocker 是 release scorecard 缺 10 条 model-backed feedback，且当时 backend 是 heuristic

它可以证明 HEAD 当时的无模型系统链验证通过，不能证明当前 API key 可用，也不能覆盖未提交 DiagBench。

## 18. 架构诊断

### 18.1 强项

- 查询主线清晰：analysis 与 execution 两个 orchestrator 形成真实审批边界。
- IR 清晰：StructuredRequest、QueryPlan/LogicalPlan、SqlDraft 都有正式 Pydantic 契约。
- SQL 不是单点 LLM 黑箱：规则编译、LLM fallback、安全和 repair owner 可辨认。
- 语义层真正横跨理解、grounding、规划、安全、权限和展示，不是 prompt 附件。
- 图表与洞察独立，洞察有 evidence policy 和无模型 fallback。
- 反馈携带可信观测证据并回流理解阶段。
- OpenAPI 是可执行契约，前端类型生成和结构守卫有效。
- 评测能跑真实 API pipeline，并有 slot/result/contract 多层指标。

### 18.2 主要问题

1. `GroundedContext` 仍是关键弱类型字典，字段契约靠调用方约定。
2. `SessionLifecycleService` 记录状态但不验证合法迁移图。
3. semantic join relations 已可消费，却未进入保存校验和 revision diff。
4. SQLSafety 的 parse-fallback 是 regex，安全精度低于 AST 主路径。
5. 外部 DB 只读主要依赖 SQL safety + readonly credential，没有统一数据库事务只读强制。
6. 后台任务是进程内线程池；任务行持久化不等于任务执行耐久。
7. delivery/training builders 和 operation schemas 体量过大，控制面展示语义高度耦合。
8. 全局 CSS 超过 5000 行，样式 owner 和覆盖顺序仍是前端长期风险。
9. evaluation runner 仍是大型 coordinator，release/readiness 报告链很复杂。
10. DiagBench 当前指标无法验证 SQL 可回放性，且尚未集成产品主链。

### 18.3 平台化与 demo 拼接边界

平台化潜力：语义模型修订、IR/LogicalPlan、compiler contract、SQL safety、session evidence、evaluation/feedback/training asset pipeline。

仍偏 demo/单进程：默认身份 fallback、进程内后台 worker、容器内 demo credentials、只有两个 migration、有限 Playwright、控制面直接读取本地生成报告、DiagBench 4 个同源场景。

## 19. 最核心的 10 个文件

1. `apps/api/app/api/routes/query_sessions.py`：HTTP 查询生命周期。
2. `apps/api/app/application/query/session_commands.py`：查询事务命令 owner。
3. `apps/api/app/application/query/analysis_orchestrator.py`：审批前主链。
4. `apps/api/app/application/query/execution_orchestrator.py`：审批后主链。
5. `apps/api/app/application/understanding/service.py`：中文理解与候选仲裁。
6. `apps/api/app/application/planning/service.py`：grounding facade、规则/LLM 规划和风险。
7. `apps/api/app/application/sql/generator_service.py`：SQL 生成总 owner。
8. `apps/api/app/security/sql_safety_service.py`：执行前安全硬门。
9. `apps/api/app/models/query_contracts.py`：核心 IR。
10. `apps/web/src/features/query-workbench/QueryWorkbench.tsx`：前端查询产品入口。

同等重要但因名额未列入：`models/semantic_schemas.py`、`application/semantic/service.py`、`application/execution/service.py`、`query/post_execution.py`、`evaluation/runners/run.py`。

## 20. 最核心的 10 个类/函数

1. `QuerySessionCommandService.create_session()`
2. `QueryAnalysisOrchestrator.run_analysis()`
3. `UnderstandingService.analyze()`
4. `GroundingService.ground_schema()`
5. `PlanningService.build_query_plan_async()`
6. `SQLGeneratorService.generate_async()`
7. `SQLRepairService.stabilize_before_approval()` / `attempt_repair()`
8. `QueryExecutionOrchestrator.execute_prepared_session()`
9. `ExecutionService.execute()`
10. `QueryResultPostProcessor.post_process_results()`

## 21. 新开发者学习和修改路径

### 21.1 必须掌握

按顺序读：

1. `apps/api/app/api/routes/query_sessions.py`
2. `apps/api/app/application/query/session_commands.py`
3. `apps/api/app/application/query/analysis_orchestrator.py`
4. `apps/api/app/application/query/execution_orchestrator.py`
5. `apps/api/app/models/query_contracts.py`
6. `apps/api/app/models/semantic_schemas.py`
7. `apps/api/app/security/sql_safety_service.py`
8. `apps/web/src/features/query-workbench/QueryWorkbench.tsx`
9. `apps/web/src/services/api.ts` 和 `apps/web/src/types/api.ts`
10. `evaluation/runners/run.py`、`metrics/case_outcome.py`、`reporting/case_report.py`

### 21.2 适合新手上手

- 独立 display label/formatter 和已有明确测试的前端展示逻辑。
- 单一 semantic validation rule，并补对应 service/API test。
- 单一 chart recommendation/evidence policy rule。
- evaluation metric/report 的窄字段，先确认口径 owner。
- API client/生成类型之外的页面 loading/empty/error 状态。

### 21.3 不建议新手直接修改

- `domain/sql/logical_*`、multi-source compiler、repair runtime loop。
- Understanding arbitration/trace 全链。
- `application/query/composition.py` 和 registry。
- `delivery_center/builder.py`、`training_ops/builder.py`、`operation_schemas.py`。
- `evaluation/runners/run.py` 和 release scorecard/readiness 资产链。
- `styles.css`/`features.css` 的全局规则，除非先做浏览器回归矩阵。
- migrations、tenant/auth、SQLSafetyService。

## 22. 常见开发变更的真实路径

### 新增/修改 API 字段

```text
Pydantic schema/route
-> export OpenAPI
-> packages/contracts/openapi/openapi.json
-> npm run gen:types
-> frontend wrapper/type/service
-> API contract test + frontend contract test
```

### 新增语义指标/维度能力

```text
semantic_schemas.py
-> SemanticService validation/diff
-> understanding signal resolver
-> grounding
-> planning/compiler
-> SQL safety whitelist
-> demo config + semantic tests + query/evaluation case
```

### 修改 SQL 行为

先确定 owner 是 logical compiler、multi-source compiler、template fallback、LLM fallback、repair 还是 safety。不要在 `SQLGeneratorService` 里直接堆特例，也不要在 route 修 SQL。至少验证 domain SQL test、application SQL test、query integration 和对应 evaluation contract/result case。

### 新增前端 workspace

```text
workspaceRegistry.tsx
-> useAppWorkspaceTabs.tsx lazy component/role visibility
-> workspaceNavigation.ts merged/legacy target if needed
-> feature API service
-> responsive shell/navigation tests
```

### 新增评测 case

明确是公开 suite、shadow holdout 还是 DiagBench secret ground truth；运行 overlap audit；为 slot/result/contract 设置显式 expected，不要仅用“最终 completed”判成功。

## 23. 文档与源码对照

### 一致且有价值

- `README.md` 的 monorepo 总体目录和 `make batch0-verify` 与源码一致，但非常简略。
- `docs/architecture/architecture.md` 的后端分层、查询链和当前 investigation 目录与工作区源码一致；其中 investigation 条目本身属于未提交工作区。
- `apps/api/API.md`、OpenAPI 和前端生成类型比叙述文档更接近正式接口事实。

### 不完整或过时

- `docs/operations/startup.md` 已在 Windows 接管中补齐 Docker Compose、demo bootstrap、Windows 统一门禁和 fallback 边界；后续以该文档作为本地运行入口。
- `tools/dev/start_local_services.sh` 输出不存在的 Make target。
- `docs/evaluation/insightsql-repositioning-blueprint.md` 是未提交战略规划。它的执行状态有内部不一致：前文写 baseline/校准已完成，后续 checklist 仍是未完成；写 20 个新增测试和 1801 全测，而当前工作区实际是 26 个定向测试、Windows 全测 1808 passed/1 skipped。
- 蓝图将“参考 agent”“Evidence-Gated 机制”描述为长期核心，但当前代码只实现确定性 playbook + finding 引用门禁，尚未形成产品集成和可回放证据强校验。
- `docs/learn` 是学习/过程材料，不应作为接手基线。

### 尚停留在规划

- 12/60 场景扩展和真实数据轨。
- Planner/Observer/Critic/Reporter 的模型 agent 循环。
- 告警自动调查和晨报。
- MCP 数据网关。
- 双路径 SQL 交叉验证和独立 verifier。
- 独立公开复现协议与跨系统盲测。

## 24. 新 AI 窗口启动清单

任何新窗口不要直接相信本文件的 Git 状态和测试数字，先重新执行：

```powershell
Get-Location
git status --short --branch
git log -5 --oneline
Get-ChildItem apps/api/app -Directory -Depth 1
Get-ChildItem apps/web/src -Directory -Depth 1
Get-ChildItem apps/api/app/api -Recurse -File | Select-String 'include_router|@router'
```

然后按任务选择：

```powershell
# 后端窄改动
uv run --project apps/api pytest -q <target tests>

# 前端窄改动
Set-Location apps/web
npm test -- --run <target test>
Set-Location ../..

# 阶段合并前
pwsh -File tools/dev/verify_windows.ps1
```

接手纪律：

1. 当前工作区已有用户变更，先读 diff，不得回退。
2. 不读取或输出 `.env` 的 secret 值。
3. 不把 `modeling/reports/*latest*` 或 `evaluation/reports/*latest*` 自动当成当前提交证据；先检查 generated time/source revision。
4. 不用 README/plan/learn 替代源码追踪。
5. 不触发远程 LLM、训练或容器重建，除非当前任务明确需要。
6. 修改核心链时，从 route/use case 追到 domain/infrastructure，再选最窄的 owner。
7. 验证按风险分层；不要用反复全测替代源码判断。

## 25. 当前交付判断

已提交 Text-to-SQL 产品主链具备较完整的工程闭环，并在当前工作区通过无外部模型的统一验证。它可以作为开发、演示和进一步产品化的可靠基线。

但“彻底收尾、可直接宣称生产交付”仍不成立，原因有明确证据：

- 当前工作区有未提交功能线；
- 真实远程 LLM/API 与本地模型本轮未验证；容器数据库与代理链路已在 Windows + Docker Desktop 验证；
- 旧 release scorecard 仍有 model-backed feedback blocker；
- background worker、migration、前端 E2E 和多实例恢复仍有生产边界；
- DiagBench 是阶段成果，不是已集成产品能力。

下一阶段首先要决定并固化一个事实：项目是继续以可信问数平台为主产品，还是把 DiagBench/调查智能体升级为新的主线。当前源码同时存在两条线，但只有前者完成了产品集成。
