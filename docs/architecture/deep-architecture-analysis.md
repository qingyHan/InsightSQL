# InsightSQL 深度架构分析报告

> 本文档基于源码级分析，覆盖架构设计意图、核心流程、语义层机制、安全模型、前后端协作和三条产品线边界。
> 所有结论均可回溯到具体文件。

---

## 📐 第一部分：架构设计意图与深层权衡

### 1.1 为什么是四层架构？—— 可测试性与边界守护

```
HTTP Route (api/)
  ↓
Application Use Case (application/)      ← 编排、事务、跨域协作
  ↓
Domain Policy / Compiler (domain/)       ← 纯规则，零基础设施依赖
  ↓
Infrastructure Adapter (infrastructure/) ← DB/LLM/Redis/文件
```

**设计意图**：

1. **Domain 层的"纯净化"**：domain 层不认识 DB session、HTTP exception、LLM provider。这使得核心业务规则可以在**完全隔离的环境**中单元测试，不需要 mock 数据库或网络。

2. **Application 层的"编排权"**：application 层拥有事务边界和跨领域协作权。它不是简单的门面，而是真正拥有业务编排逻辑的地方。

3. **自动化的边界守护**：`tools/ci/check_repository_structure.py` 不只是目录白名单，它检查：
   - domain 不得 import provider/DB session/HTTP exception
   - infrastructure 不得反向依赖 application
   - route 不得穿透 service 内部对象树
   - 禁止 `__getattr__` 泛化转发制造假解耦

**关键权衡**：
- ✅ 优势：测试友好、职责清晰、易于重构
- ⚠️ 代价：Application 层成为"上帝层"，需要注入大量依赖（如 `QueryExecutionOrchestrator` 注入 17 个服务）

---

### 1.2 IR 三级链的设计哲学 —— 可检查性 > 简洁性

```
StructuredQueryRequest (意图层)
    ↓
QueryPlan / LogicalPlan (策略层)
    ↓
SqlDraft (执行层)
```

**为什么是三级而不是二级？**

| 层级 | 职责 | 为什么独立 |
|------|------|-----------|
| **StructuredQueryRequest** | 用户意图的标准化工整 | 不涉及 SQL，只涉及业务语义 |
| **QueryPlan/LogicalPlan** | 执行策略：步骤分解、依赖、操作符 | 不涉及 SQL 语法，只涉及"怎么查" |
| **SqlDraft** | 实际可执行的 SQL + bind params + 风险标记 | 只涉及 SQL 语法和执行细节 |

**关键设计意图**：

1. **可检查性**：每层都可以独立验证
   - Understanding 阶段验证 `StructuredQueryRequest` 的 slot 匹配
   - Planning 阶段验证 `LogicalPlan` 的节点类型、Join 路径、依赖契约
   - SQL 生成阶段验证 `SqlDraft` 的字段白名单、bind params

2. **可审计性**：每层都有 trace/evidence
   ```python
   # PipelineStageEvent 包含：
   - input_summary: 该阶段的输入
   - output_summary: 该阶段的输出
   - evidence_refs: 证据引用
   - risk_flags: 风险标记
   - guard_flags: 守卫标记
   - repair_hints: 修复提示
   ```

3. **LLM 降级路径**：LLM 只产出候选，规则层验证和修正
   - Understanding: 启发式投影 → LLM 候选 → 仲裁
   - Planning: 规则计划 → LLM 计划候选 → 验证 → 回退规则计划
   - SQL: 规则编译器 → LLM fallback（仅在策略允许时）

---

### 1.3 编译器链的设计 —— 确定性优先，LLM 是增强

```python
class SQLGeneratorService:
    def generate(self, request, plan, grounded_context, semantic, row_limit):
        # 1. 逻辑计划编译器（规则优先）
        draft = self.logical_plan_draft_compiler.compile_draft(...)
        if draft:
            return draft

        # 2. 多源指标编译器（专门处理多指标聚合）
        draft = self.multi_source_sql_compiler.compile_draft(...)
        if draft:
            return draft

        # 3. 模板编译器（兜底）
        draft = self.template_draft_compiler.compile_draft(...)
        return draft

    async def generate_async(self, ...):
        # 4. LLM fallback（仅在异步入口、策略允许时）
        baseline_draft = self.generate(...)
        return await self.llm_fallback_generator.generate_if_enabled(
            baseline_draft=baseline_draft,
            ...
        )
```

**设计意图**：

1. **规则始终可用**：即使 LLM 不可用，系统仍能生成 SQL
2. **复杂度分层**：
   - `SQLLogicalPlanDraftCompiler`：处理复杂的逻辑计划（多步分解、下钻、对比）
   - `MultiSourceSQLCompiler`：专门处理多来源指标的确定性 SQL 组合（55KB 的巨型编译器）
   - `SQLTemplateDraftCompiler`：兜底模板
3. **LLM 只覆盖 baseline**：LLM fallback 只在策略允许、异步入口、非 heuristic backend 时尝试

**关键权衡**：
- ✅ 优势：系统可用性高，不依赖 LLM
- ⚠️ 代价：SQL 领域层有 50+ 文件，编译器逻辑极其复杂

---

### 1.4 语义层的平台化设计 —— 不是配置，是业务字典

```python
class SemanticConfig:
    metrics: list[SemanticMetricDefinition]           # 指标定义
    dimensions: list[SemanticDimensionDefinition]     # 维度定义
    business_terms: list[BusinessTermDefinition]      # 业务术语
    time_rules: list[TimeRuleDefinition]              # 时间规则
    sensitive_fields: list[SensitiveFieldDefinition]  # 敏感字段
    drilldown_rules: list[DrilldownRuleDefinition]    # 下钻规则
    role_policies: list[RolePolicyDefinition]         # 角色策略
    join_relations: list[JoinRelationDefinition]      # Join 关系
    default_entity_table: str                         # 默认主表
```

**横跨 6 个阶段的消费**：

```
[1] Understanding
    ↓ semantic_signal_resolver.py
    - 同义词匹配、业务术语解析、时间规则解析

[2] Grounding
    ↓ grounding_service.py
    - 候选表选择、字段匹配、Join 路径构建

[3] Planning
    ↓ planning_service.py + join_path_policy.py
    - 逻辑计划构建、操作符选择

[4] SQL Compilation
    ↓ 30+ compiler 文件
    - 字段白名单、表别名、时间窗口

[5] SQL Safety
    ↓ sql_safety_service.py
    - 敏感字段 deny/mask

[6] Results
    ↓ result_service.py
    - 脱敏展示
```

**设计意图**：

1. **单一事实源**：所有业务规则（指标口径、同义词、敏感字段、角色范围）集中在语义层，不分散在 prompt、SQL、前端

2. **可治理**：
   - 版本管理：`SemanticModelRevision` 追加不可变修订
   - Diff 支持：`SemanticConfigDiffRead` 统计 added/removed/updated
   - 回滚：可以通过 revision 回滚

3. **可扩展**：
   - 支持指标 expression（SQL 表达式）
   - 支持 Join relations（表间关系）
   - 支持 Role policies（行级权限）

