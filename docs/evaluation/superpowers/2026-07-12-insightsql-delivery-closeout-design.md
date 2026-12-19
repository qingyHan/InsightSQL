# InsightSQL Delivery Closeout Design

## Goal

彻底收尾 InsightSQL，使当前工作区在不依赖本地模型的前提下达到可交付标准。所有模型驱动验证只使用统一远程 API；所有容器流程优先使用 Podman 且不要求 Docker；最终以完整验证证据和 `release-scorecard ready=true` 作为完成条件。

## Current Evidence

- 当前分支为 `master`，基线提交为 `591c997 feat: converge release scorecard blockers end-to-end`。
- 当前工作区有 172 个未提交变更。这些变更视为现有治理成果，不允许批量回退、覆盖或重新生成后无差别替换。
- 统一远程 API 已解析为 SiliconFlow：`https://api.siliconflow.cn/v1`，模型为 `deepseek-ai/DeepSeek-V4-Pro`。
- `/models` 与初始 `/chat/completions` 探针曾返回 HTTP 200；执行阶段供应商随后返回 `403 / 30001` 额度错误，必须以最新预检为准。
- 项目离线训练资产已就绪：combined train/valid/test 为 134/16/18，combined record count 为 69。
- 当前 release scorecard 仍有 5 个 blocker：真实 holdout 目标 40 条、当前 5 条；model-backed runtime feedback 目标 10 条、当前 0 条；历史 model-backed preflight 证据仍是失败状态。
- Podman 5.8.2 已安装，`podman-machine-default` 已创建但当前未运行。
- `Makefile`、`tools/dev/full_verify.py`、`tools/dev/validate_docker_stack.py` 和本地启动脚本仍直接依赖 Docker 命令。

## Non-Negotiable Constraints

1. 不启动、不探测、不测试任何本地模型。
2. 模型调用仅使用 `INSIGHTSQL_LLM_BACKEND=api` 和统一 `INSIGHTSQL_API_*` 配置。
3. 不在报告、日志、归档、测试输出或前端契约中暴露 API key。
4. 不把 heuristic/fallback 会话伪装成 model-backed 会话。
5. 不复制 synthetic、demo 或 regression 数据冒充真实 holdout。
6. 真实派生 holdout 必须具有 completed query session 或已审核候选的可追溯来源。
7. 容器验证必须可在只有 Podman、没有 Docker 的环境运行。
8. 不回退或覆盖无法确认归属的现有工作区变更。
9. 完成声明必须由当前生成的验证产物证明，不能引用旧报告或仅凭单项测试推断。

## Delivery Acceptance Criteria

### Runtime and Model Evidence

- 统一远程 API profile 配置完整，model-backed preflight 为 ready。
- 至少 10 条 runtime feedback 来自真实 model-backed 查询会话。
- model-backed feedback 的 trace、semantic context、SQL provenance、safety decision 和 repair evidence 满足现有 trusted observability gate。
- runtime feedback preference/revision/supervised mix 产物通过质量隔离和契约验证。

### Holdout Evidence

- real holdout 至少包含 40 条去重后的唯一问题。
- 每条问题均来自真实 model-backed completed session，或具有明确 provenance 的真实派生问题。
- 当前审核池无 pending、无 invalid approved、无未归档孤立审核、无上下文残缺候选。
- real holdout evaluation 可执行，报告中 performance 和 execution evidence 均可用。

### Engineering Evidence

- 后端 lint、type、compile、unit/integration tests 通过。
- 前端 lint、types、unit tests、build 通过。
- OpenAPI 重新导出后与前端生成类型一致。
- repository structure、test governance、artifact hygiene、secret hygiene、report reference hygiene 全部通过。
- SQL safety、semantic configuration、evaluation contracts、delivery center 和 training ops 的关键测试通过。

### Container Evidence

- Podman machine 可用。
- Compose 栈可通过 Podman 启动 PostgreSQL、Redis、MySQL demo、API 和 Web。
- 健康检查、数据库迁移、Demo 数据初始化和前后端联调通过。
- 容器验证脚本保留可诊断日志，并在失败后清理本轮启动的资源。
- Docker 可以作为兼容选项保留，但交付流程不得要求 Docker 存在。

### Release Evidence

- `full_verify` 所有系统步骤完成且无失败步骤。
- `release-scorecard ready=true`，blocker count 为 0。
- project readiness、training ops、delivery center 与 release scorecard 使用同一批新鲜产物，关键统计口径一致。
- 交付说明包含启动命令、环境变量、Podman 命令、验证命令、已知限制和回滚边界。

## Architecture and Workstreams

### 1. Worktree Baseline and Change Ownership

首先记录当前分支、提交、未提交文件集合和生成产物状态。后续修改只触及当前交付目标涉及的文件；每次修改前检查文件现有 diff，避免覆盖已有工作。验证生成的产物与人工源码修改分开审计，避免把临时报告噪音混入最终交付。

### 2. Container Runtime Abstraction