**关键权衡**：
- ✅ 优势：业务规则集中管理，可审计、可版本化
- ⚠️ 代价：语义层成为系统复杂度集中点，修改需要横跨 6 个阶段验证

---

### 1.5 安全模型的设计 —— 纵深防御

**五层安全边界**：

```python
class SQLSafetyService:
    def validate(self, sql, semantic, grounded_context):
        # Layer 1: 黑名单
        banned_patterns = [r"\bINSERT\b", r"\bUPDATE\b", r"\bDELETE\b",
                          r"\bDROP\b", r"\bALTER\b", r"\bTRUNCATE\b", ";.+\S"]

        # Layer 2: AST 校验
        expression = sqlglot.parse_one(neutralized_sql)
        if expression.key not in {"select", "with"}:
            raise SQLSafetyViolation

        # Layer 3: 敏感字段
        for policy in semantic.sensitive_fields:
            if matches_policy(referenced_columns, sql, policy.table, policy.field):
                if policy.access == "deny":
                    raise SQLSafetyViolation
                elif policy.access == "mask":
                    warnings.append(...)

        # Layer 4: 字段白名单
        self._validate_column_whitelist(referenced_columns, semantic, sql, grounded_context)

        return SQLSafetyResult(warnings=warnings, decisions=[...])
```

**设计意图**：

1. **多层校验，任意一层阻断即失败**
2. **bind params 防注入**：执行层通过 SQLAlchemy `text(sql)` + params 传入，防止值注入
3. **敏感字段策略**：
   - `deny`：直接阻断执行
   - `mask`：允许执行，但在展示层脱敏

**关键权衡**：
- ✅ 优势：纵深防御，即使某一层失效还有其他层保护
- ⚠️ 代价：
  - sqlglot parse 失败时降级到 regex（已知技术债）
  - 外部 DB 只读主要依赖 credential + SQL safety，没有统一 `SET TRANSACTION READ ONLY`

---

## 📊 第二部分：查询核心链路深度解析（IR 三级链实战）

### 2.1 完整调用链（13 阶段）

```
用户提问 (中文)
  ↓
[1] Understanding     理解 (启发式 + LLM → 结构化槽位)
  ↓
[2] Role Scope        权限范围 (行级过滤注入)
  ↓
[3] Grounding         语义定位 (候选表/字段/Join 路径)
  ↓
[4] Planning          查询规划 (逻辑计划 DAG)
  ↓
[5] SQL Generation    SQL 生成 (编译器链)
  ↓
[6] Preflight         预审批修复
  ↓
[7] Approval          审批 (业务用户确认)
  ↓
[8] Execution         执行 (安全校验 → 实际执行)
  ↓
[9] Repair            修复 (语法/对象/权限/超时/空结果)
  ↓
[10] Post-processing  后处理 (结果集/图表/洞察)
  ↓
[11] Visualization    图表生成
  ↓
[12] Insight          洞察生成
  ↓
[13] Completed        完成
```

### 2.2 逐阶段深度解析

#### **阶段 1：Understanding（理解）**

**Owner**: `application/understanding/service.py::UnderstandingService` (736 行)

**输入**：用户中文问题 + 语义配置 + schema snapshot + 历史反馈

**输出**：`StructuredQueryRequest`（结构化槽位）+ summary + clarifications + trace

**处理流程**：

```python
# 1. 启发式投影建立基线
UnderstandingHeuristicProjector.project(question, semantic, snapshot)
    ↓ 产出：初步的 structured request + evidence

# 2. 反馈适配器提供历史信号
UnderstandingFeedbackAdapter.adapt(historical_feedback)
    ↓ 影响：候选重排、置信度

# 3. 确定性 fast path（明确场景）
if is_deterministic_scenario(question):
    return fast_path_result  # 不需要 LLM

# 4. LLM 候选生成（复杂场景）
LLM candidate = llm_candidate_runner.run(question, semantic, ...)
    ↓ 产出：LLM 候选 structured request

# 5. 候选仲裁
- semantic/schema validation（语义和 schema 校验）
- slot arbitration（槽位仲裁）
- heuristic guardrail（启发式守卫）

# 6. 最终化
finalizer.finalize(request, clarifications, trace)
```

**关键设计**：
- **确定性优先**：明确场景（占比、歧义原因、排名展示）走 fast path
- **反馈影响理解**：历史反馈通过 `UnderstandingFeedbackAdapter` 进入候选重排
- **LLM 是候选，不是权威**：LLM 产出必须经过验证和仲裁

---

#### **阶段 2：Role Scope（权限范围）**

**Owner**: `domain/query/role_scope_policy.py::RoleScopePolicy`

**输入**：`StructuredQueryRequest` + 用户角色/ID + 语义配置

**输出**：带 `scoped_filters` 的 `StructuredQueryRequest`

```python
def apply_request_scope(self, request, semantic, actor_role, actor_user_id):
    scoped_request = request.model_copy(deep=True)

    for policy in semantic.role_policies:
        if policy.role != actor_role:
            continue
        if policy.user_ids and actor_user_id not in policy.user_ids:
            continue

        for filter_definition in policy.filters:
            if filter_definition.dimension_name not in dimension_names:
                skipped_filters.append({..., "reason": "dimension_not_found"})
                continue
            if is_duplicate(filter_definition, existing_filters):
                skipped_filters.append({..., "reason": "duplicate"})
                continue

            scoped_request.scoped_filters.append(validated_filter)

    return scoped_request, applied_entries
```

**关键设计**：
- **在规划前固定行级范围**：`scoped_filters` 从这一刻起贯穿整个查询链路
- **去重逻辑**：避免重复添加相同的过滤条件
- **审计追踪**：记录 applied/skipped filters 及其原因

---

#### **阶段 3：Grounding（语义定位）**

**Owner**: `domain/semantic/grounding_service.py::GroundingService`

**输入**：用户问题 + `StructuredRequest` + schema snapshot + 语义配置

**输出**：`GroundedContext`（dict，包含候选表/字段/Join 路径/token 统计）

```python
def ground_schema(self, question, request, snapshot, semantic, token_budget=8192):
    # 1. 收集关键词
    keyword_terms = self._collect_keywords(question, request, semantic)

    # 2. 收集必选对象（来自语义层和结构化请求）
    required_tables, required_fields = self._collect_required_objects(
        request, semantic, metric_map, dimension_map
    )

    # 3. 构建关系图
    relation_graph = self._build_relation_graph(tables, semantic)

    # 4. 对每个表评分
    for table in tables:
        table_score = 0
        if table_name in required_tables:
            table_score += 8  # 必选表最高优先级
        if request.business_object == table_name:
            table_score += 5
        if table_name.lower() in question.lower():
            table_score += 3
        if table_name == semantic.default_entity_table:
            table_score += 2

        # 5. 对每个字段评分
        for column in columns:
            if field_name in required_fields:
                field_score += 7
            if field_name in keyword_terms:
                field_score += 4
            elif approximate_match(field_name, keyword_terms):
                field_score += 2

    # 6. Token 预算裁剪
    token_stats = self._trim_to_budget(table_candidates, token_budget)
```

**关键设计**：
- **评分机制**：必选表 (8分) > 业务主体 (5分) > 问题提及 (3分) > 默认表 (2分)
- **必选表优先保护**：即使超出 token budget，必选表/字段不会被裁剪
- **关系图**：基于外键和 `join_relations` 构建，用于扩展候选表
- **弱类型边界**：当前是 `dict[str, Any]`，是关键链路中最明显的弱类型边界（已知技术债）

---

#### **阶段 4：Planning（查询规划）**

**Owner**: `application/planning/service.py::PlanningService` (150+ 行构造函数，注入 20+ 个依赖)

**输入**：`StructuredRequest` + `GroundedContext` + 语义配置

**输出**：`QueryPlan` + `LogicalPlan`（DAG）

**处理流程**：

```python
# 1. 规则计划（始终可生成）
rule_plan = PlanningRuleQueryPlanBuilder.build(
    request, routing_policy, step_contract_policy, ...
)
    ↓ 产出：QueryPlan + LogicalPlan

# 2. 可选：LLM 计划候选
if llm_enabled and strategy_allows_llm:
    llm_candidate = PlanningLLMCandidateRunner.run(...)
    llm_plan = PlanningLLMCandidateAdopter.adopt(llm_candidate)

    # 3. 验证 LLM 候选
    validator = LogicalPlanValidator(...)
    validation_result = validator.validate(llm_plan.logical_plan)

    if validation_result.is_valid:
        plan = llm_plan  # 采用 LLM 计划
    else:
        plan = rule_plan  # 回退规则计划

# 4. 生成 risk/guard flags
risk_flags = PlanningRiskFlagBuilder.build(plan, compiler_risk_policy)
```

**关键设计**：
- **规则计划始终可用**：即使 LLM 失败，仍有可执行的计划
- **LLM 候选必须经过严格验证**：
  - node type 校验
  - join path 校验
  - dependency contract 校验
  - wrapper/post-node chain 校验
  - logical plan validation
- **Invalid 候选直接回退**：不降低标准，不采用有问题的 LLM 计划

**LogicalPlan 的 DAG 结构**：

```python
class LogicalPlan(BaseModel):
    version: str = "0.1"
    strategy: str = "single_sql"  # 或 multi_step
    root_node_id: str | None = None
    nodes: list[LogicalPlanNode]  # DAG 节点
    guard_flags: list[dict]  # 风险标记
    downgraded_nodes: list[dict]  # 降级节点
    compiler_supported: bool | None = None  # 编译器支持状态

class LogicalPlanNode(BaseModel):
    node_id: str
    node_type: Literal["scan", "join", "filter", "aggregate",
                       "group_by", "having", "sort", "limit",
                       "compare", "window", "cte", "subquery"]
    inputs: list[str]  # 依赖的节点 ID
    source_tables: list[str]
    metrics: list[str]
    dimensions: list[str]
    filters: list[dict]
    ...
```

---

#### **阶段 5：SQL Generation（SQL 生成）**

**Owner**: `application/sql/generator_service.py::SQLGeneratorService` (169 行，只做调度)

**编译器链**：

```python
def generate(self, request, plan, grounded_context, semantic, row_limit):
    # 1. 逻辑计划编译器（处理复杂逻辑计划）
    draft = self.logical_plan_draft_compiler.compile_draft(...)
    if draft:
        return draft

    # 2. 多源指标编译器（处理多指标聚合）
    draft = self.multi_source_sql_compiler.compile_draft(...)
    if draft:
        return draft

    # 3. 模板编译器（兜底）
    draft = self.template_draft_compiler.compile_draft(...)
    return draft

async def generate_async(self, ...):
    # 4. LLM fallback（可选）
    baseline_draft = self.generate(...)
    return await self.llm_fallback_generator.generate_if_enabled(
        baseline_draft=baseline_draft,
        ...
    )
```

**SQLLogicalPlanDraftCompiler 的关键逻辑**：

```python
def compile_draft(self, request, plan, grounded_context, semantic, row_limit):
    # 1. 前置校验
    if not logical_plan.nodes:
        mark_compiler_status(plan, supported=False,
                           fallback_reason="logical_plan_empty")
        return None

    if logical_plan.validation_errors:
        mark_compiler_status(plan, supported=False,
                           fallback_reason="logical_plan_validation_failed")
        return None

    unsupported_nodes = self.support_policy.unsupported_nodes(logical_plan)
    if unsupported_nodes:
        mark_compiler_status(plan, supported=False,
                           fallback_reason="unsupported_node_types")
        return None

    # 2. 编译每个步骤
    for step in plan.steps:
        if step.step_type in {"aggregate", "comparison_rollup"}:
            # 派生步骤（如对比、占比）
            compiled_step = self.derived_step_builder.build(...)
        else:
            # 标准步骤
            logical_node = self.step_resolver.node_for_step(logical_plan, step.step_id)
            compiled_step = self.step_compiler.compile(
                request, step, logical_node, grounded_context,
                semantic, row_limit, ...
            )

        draft_steps.append(compiled_step)

    return SqlDraft(approval_required=True, steps=draft_steps)
```

**关键设计**：
- **编译器是策略模式**：每个 compiler 独立实现，按优先级尝试
- **降级标记**：编译器失败时在 `LogicalPlan` 上标记 `compiler_supported=False` 和 `fallback_reason`
- **Provenance 标注**：每个 draft 都附带 generation provenance（哪个 compiler 生成、dialect 等）

---

#### **阶段 6：Preflight（预审批修复）**

**Owner**: `application/sql/repair_service.py::SQLRepairService.stabilize_before_approval()`

**目的**：在用户审批前，提前修正可确定的问题

```python
def stabilize_before_approval(self, request, semantic, plan,
                             grounded_context, current_draft, row_limit):
    # 1. 对齐执行基线
    aligned_request, aligned_plan, aligned_semantic, aligned_draft = \
        self.align_execution_baseline(...)

    # 2. 预修复
    # - schema drift 修复（缺失表/字段）
    # - role scope 修复（权限过滤）
    # - empty result prune（空结果裁剪）

    return aligned_request, aligned_plan, aligned_draft, repair_attempts
```

**关键设计**：
- **提前发现问题**：在审批前修复，避免用户看到明显错误
- **不持久化修改**：预修复只修改内存中的副本，不自动写回语义模型

---

#### **阶段 7：Approval（审批）**

**状态转换**：`approval_pending` → `executing`

**Owner**: `application/query/session_commands.py`

```python
async def execute_prepared_session(self, db, session_id, actor):
    # 1. 获取会话和审批状态
    session = self.lifecycle_service.get_session(db, session_id, actor)

    # 2. 审批守卫
    approval_guard = ApprovalGuardPolicy()
    if not approval_guard.can_execute(session):
        raise PermissionDeniedError("审批未通过")

    # 3. 提交后台任务
    task = self.background_task_service.submit(
        task_type=BackgroundTaskType.QUERY_EXECUTION,
        payload={"session_id": session_id},
    )

    # 4. 状态转换
    self.lifecycle_service.transition_state(
        session, QuerySessionStatus.EXECUTING, actor
    )

    return task
```