在开发工具层建立单一的 container runtime resolver。解析顺序为显式 `INSIGHTSQL_CONTAINER_RUNTIME`、Podman、Docker；交付默认选择 Podman。resolver 负责返回 runtime executable、compose invocation 和诊断信息。

`tools/dev/validate_docker_stack.py` 应演进为运行时无关的 stack validator，文件名可在兼容期保留，但用户输出和内部结构使用 container/compose 术语。`full_verify.py`、Makefile 和 shell/PowerShell 启动脚本调用同一解析规则，避免各自探测 Docker。

Podman 在 macOS 上通过 `podman machine` 提供 Linux VM。验证流程只在需要容器联调时启动 machine，并记录是否由本轮启动；清理时不停止用户原本已运行的 machine。

### 3. Remote Model Collection

模型采集分为 preflight、session collection 和 feedback collection 三步：

1. 用最小 chat completion 验证远程 API、模型权限和响应契约。
2. 通过真实 QuerySession API 运行一组覆盖指标、维度、时间、过滤、排序、排名、下钻和多源规划的独立业务问题。
3. 对完成会话提交真实 feedback，确保 provider/model/runtime backend trace 能证明 model-backed 来源。

问题集合必须依据当前 semantic configuration 和可执行数据源设计。不能通过重复改写同一问题达到数量目标；去重规则与 holdout builder 保持一致。单个问题失败时记录失败阶段和证据，修复后只重跑相关小组；最终验收前仍需完整重跑规定门禁。

### 4. Runtime Feedback and Holdout Closure

runtime feedback 采集必须通过现有查询与反馈 API 完成，不直接伪造导出 JSONL。采集完成后从系统库刷新 session、feedback、preference 和 revision 资产，再构建 runtime feedback dashboard、gap report 和 training pack。

real holdout 候选由模型驱动 session exports 和合法 derived candidates 合并生成。候选必须经过问题去重、隐式上下文检查、隐私检查、SQL/语义检查和证据检查。审核结果进入 current review pool 后再物化真实 shadow holdout；历史孤立审核只能归档，不能计入当前候选数量。

如果 10 条反馈任务不足以让真实 holdout 达到 40 条，则继续运行独立业务问题直到 model-backed 唯一问题池达到目标。反馈数量和 holdout 数量是两个独立门禁，不能互相替代。

### 5. Contract and Quality Convergence

后端、前端和治理产物按风险分层验证：

1. 先运行受影响模块的单元测试和静态检查。
2. 再运行 API 契约、OpenAPI 导出、前端类型生成和前端测试。
3. 然后运行 repository structure、test governance、artifact hygiene、secret hygiene 和报告一致性门禁。
4. 最后运行真实 evaluation suites、Podman 容器联调和 full verify。

OpenAPI JSON 是前后端数据契约的权威产物。后端 schema 变化后必须重新导出，前端生成类型必须基于同一份 JSON，contract test 必须证明没有手写类型漂移。

### 6. Governance Asset Refresh

治理刷新必须使用同一轮最新输入，顺序为 runtime feedback exports、feedback reports、training pack、combined exports、training readiness、holdout reports、project readiness、release scorecard、training ops 和 delivery center。报告 metadata 必须记录相同 source revision 和可解释的生成时间。

历史失败 preflight 只能作为历史证据保留，不能覆盖当前成功的远程 API 状态。刷新时禁止重新引入 API key、绝对临时路径、pytest 临时目录、个人目录或内部 raw field 名称。

### 7. Error Handling and Recovery

- 远程 API 401/403：停止模型采集，记录脱敏状态码和供应商错误，保留已完成 session，不重复提交反馈。
- 查询失败：按 trace 的首个失败阶段定位 understanding、planning、SQL generation、safety、execution、visualization 或 insight，不把失败会话计入 approved holdout。
- Podman 启动失败：输出 machine、compose ps、healthcheck 和容器日志；只清理由本轮创建的容器和 volume。
- 数据审核失败：候选保持 pending 或 excluded，不自动改为 approved。
- 验证失败：先运行最小相关测试组定位；修复后重新运行该组，最终再运行完整门禁。

### 8. Delivery Handoff

最终交付包含当前源码、可复现配置模板、Podman 启停与验证命令、远程 API 配置说明、最新治理报告、release scorecard、full verify 报告和剩余风险说明。交付文档不得包含密钥、用户本机绝对路径或无法从仓库重建的隐式步骤。

提交前按文件 ownership 审核 172 个既有变更与本轮变更。生成产物只保留交付所需的稳定文件；临时数据库、缓存、日志和测试目录不得进入提交。

## Authoritative Source Owners

### Container and Verification