**关键设计**：
- **风险确认与执行分离**：审批是业务用户的显式确认
- **后台任务持久化**：任务行持久化，但执行器是进程内 4 线程池（已知限制）
- **版本控制**：审批基于特定版本的 session，防止并发修改

---

#### **阶段 8：Execution（执行）**

**Owner**: `application/execution/service.py::ExecutionService.execute()`

**流程**：

```python
def execute(self, datasource, semantic, draft, ...):
    # 1. 依赖契约校验
    self._validate_step_dependencies(draft)

    # 2. 绑定参数准备
    bindings = self._prepare_runtime_bindings(draft)

    # 3. SQL 安全校验
    for step in draft.steps:
        safety_result = self.sql_safety_service.validate(
            step.sql, semantic, grounded_context
        )
        if safety_result.decisions[0]["decision"] == "block":
            raise SQLSafetyViolation

    # 4. 逐步执行
    results = []
    for step in draft.steps:
        result = self.sql_executor.execute(
            datasource, step.sql, bindings=step.bind_params
        )
        results.append(result)

    return ExecutionResult(datasets=results, ...)
```

**关键设计**：
- **安全在最后一刻再次校验**：即使 preflight 已经校验，执行前再次确认
- **bind params 防注入**：通过 SQLAlchemy `text(sql)` + params 传入
- **逐步执行**：支持多步骤查询（如下钻、对比）

---

#### **阶段 9：Repair（修复）**

**Owner**: `application/sql/repair_service.py::SQLRepairService.attempt_repair()`

**错误分类**：

```python
class ExecutionErrorType(StrEnum):
    SYNTAX_ERROR = "SYNTAX_ERROR"
    OBJECT_NOT_FOUND = "OBJECT_NOT_FOUND"  # 表/字段缺失
    PERMISSION_DENIED = "PERMISSION_DENIED"
    TIMEOUT = "TIMEOUT"
    EMPTY_RESULT = "EMPTY_RESULT"
    DEPENDENCY_CONTRACT_DRIFT = "DEPENDENCY_CONTRACT_DRIFT"
    UNREASONABLE_RESULT = "UNREASONABLE_RESULT"
    UNKNOWN = "UNKNOWN"
```

**修复策略**：

```python
class SQLRepairService:
    MAX_ATTEMPTS_BY_ERROR_TYPE = {
        ExecutionErrorType.SYNTAX_ERROR: 2,
        ExecutionErrorType.OBJECT_NOT_FOUND: 3,
        ExecutionErrorType.PERMISSION_DENIED: 1,
        ExecutionErrorType.TIMEOUT: 2,
        ExecutionErrorType.EMPTY_RESULT: 3,
        ...
    }
    MAX_TOTAL_REPAIR_BUDGET = 10

    def attempt_repair(self, datasource, semantic, request, plan,
                      grounded_context, current_draft, failure, ...):
        # 1. 提取错误类型
        error_type = self._classify_error(failure)

        # 2. 选择修复策略
        strategy = self.repair_strategy_policy.select_strategy(error_type)

        # 3. 应用修复
        if strategy == "schema_repair":
            # 从错误文本提取表/字段，映射到近似字段
            repaired_draft = self.schema_repair_policy.repair(
                current_draft, failure, semantic
            )
        elif strategy == "role_scope_repair":
            # 添加缺失的角色过滤
            repaired_draft = self.role_scope_repair_policy.repair(...)
        elif strategy == "empty_result_prune":
            # 裁剪可能导致空结果的步骤
            repaired_draft = self.empty_result_prune_policy.prune(...)

        # 4. 重新执行
        result = self.execution_service.execute(...)

        return repaired_draft, result, repair_attempts
```

**关键设计**：
- **按错误类型选择策略**：不同类型的错误有不同的修复策略
- **修复预算**：每种错误类型有最大尝试次数，总修复预算 10 次
- **不持久化修复**：修复只修改内存中的 draft，不自动更新语义模型
- **修复记录**：每次修复都记录到 `SessionRepairAttemptModel`

---

#### **阶段 10-12：Post-processing / Visualization / Insight**

**Post-processing**：

```python
def post_process_results(self, db, session, actor, execution_result,
                        plan, request, semantic):
    # 1. 结果 enrichment
    enriched_result = self.result_service.enrich(
        execution_result, plan, request, semantic, actor
    )

    # 2. 持久化数据集
    session.execution_result_json = \
        self.session_result_dataset_service.store_execution_result(
            db, session, enriched_result
        )

    # 3. 图表生成（确定性规则）
    chart_specs = self.chart_service.recommend(
        enriched_result, plan, request, semantic
    )

    # 4. 洞察生成（确定性基线 + 可选 LLM）
    insight_report = self.insight_service.generate(
        enriched_result, plan, request, semantic
    )
```

**关键设计**：
- **图表与洞察独立**：都只消费执行结果，不反向修改 SQL
- **确定性优先**：图表规则生成，不依赖 LLM
- **洞察有 evidence policy**：`InsightEvidencePolicy` 校验 evidence refs，降级无支持语句

---

## 🔒 第三部分：安全模型与多租户隔离深度解析

### 3.1 SQL 安全纵深 —— 五层防护

**第一层：黑名单（regex）**

```python
banned_patterns = [
    r"\bINSERT\b", r"\bUPDATE\b", r"\bDELETE\b",
    r"\bDROP\b", r"\bALTER\b", r"\bTRUNCATE\b",
    r";.+\S"  # 多语句
]
```

- **作用**：快速拦截明显的危险语句
- **局限**：regex 可能被绕过（如 `/*INSERT*/` 注释），但后续还有多层防护

**第二层：AST 校验（sqlglot）**

```python
expression = sqlglot.parse_one(neutralized_sql)
if expression.key not in {"select", "with"}:
    raise SQLSafetyViolation("仅支持 SELECT 或 WITH 查询")
```

- **作用**：确保 SQL 语法树根是 SELECT 或 WITH
- **关键设计**：sqlglot 是必选依赖，import 失败时进程启动即崩溃，不允许静默降级
- **降级路径**：parse 失败时降级到 regex（已知技术债）

**第三层：敏感字段策略**

```python
for policy in semantic.sensitive_fields:
    if matches_policy(referenced_columns, sql, policy.table, policy.field):
        if policy.access == "deny":
            raise SQLSafetyViolation(f"查询命中了敏感字段 {policy.field}")
        elif policy.access == "mask":
            warnings.append(f"查询命中了需脱敏字段 {policy.field}")
```

- **deny**：直接阻断执行
- **mask**：允许执行，但在展示层脱敏

**第四层：字段白名单**

```python
def _validate_column_whitelist(self, referenced_columns, semantic, sql, ...):
    # 所有字段必须来自：
    # 1. 语义层 metric expression
    # 2. 语义层 dimension source_table.column
    # 3. 投影 alias
    # 4. grounding 中的外键 join keys
```

- **作用**：即使 SQL 语法正确，也不能访问未定义的字段
- **裸列名反推来源表**：通过语义层元数据反推字段的来源表

**第五层：执行层**

```python
# statement_timeout（PostgreSQL）
# max_execution_time（MySQL）
# max_rows + 1 截断检测
```

**关键设计**：
- **bind params 防注入**：执行层通过 SQLAlchemy `text(sql)` + params 传入，防止值注入
- **多层校验，任意一层阻断即失败**：纵深防御
- **warning 也是信号**：缺少 WHERE/LIMIT 会产生 warning，供用户和审计查看

---

### 3.2 多租户与行级隔离

**租户字段**：

```python
class TenantScopedMixin:
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)

class DatasourceModel(TenantScopedMixin, ...):
    ...

class QuerySessionModel(TenantScopedMixin, ...):
    ...
```

**所有主要业务表都带 `tenant_id`**：
- Datasource
- QuerySession
- SemanticModel
- SchemaSnapshot
- AlertRecord
- MonitorRule
- AuditLog
- BackgroundTask
- Feedback

**行级权限（Role Scope Policy）**：

```python
class RoleScopePolicy:
    def apply_request_scope(self, request, semantic, actor_role, actor_user_id):
        for policy in semantic.role_policies:
            if policy.role != actor_role:
                continue
            if policy.user_ids and actor_user_id not in policy.user_ids:
                continue

            # 注入过滤条件
            for filter_definition in policy.filters:
                scoped_request.scoped_filters.append(validated_filter)
```

**示例语义配置**：

```json
{
  "role_policies": [
    {
      "role": "business_user",
      "filters": [
        {"dimension_name": "region", "operator": "=", "value": "华东区"}
      ]
    }
  ]
}
```

**关键设计**：
- **前端隐藏不是安全边界**：真正权限由 route `require_roles()` 和 `scoped_filters` 保证
- **在 grounding 前注入**：`scoped_filters` 从 Role Scope 阶段起贯穿整个链路
- **去重逻辑**：避免重复添加相同的过滤条件

---

### 3.3 审计与可追溯性

**审计日志**：

```python
class AuditLogModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "audit_logs"

    id: Mapped[str]
    entity_type: Mapped[str]  # DATASOURCE, SEMANTIC_MODEL, QUERY_SESSION, ...
    entity_id: Mapped[str]
    action: Mapped[str]  # "semantic.created", "query_session.approved", ...
    actor_user_id: Mapped[str]
    actor_role: Mapped[str]
    detail: Mapped[dict[str, Any]]  # 详细操作信息
```

**Session 事件**：

```python
class QuerySessionModel:
    state_history_json: Mapped[list[dict]]  # 状态历史
    audit_log_json: Mapped[list[dict]]  # 会话级审计事件
```

**反馈 Trace**：

```python
class QuerySessionFeedbackModel:
    trace_json: Mapped[dict[str, Any]]  # 包含：
        # - understanding_trace
        # - sql_draft
        # - safety_decisions
        # - repair_attempts
        # - provider
        # - semantic_context
        # - result_quality
```

**关键设计**：
- **审计是 append-only**：每次状态转换、操作都追加记录
- **反馈携带完整证据**：不只是 helpful/rating，还包括整个查询链路的 trace
- **Pipeline Events 双用途**：既是前端时间线数据源，也是评测证据来源

---

## 🔗 第四部分：前后端协作机制深度解析

### 4.1 OpenAPI 契约驱动开发

**契约生成流程**：

```
后端 Pydantic Schema
    ↓
scripts/export_openapi.py
    ↓
packages/contracts/openapi/openapi.json (唯一事实源)
    ↓
openapi-typescript (npm 包)
    ↓
apps/web/src/types/api.gen.ts (自动生成，不应手动编辑)
    ↓
apps/web/src/types/api.ts (手写 wrapper/业务类型)
    ↓
apps/web/src/services/api.ts (API client)
```

**当前契约规模**：
- 110 个 path
- 122 个 HTTP operation
- 155 个 schema

**类型同步检查**：

```json
// package.json
{
  "scripts": {
    "gen:types": "openapi-typescript ...",
    "check:types": "openapi-typescript ... --diff"  // 与当前 api.gen.ts diff
  }
}
```

**关键设计**：
- **前端类型自动生成**：`api.gen.ts` 由 OpenAPI 生成，不应手动编辑
- **Diff 检查**：`npm run check:types` 会生成临时类型并与当前 `api.gen.ts` diff
- **结构守卫**：`check_repository_structure.py` 检查 frontend feature/API/generated type 边界

---

### 4.2 WebSocket 实时事件

**事件总线（QueryEventBroker）**：

```python
class QueryEventBroker:
    def subscribe(self, session_id):
        queue = Queue(maxsize=200)

        # Redis 可用时：使用 pub/sub
        if redis_client:
            return RedisQueueSubscription(queue, redis_client, channel_name)

        # Redis 不可用时：降级到进程内 queue
        return LocalQueueSubscription(queue)

    def publish(self, session_id, event):
        # Redis 可用时：publish 到 Redis
        if redis_client:
            redis_client.publish(channel_name, json.dumps(event))

        # 同时投递到本地 subscribers（多实例支持）
        for queue in subscribers:
            queue.put_nowait(event)
```

**降级策略**：
- Redis 可用：多实例通过 Redis pub/sub 通信
- Redis 不可用：降级到进程内 queue，单实例仍可用
- **Redis 失败不能无界阻断 Kafka 主链**：但必须有指标/状态

**前端 WebSocket 连接**：

```typescript
export function useQueryWorkbenchSessionResources({ activeSession }) {
    const [liveEvents, setLiveEvents] = useState<QueryEvent[]>([]);
    const [wsStatus, setWsStatus] = useState<WsConnectionStatus>("closed");

    useEffect(() => {
        if (!activeSessionId) return;

        const maxRetries = 8;
        let retryCount = 0;

        function connect() {
            ws = new WebSocket(getSessionEventsUrl(sessionId));

            ws.onopen = () => {
                retryCount = 0;
                setWsStatus("connected");
            };

            ws.onmessage = (event) => {
                const payload = JSON.parse(event.data);
                if (payload.event_type === "heartbeat") return;  // 忽略心跳

                startTransition(() => {
                    setLiveEvents(current => [payload, ...current].slice(0, 50));
                });
            };

            ws.onclose = () => {
                if (retryCount < maxRetries) {
                    const delay = Math.min(1000 * 2 ** retryCount, 30000);
                    retryTimer = setTimeout(connect, delay);
                    retryCount++;
                } else {
                    setWsStatus("closed");
                }
            };
        }

        connect();

        return () => {
            disposed = true;
            clearTimeout(retryTimer);
            ws?.close();
        };
    }, [activeSessionId]);
```

**关键设计**：
- **最多重连 8 次**：指数退避 1s → 30s
- **保留最近 50 个事件**：防止内存泄漏
- **心跳过滤**：前端忽略心跳事件，只处理业务事件
- **事件不是最终状态源**：hook 仍会定期刷新 session detail，WebSocket 只作为实时补充

---

### 4.3 Pipeline Events 的双用途设计

**事件契约**：