- `Makefile`：开发者入口、全量验证和容器启停命令。
- `tools/dev/full_verify.py`：完整验证计划、容器步骤编排、报告和最终 release gate。
- `tools/dev/validate_docker_stack.py`：当前 Compose 栈验证实现，是 Podman 运行时抽象的主要迁移 owner。
- `tools/dev/start_local_stack.sh`：Unix 本地基础设施启动与提示。
- `tools/dev/start_local_stack.ps1`：PowerShell 本地基础设施启动与提示。
- `infra/docker/docker-compose.yml`：PostgreSQL、Redis、MySQL demo、API 与 Web 的 Compose 拓扑。
- `apps/api/tests/unit/tools/test_full_verify.py`：full verify 与容器步骤治理契约。
- `tools/ci/test_governance_scripts.py`：开发脚本结构和命令边界守卫。

### Remote API and Model Collection

- `apps/api/app/core/config.py`：统一 `INSIGHTSQL_API_*` profile 与 backend 解析。
- `apps/api/app/infrastructure/llm/provider.py`：远程 chat completion 请求实现。
- `apps/api/scripts/run_llm_api_suite_parallel.py`：远程 LLM API 评测入口。
- `evaluation/runners/runtime_bootstrap.py`：`INSIGHTSQL_EVAL_LLM_BACKEND` 到运行时 backend 的映射。
- `tools/dev/run_runtime_feedback_smoke.py`：真实 QuerySession 与 feedback 采集；支持 `--require-model-backed`、`--session-only` 和 `--refresh-assets`。
- `apps/api/tests/unit/tools/test_runtime_feedback_smoke.py`：采集脚本的模型来源、写入和刷新契约。

### Feedback and Holdout

- `evaluation/feedback/refresh_runtime_feedback_assets.py`：从系统库刷新反馈导出和治理产物。
- `evaluation/feedback/runtime_feedback_gap_report.py`：feedback 数量、provider mix、质量和可信观测缺口。
- `evaluation/workflows/refresh_training_ops_assets.py`：feedback、training、holdout、readiness 和 release 资产总编排。
- `evaluation/training/session_training_export.py`：completed QuerySession 导出。
- `evaluation/holdout/build_real_holdout_candidates.py`：模型驱动 session 与真实派生候选合并、去重和来源分类。
- `evaluation/holdout/sync_real_holdout_review.py`：候选池与历史审核同步。
- `evaluation/holdout/rebuild_real_holdout_review_pool.py`：当前审核池重建。
- `evaluation/holdout/validate_holdout_reviews.py`：批准状态和审核完整性验证。
- `evaluation/holdout/holdout_gap_report.py`：40 条真实唯一问题门禁与采集计划。
- `configs/evaluation/real_holdout_derived_candidates.json`：具有真实 provenance 的派生问题入口。

### Contracts, Reports, and Delivery

- `apps/api/scripts/export_openapi.py`：OpenAPI 权威契约导出。
- `packages/contracts/openapi/openapi.json`：前后端共享 OpenAPI 产物。
- `apps/web/src/types/api.gen.ts`：由 OpenAPI 生成的前端类型。
- `apps/web/src/types/api.contract.test.ts`：生成类型与手写适配层契约检查。
- `evaluation/reporting/project_readiness_report.py`：项目就绪汇总。
- `evaluation/reporting/release_scorecard.py`：最终发布门禁 owner。
- `apps/api/app/application/training_ops/builder.py`：训练运营展示和行动建议。
- `apps/api/app/application/delivery_center/builder.py`：交付摘要、handoff 和归档脱敏。
- `apps/api/app/api/routes/delivery_center.py`：交付中心 API。
- `modeling/reports/release-scorecard-latest.json`：最终机器可读发布结论。
- `evaluation/reports/full-verify-latest.json`：完整验证证据。

## Completion Criteria

只有当前状态证据同时证明以下条件，项目才算可交付：

- 统一远程 API preflight 成功。
- 全程未使用或测试本地模型。
- model-backed runtime feedback 至少 10 条。
- real holdout 至少有 40 条已批准、唯一且可独立理解的问题。
- holdout、反馈质量、可信观测和 provider mix 门禁通过。
- 后端、前端、OpenAPI/类型、结构、治理和产物检查通过。
- 在没有 Docker 的情况下，Podman 容器栈验证通过。
- full verify 没有失败的系统步骤。
- `release-scorecard-latest.json` 为 `ready: true` 且 blocker count 为 0。
- project readiness、training ops、delivery center 和人类可读报告与 release scorecard 一致。
- 所有交付命令和证据都能从仓库复现，不依赖未记录的本地状态。

## Execution Order

1. 新增并验证 Podman 容器运行时边界。
2. 对运行时边界执行不涉及模型的定向检查。
3. 通过 Podman 只启动本轮需要的基础设施。
4. 通过远程 API preflight，采集 model-backed session 和 feedback。
5. 补齐、审核并评测真实 holdout。
6. 刷新 feedback、training、governance、readiness 和 release 产物。
7. 重新生成并验证 OpenAPI 与前端类型契约。
8. 执行分层后端、前端和治理验证。
9. 执行 Podman 容器栈与远程端到端验证。
10. 执行最终 full verify，并逐项审计完成条件。
11. 生成交付说明并审核提交边界。