```python
@dataclass(frozen=True)
class PipelineStageEvent:
    session_id: str
    stage: PipelineStage  # understanding, role_scope, grounding, ...
    status: PipelineStageStatus  # STARTED, SUCCEEDED, FAILED, SKIPPED, PENDING
    timestamp: str
    module: str | None = None
    message: str | None = None
    trace_id: str | None = None
    input_summary: dict[str, Any] = field(default_factory=dict)
    output_summary: dict[str, Any] = field(default_factory=dict)
    evidence_refs: list[dict[str, Any]] = field(default_factory=list)
    risk_flags: list[dict[str, Any]] = field(default_factory=list)
    duration_ms: int | None = None
    visible_level: str = "technical"
    error: dict[str, Any] | None = None
    user_summary: str | None = None
    technical_detail: dict[str, Any] = field(default_factory=dict)
    summary: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    guard_flags: list[dict[str, Any]] = field(default_factory=list)
    repair_hints: list[dict[str, Any]] = field(default_factory=list)
```

**13 个稳定阶段名**：

```python
class PipelineStage(StrEnum):
    UNDERSTANDING = "understanding"
    ROLE_SCOPE = "role_scope"
    GROUNDING = "grounding"
    PLANNING = "planning"
    SQL_GENERATION = "sql_generation"
    PREFLIGHT = "preflight"
    APPROVAL = "approval"
    EXECUTION_PREPARE = "execution_prepare"
    EXECUTION = "execution"
    REPAIR = "repair"
    POST_PROCESSING = "post_processing"
    VISUALIZATION = "visualization"
    INSIGHT = "insight"
```

**双重消费者**：

```python
# 前端：渲染时间线
events.forEach(event => {
    timeline.addStage({
        name: event.stage,
        status: event.status,
        duration: event.duration_ms,
        message: event.user_summary || event.message,
    });
});

# 评测：验证阶段完成性和证据
case_report.addStageEvidence({
    stage: event.stage,
    status: event.status,
    input_summary: event.input_summary,
    output_summary: event.output_summary,
    evidence_refs: event.evidence_refs,
    risk_flags: event.risk_flags,
});
```

**关键设计**：
- **单一事实源**：UI 和评测使用同一份事件，避免两套数据不一致
- **可观测性**：完整 trace，包含每步的 input/output/evidence/risk
- **可审计性**：所有阶段事件都持久化到 `audit_log_json`

---

### 4.4 前端状态管理

**Zustand Store**：

```typescript
export interface QueryWorkbenchState {
    // Core Session
    datasourceId: string | undefined;
    question: string;
    followUpQuestion: string;
    activeSessionId: string | undefined;
    clarificationAnswers: Record<string, string>;
    submitting: boolean;

    // History & Filters
    historyKeyword: string;
    historyStatus: string;
    historyDatasourceId: string;
    historyScope: HistoryScope;
    historyFocus: HistoryFocus;

    // Chart & UI
    chartFilters: ChartSelectionFilter[];
    chartOverrides: Record<string, string>;
    workspaceView: WorkspaceView;
    leftRailView: LeftRailView;
    autoApprove: boolean;

    // Actions
    setDatasourceId: (value: string | undefined) => void;
    setQuestion: (value: string) => void;
    ...
}

export const useQueryWorkbenchStore = create<QueryWorkbenchState>((set, _get) => {
    // 从 localStorage 恢复状态
    const persisted = readWorkbenchPersistedStateFromStorage();

    return {
        datasourceId: persisted.datasourceId,
        question: persisted.question ?? "",
        ...
    };
});
```

**持久化策略**：

```typescript
const WORKBENCH_STATE_STORAGE_KEY = "insightsql-query-workbench-state";
const WORKBENCH_STATE_PERSIST_VERSION = 1;

interface PersistedWorkbenchEnvelope {
    v: typeof WORKBENCH_STATE_PERSIST_VERSION;
    data: PersistedWorkbenchState;
}
```

**关键设计**：
- **版本化持久化**：`{ v: 1, data: {...} }` 格式，版本不匹配时回退为空
- **修复本地缓存**：如果本地存留了上个版本的默认问题，强制清空
- **不持久化敏感信息**：只持久化 UI 状态，不持久化 session 内容

---

## 🏗️ 第五部分：三条产品线边界与协作

### 5.1 产品线全景

```
┌─────────────────────────────────────────────────────────┐
│                    InsightSQL Monorepo                     │
├─────────────────────────────────────────────────────────┤
│                                                           │
│  ┌──────────────┐      ┌──────────────┐                 │
│  │   apps/      │      │ evaluation/  │                 │
│  │  (在线应用)   │ ←──→ │  (离线评测)   │                 │
│  └──────────────┘      └──────────────┘                 │
│         ↑                       ↑                        │
│         │                       │                        │
│  ┌──────────────┐      ┌──────────────┐                 │
│  │   modeling/  │ ←──→ │   tools/     │                 │
│  │  (建模训练)   │      │   (工程工具)  │                 │
│  └──────────────┘      └──────────────┘                 │
│                                                           │
└─────────────────────────────────────────────────────────┘
```

### 5.2 在线应用（`apps/`）

**职责**：FastAPI 后端 + React 前端，用户交互的核心产品

**关键特性**：
- **HTTP API**：121 个 REST 端点
- **WebSocket**：实时事件推送
- **后台任务**：进程内线程池（4 线程）
- **多租户**：tenant_id 贯穿所有业务表

**边界规则**：
- ✅ 拥有业务状态（查询会话、数据源、语义模型）
- ✅ 拥有执行权（SQL 执行、图表生成、洞察）
- ❌ 不反向依赖 evaluation 运行器
- ❌ 不拥有 LLM 客户端/模型训练逻辑（通过 provider 抽象）

---

### 5.3 离线评测（`evaluation/`）

**职责**：独立评测产品线，验证系统能力

**入口**：`evaluation/runners/run.py::EvaluationRunner`

**关键设计**：

```python
class EvaluationRunner:
    def run(self, dataset_path, ...):
        with TestClient(app) as client:  # 使用 FastAPI TestClient
            # 1. 准备环境
            datasource = self._prepare_environment(client, ...)

            # 2. 执行每个 case
            for case in dataset:
                session = client.post("/api/query-sessions", ...)

                # 处理澄清
                if session.status == "clarify_pending":
                    client.post(f"/api/query-sessions/{id}/clarification-responses", ...)

                # 自动审批
                client.post(f"/api/query-sessions/{id}/approval-decisions", ...)

                # 3. 评估结果
                outcome = self._evaluate_case(session, case)

                # 4. 生成报告
                report = self._assemble_report(outcome)
```

**关键特性**：
- **调用真实 API**：不是 mock Text-to-SQL，而是通过 FastAPI TestClient 调用完整的查询链路
- **独立演化**：不反向依赖在线服务的内部实现
- **多层指标**：
  - Slot-level：metrics/dimensions/time/filters 匹配率
  - SQL Result：结果等价性
  - Contract Gate：依赖/跨步/源步图/包装链
  - Result Quality：行数/异常/对比

**边界规则**：
- ✅ 拥有评测数据集、指标、报告生成
- ✅ 通过 `query_service_registry` 访问在线能力
- ❌ 不拥有业务状态
- ❌ 不反向依赖在线服务的内部实现

---

### 5.4 建模训练（`modeling/`）

**职责**：离线训练、导出、报告生成

**关键特性**：
- **离线训练**：不承载在线 provider
- **模型导出**：训练好的模型导出为可部署格式
- **报告生成**：训练报告、holdout 报告、交付评分卡

**边界规则**：
- ✅ 拥有训练脚本、数据划分、模型导出
- ✅ 拥有报告生成（通过 `training_ops` API 读取）
- ❌ 不承载在线 provider
- ❌ 不拥有 query runtime 或 API route

---

### 5.5 三条产品线如何协作

**协作模式**：

```text
evaluation/ → 通过 query_service_registry → 调用在线 API
modeling/ → 生成训练资产 → 通过 training_ops API → 前端展示
apps/ → 通过 OpenAPI → 前端类型生成 → 前端消费
```

**query_service_registry**：

```python
# apps/api/app/application/query_service_registry.py
query_service_registry = {
    "understanding": UnderstandingService(...),
    "planning": PlanningService(...),
    "sql_generator": SQLGeneratorService(...),
    "execution": ExecutionService(...),
    ...
}
```

**关键设计**：
- **registry 是唯一入口**：评测和训练必须通过 registry 访问在线能力
- **不直接 import application 层**：通过 registry 解耦
- **同源一致**：评测和训练使用与在线相同的代码路径

---

## 🎯 核心架构洞察总结

### 1️⃣ **架构设计的核心哲学：确定性优先，LLM 是增强**

整个系统的设计哲学是**"规则基线 + LLM 降级"**，而不是 "Everything via LLM"：

```
理解：启发式 → LLM 候选 → 仲裁
规划：规则计划 → LLM 计划候选 → 验证 → 回退
SQL：规则编译器 → 多源编译器 → 模板 → LLM fallback
洞察：确定性基线 → LLM 增强
```

**为什么？**
- ✅ **可用性**：即使 LLM 不可用，系统仍能工作
- ✅ **可预测性**：规则路径的行为是可预测的
- ✅ **可审计性**：规则路径的决策过程是可解释的
- ✅ **成本可控**：LLM 调用只在必要时触发

---

### 2️⃣ **IR 三级链的核心价值：可检查性 > 简洁性**

```
StructuredQueryRequest (意图)
    ↓
QueryPlan/LogicalPlan (策略)
    ↓
SqlDraft (执行)
```

**为什么需要三级？**
- 每层都可以**独立验证**（slot-level, plan-level, SQL-level）
- 每层都有**独立 trace**（可审计、可调试）
- LLM 只影响某一层，不影响整个链路

**关键权衡**：
- ✅ 优势：可检查、可审计、可修复
- ⚠️ 代价：`GroundedContext` 仍是弱类型 `dict[str, Any]`（已知技术债）

---

### 3️⃣ **语义层是平台，不是配置**

**横跨 6 个阶段的消费**：

```
理解 → Grounding → 规划 → SQL 编译 → 安全 → 结果
```

**为什么是平台？**
- **单一事实源**：所有业务规则（指标口径、同义词、敏感字段）集中管理
- **可治理**：版本管理 + diff + 回滚
- **可扩展**：支持 expression、join relations、role policies

**关键洞察**：
- 语义层已经是**语义治理平台雏形**
- 但 join relation 和 expression 的校验尚未完善（已知缺口）

---

### 4️⃣ **安全模型：纵深防御，多层校验**

```
黑名单 → AST → 敏感字段 → 字段白名单 → 执行层
```

**关键设计**：
- **任意一层阻断即失败**：多层防护，不依赖单点
- **bind params 防注入**：执行层通过 SQLAlchemy 传入
- **敏感字段策略**：deny（阻断）/ mask（脱敏）

**已知技术债**：
- sqlglot parse 失败时降级到 regex
- 外部 DB 只读依赖 credential，没有统一 `SET TRANSACTION READ ONLY`

---

### 5️⃣ **反馈闭环：不是装饰，是真实的闭环**

```
用户反馈 → 持久化 → 构建 trace → 进入理解阶段 → 影响下一轮候选重排
```

**关键洞察**：
- 反馈携带**完整证据**（理解 trace、SQL draft、安全决策、repair）
- 通过 `UnderstandingFeedbackAdapter` **真实影响**下一轮查询的候选重排和置信度
- 不是"展示计数"，而是**可执行的信号**

---

### 6️⃣ **评测体系：真实 API 调用，不是 Mock**

```python
with TestClient(app) as client:
    session = client.post("/api/query-sessions", ...)  # 真实 API
    # 执行完整查询链路
    outcome = evaluate_case(session, case)
```

**关键设计**：
- **调用真实 API**：不是 mock Text-to-SQL
- **独立产品线**：不反向依赖在线服务
- **多层指标**：slot-level + SQL result + contract gate + result quality

---

### 7️⃣ **前后端协作：契约驱动，自动同步**

```
后端 Pydantic → OpenAPI → openapi-typescript → 前端类型
```

**关键设计**：
- **OpenAPI 是唯一契约**：前后端都依赖它
- **自动类型生成**：`api.gen.ts` 不应手动编辑
- **Diff 检查**：`npm run check:types` 验证一致性

---

### 8️⃣ **架构的强项与风险**

#### 强项 ✅

1. **查询主线清晰**：analysis 与 execution 两个 orchestrator 形成真实审批边界
2. **IR 清晰**：三级链每层都有正式 Pydantic 契约
3. **SQL 不是黑箱**：规则编译器优先，LLM fallback，安全和 repair owner 可辨认
4. **语义层真正横跨**：不是 prompt 附件，而是完整的语义治理
5. **反馈真实闭环**：反馈不只是展示，确实进入下一次理解
6. **OpenAPI 是可执行契约**：前端类型生成和结构守卫有效
7. **评测能跑真实 API**：不是 mock，而是完整链路验证

#### 风险 ⚠️

1. **GroundedContext 弱类型**：`dict[str, Any]` 是关键链路最明显的弱类型边界
2. **SessionLifecycleService 不验证迁移图**：状态转换合法性依赖 orchestrator 调用顺序
3. **Semantic join_relations 未进入校验**：已可消费，但未进入保存校验
4. **SQLSafety parse-fallback 是 regex**：安全精度低于 AST 主路径
5. **后台任务是进程内线程池**：不是独立耐久队列
6. **全局 CSS 超过 5000 行**：样式 owner 和覆盖顺序复杂
7. **Evaluation runner 仍是大型 coordinator**：795 行，复杂度高

---

### 9️⃣ **当前架构的真实成熟度**

| 维度 | 评分 | 说明 |
|------|------|------|
| **架构清晰度** | ⭐⭐⭐⭐⭐ | 四层架构清晰，IR 三级链明确 |
| **工程成熟度** | ⭐⭐⭐⭐⭐ | 测试 1:1，门禁完善 |
| **产品完整度** | ⭐⭐⭐⭐☆ | 核心闭环完整，DiagBench 待集成 |
| **代码质量** | ⭐⭐⭐⭐☆ | 巨型 Service 已拆分，仍有 builder 过大问题 |
| **安全边界** | ⭐⭐⭐⭐☆ | SQL 安全纵深好，外部 DB 只读依赖 credential |

---

### 🔟 **最重要的架构智慧**

1. **"规则基线 + LLM 降级"** 比 "Everything via LLM" 更可靠
2. **IR 三级链** 让每层都可检查、可审计、可修复
3. **语义层作为平台** 让业务规则集中管理，而非分散在 prompt/SQL/前端
4. **Pipeline Events 双用途** 让 UI 和评测使用同一份数据，避免不一致
5. **反馈真实闭环** 让系统能持续改进
6. **评测调用真实 API** 让评测是能力验证，不是 mock 测试
7. **契约驱动开发** 让前后端类型安全，避免集成 Bug

---

## 📚 深入学习的推荐路径

### 必读文件（按顺序）：

1. **`apps/api/app/api/routes/query_sessions.py`** - HTTP 查询生命周期
2. **`apps/api/app/application/query/session_commands.py`** - 查询事务命令
3. **`apps/api/app/application/query/analysis_orchestrator.py`** - 审批前主链
4. **`apps/api/app/application/query/execution_orchestrator.py`** - 审批后主链
5. **`apps/api/app/models/query_contracts.py`** - 核心 IR 定义
6. **`apps/api/app/domain/semantic/grounding_service.py`** - 语义定位
7. **`apps/api/app/domain/sql/logical_plan_draft_compiler.py`** - 逻辑计划编译器
8. **`apps/api/app/security/sql_safety_service.py`** - SQL 安全边界
9. **`apps/api/app/infrastructure/events/query_event_broker.py`** - 事件总线
10. **`apps/web/src/features/query-workbench/useQueryWorkbenchSessionResources.ts`** - 前端 WebSocket

---

## 📊 项目关键数据

### 代码规模

| 区域 | 规模 |
|------|------|
| `apps/api/app` 后端应用 | 约 83,750 行 Python |
| `apps/api/tests` 后端测试 | 约 79,488 行 / 255 个测试文件 |
| `apps/web/src` 前端应用 | 约 45,805 行 TS/TSX / 54 个测试文件 |
| `evaluation` 评测产品线 | 约 35,341 行 Python |
| `tools` 工程工具 | 约 17,992 行 Python |
| `modeling` 建模产品线 | 约 2,691 行 Python |

### 架构组件

| 组件 | 数量 | 说明 |
|------|------|------|
| REST 端点 | 121 个 | 15 个路由文件 |
| OpenAPI paths | 110 个 | 122 operations, 155 schemas |
| 前端 feature | 11 个 | 业务工作区 |
| Pipeline 阶段 | 13 个 | 查询生命周期 |
| IR 层级 | 3 层 | StructuredQueryRequest → QueryPlan → SqlDraft |
| SQL 编译器 | 4 个 | 逻辑计划/多源/模板/LLM fallback |
| 安全层 | 5 层 | 黑名单/AST/敏感字段/白名单/执行层 |
| 用户角色 | 4 种 | admin/analyst/auditor/business_user |
| 查询意图 | 6 种 | overview/comparison/trend/ranking/anomaly/reason |

### 验证状态（2026-08-09 基线）

```bash
pwsh -File tools/dev/verify_windows.ps1
  ✅ repository structure: OK
  ✅ test governance: OK
  ✅ ruff: OK
  ✅ mypy: 352 source files, 0 issues
  ✅ OpenAPI export --check: OK
  ✅ pytest: 1808 passed, 1 skipped
  ✅ frontend eslint: OK
  ✅ frontend OpenAPI type sync: OK
  ✅ Vitest: 54 files, 210 tests passed
  ✅ production build: OK

Docker Stack:
  ✅ postgres / redis / mysql-demo / backend-app / frontend-web: healthy
  ✅ demo bootstrap: 26 tables, 9 metrics, 9 dimensions
```

---

## 🎯 下一步战略选择

基于当前未提交的 DiagBench 工作，项目面临一个**战略选择**：

**选项 A**: 继续以**可信问数平台**为主产品，将 DiagBench 作为独立评测套件
- 优势：主链已完整，继续深化查询理解能力
- 动作：完善 DiagBench 指标（SQL 可回放性）、扩展场景

**选项 B**: 将**调查智能体**升级为新主线
- 优势：差异化竞争，从"查数"升级到"诊断"
- 动作：集成 DiagBench 到产品主链、实现 Planner/Critic agent 循环、告警自动触发

当前代码**同时存在两条线**，但只有前者完成了产品集成。

---

## 📖 附录：核心文件索引

### 后端核心文件

| 文件路径 | 行数 | 职责 |
|----------|------|------|
| `apps/api/app/api/routes/query_sessions.py` | - | HTTP 查询生命周期 |
| `apps/api/app/application/query/session_commands.py` | 18,861 | 查询事务命令 owner |
| `apps/api/app/application/query/analysis_orchestrator.py` | 18,509 | 审批前主链 |
| `apps/api/app/application/query/execution_orchestrator.py` | 14,918 | 审批后主链 |
| `apps/api/app/application/understanding/service.py` | 736 | 中文理解 |
| `apps/api/app/application/planning/service.py` | 150+ ctor | 查询规划 |
| `apps/api/app/application/sql/generator_service.py` | 169 | SQL 生成总 owner |
| `apps/api/app/application/sql/repair_service.py` | 150+ ctor | SQL 修复总 owner |
| `apps/api/app/security/sql_safety_service.py` | 150+ | 安全硬门 |
| `apps/api/app/models/query_contracts.py` | 246 | 核心 IR 定义 |
| `apps/api/app/models/semantic_schemas.py` | 200+ | 语义层 schema |
| `apps/api/app/domain/semantic/grounding_service.py` | 150+ | 语义定位 |
| `apps/api/app/domain/sql/logical_plan_draft_compiler.py` | 150+ | 逻辑计划编译器 |
| `apps/api/app/infrastructure/events/query_event_broker.py` | 150+ | 事件总线 |

### 前端核心文件

| 文件路径 | 职责 |
|----------|------|
| `apps/web/src/features/query-workbench/QueryWorkbench.tsx` | 前端查询入口 (327 行) |
| `apps/web/src/stores/queryWorkbenchStore.ts` | Zustand 状态管理 |
| `apps/web/src/features/query-workbench/useQueryWorkbenchSessionResources.ts` | WebSocket + 资源加载 |
| `apps/web/src/services/api.ts` | API client |
| `apps/web/src/types/api.ts` | 业务类型定义 |

### 评测核心文件

| 文件路径 | 职责 |
|----------|------|
| `evaluation/runners/run.py` | EvaluationRunner (795 行) |
| `evaluation/runners/case_execution.py` | 单 case 执行 |
| `evaluation/metrics/slot_level.py` | Slot-level 指标 |
| `evaluation/metrics/sql_result_matcher.py` | SQL 结果匹配 |
| `evaluation/reporting/case_report.py` | Case 报告生成 |

---

**文档生成时间**：2026-08-20
**基于源码版本**：master@542bff6
**分析深度**：源码级深度分析
