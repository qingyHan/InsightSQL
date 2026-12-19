# InsightSQL 产品与技术开发战略主文档

生成日期：2026-06-17

本文是 InsightSQL 后续开发的唯一战略主文档。它整合了项目现状审查、商业竞品分析和开源项目启发，目标不是继续增加材料，而是形成一份可以指导产品、架构、研发、评测和展示取舍的行动依据。

本文替代此前分散的三类材料：

- 长期架构与路线图分析。
- AI BI / ChatBI / 语义层竞品格局分析。
- WrenAI、Vanna、DB-GPT、Cube、BIRD 等开源项目启发分析。

后续开发遇到方向冲突时，以本文的定位、优先级和反方向清单为准。

## 1. 一句话战略结论

InsightSQL 仍然有长期价值，但前提是必须避开“普通 ChatBI”和“低配 BI 平台”两条路。

它不应该被定义为：

```text
用户提问 -> LLM 生成 SQL -> 显示表格和图表
```

这条路已经被商业 BI、数据平台 Copilot、开源 SQL Agent 和数据库客户端覆盖，缺少长期差异化。

InsightSQL 应被定义为：

```text
面向中文中小企业经营场景的
语义层驱动、执行可信、过程透明、评测闭环的问数与分析 Agent 系统。
```

这个定位有五个不可拆开的关键词：

| 关键词 | 含义 | 为什么重要 |
| --- | --- | --- |
| 中文经营场景 | 面向老板、运营、销售、财务等业务问题，而不是通用数据库聊天。 | 避开通用 BI 和通用 SQL agent 的正面竞争。 |
| 语义层驱动 | 指标、维度、业务术语、时间规则、权限和示例查询是核心资产。 | 没有语义层，准确率不可持续。 |
| 执行可信 | SQL 安全、权限、审批、成本、敏感字段、结果校验必须贯穿全链路。 | 企业问数的核心不是能答，而是答得可控。 |
| 过程透明 | 理解、grounding、规划、SQL、安全、修复、图表、洞察都可解释。 | 这是商业黑盒 Copilot 难以提供的差异化。 |
| 评测闭环 | 真实问题、失败归因、repair、反馈、回归测试持续驱动系统进化。 | 这是从 demo 到系统的分界线。 |

最终愿景：

```text
可信经营问数工作台
-> 语义层驱动的数据分析 Agent
-> 企业经营数据智能平台
```

## 2. 当前真实阶段

InsightSQL 当前已经不是简单 demo。它具备完整主链路：

```text
中文提问
-> 意图理解
-> 语义 grounding
-> 查询规划
-> SQL 生成
-> SQL 安全校验
-> 审批/执行
-> 自动修复
-> 图表生成
-> 洞察报告
-> 用户反馈
-> 离线评测
```

但它也还不是成熟的企业级智能数据平台。当前阶段应判断为：

```text
L2.7：强于语义 grounding，接近可解释规划与修复，
但还没有稳定进入多轮分析 Agent 阶段。
```

### 2.1 已经形成的长期资产

- `apps/api` 已形成 FastAPI 后端主链路。
- `apps/web` 已形成 React/Vite 工作台，而不是纯 demo 页面。
- `configs/semantic` 已有指标、维度、业务术语、时间规则、敏感字段、权限、下钻等语义资产雏形。
- `evaluation` 已有 case runner、SQL result match、contract gates、result/chart/insight quality、holdout、feedback、training export。
- SQL 生成链路已有 logical compiler、多源 compiler、template compiler、LLM fallback、IR preview。
- SQL 安全链路已有只读限制、AST 校验、字段白名单、敏感字段策略和绑定参数。
- Repair 链路已有 preflight、runtime loop、taxonomy 和 correction repository。
- 前端已有 QueryWorkbench、数据源、语义层、告警、任务中心、权限、训练/交付等产品面板。

这些说明项目的基础很好，值得继续做。

### 2.2 仍然偏工程拼接的能力

- 多轮对话有 follow-up，但还没有完整 conversational memory。
- Agent runtime 有 pipeline event，但没有统一的 `AgentState`、`ToolCall`、`Observation`、`Critic` 协议。
- 语义层有配置、revision、diff、rollback，但还没有指标中心、血缘、发布审核和业务用户维护流程。
- SQL IR 有雏形，但主路径仍较多依赖策略 compiler 和字符串 SQL。
- 图表和洞察有推荐、storyboard、quality，但还不是独立 Visualization Agent / Insight Report Engine。
- 反馈闭环框架存在，但真实 holdout、runtime feedback、model-backed session 样本不足。

这些不是“bug”，而是后续开发最应该补齐的能力层。

## 3. 市场和开源生态给出的边界

### 3.1 商业竞品说明什么

当前强竞品已经覆盖大量 AI BI 能力：

- Power BI Copilot：chat with data、报告摘要、DAX、视觉分析、语义模型准备。
- Tableau Next / Tableau Agent：agentic analytics、trusted semantics、actionability。
- ThoughtSpot Spotter：multi-step reasoning、assumption testing、result checking、semantic search tokens。
- Snowflake Cortex Analyst：Snowflake 原生 NLQ + REST API + 托管执行。
- Databricks AI/BI Genie：compound AI、自助洞察、治理和业务语义。
- Looker Conversational Analytics：基于 Looker semantic modeling layer 的 governed BI。
- Quick BI 小Q / FineBI ChatBI：中文问数、多轮、澄清、图表、归因、预测、解读、反馈。

结论：

```text
中文问数、图表生成、驾驶舱、报表摘要已经不是稀缺能力。
```

InsightSQL 不应正面硬刚成熟商业 BI 的宽度，而应做它们难以开放出来的部分：

- 白盒查询链路。
- 可审计 SQL safety。
- 可解释 repair。
- 语义证据。
- 失败归因。
- 真实评测闭环。
- 自托管和教学/科研可复现。

### 3.2 开源项目说明什么

开源生态已经覆盖很多单点能力：

- WrenAI：AI agent 的 open context layer。
- Vanna：user-aware NL->SQL->table/chart/summary 框架。
- DB-GPT：agentic AI data assistant，支持 SQL、代码、skills、sandbox、report。
- Dataherald：企业 NL2SQL API engine。
- Chat2DB：AI SQL client 和数据库工作台。
- PandasAI：自然语言 dataframe/CSV/SQL 分析。
- MindsDB：多源 SQL query engine 和 knowledge base as table。
- Cube：headless semantic layer。
- Evidence：SQL + Markdown 的 BI-as-code 报告。
- Metabase / Superset：成熟开源 BI。
- SQLCoder、Spider、BIRD、BIRD-CRITIC、Spider2、DataMind：模型与评测研究资产。

结论：

```text
InsightSQL 不能把单点能力当护城河。
护城河必须来自“语义 + 安全 + 透明过程 + 评测 + 反馈”的组合。
```

### 3.3 最应该吸收的五类灵感

| 来源 | 应吸收什么 | InsightSQL 中的落点 |
| --- | --- | --- |
| WrenAI / Cube | Agent-native semantic context、headless semantic layer。 | `SemanticContextService`、指标中心、语义 API。 |
| Vanna | User-aware、streaming UI、权限/审计贯穿链路。 | `UserContext`、QueryWorkbench 流式 trace、SQL 可见性策略。 |
| DB-GPT | Skills、sandbox、analysis report workflow。 | 经营分析 skills、隔离分析 worker、报告 artifact。 |
| Evidence | Report-as-code / report-as-artifact。 | `AnalysisReportSpec`、周报/月报、可复现洞察报告。 |
| BIRD/DataMind | execution accuracy、repair benchmark、long-horizon analysis eval。 | trace-based evaluation、repair critic、长程分析任务集。 |

## 4. 产品发展方向和取舍

### 4.1 推荐主线

InsightSQL 最推荐的发展路线是：

```text
可信对话式问数助手
-> 语义层驱动的数据分析 Agent
-> 企业经营数据智能平台
```

这条路线兼顾：

- 当前代码基础。
- 中小企业真实需求。
- 课程展示效果。
- 毕业设计/科研深化空间。
- 未来产品化可能。

### 4.2 不推荐主线

不推荐把短期目标定成：

- 通用 BI 平台：会被 Metabase、Superset、Power BI、Tableau 压制。
- 纯 Text-to-SQL 准确率项目：会被 Vanna、SQLCoder、Dataherald 等覆盖。
- 纯驾驶舱项目：会退化为报表系统，浪费已有 Agent 和评测资产。
- 大模型套壳问数机器人：准确率、权限、审计、评测都不可持续。
- 大而全 Agent 平台：会失焦，无法形成经营场景闭环。

### 4.3 最有价值的使用场景

优先服务这些问题：

- “本月销售额为什么下降？”
- “哪个渠道贡献最大，哪个渠道 ROI 变差？”
- “哪些客户复购下降？”
- “库存周转异常在哪里？”
- “不同地区/品类/门店的毛利变化如何？”
- “帮我生成本周经营分析报告。”
- “这个指标口径是什么？为什么这个 SQL 这样写？”
- “这次查询为什么被拦截/修复？”

这些场景共同特点：

- 有明确经营语义。
- 需要指标口径。
- 需要下钻。
- 需要可解释 SQL。
- 需要图表和结论。
- 适合沉淀为评测 case。

### 4.4 最容易失败的场景

短期应避免承诺：

- 任意自然语言都能正确回答。
- 任意数据库 schema 自动理解。
- 任意复杂跨源查询都能生成。
- 完整替代数据分析师。
- 自动给出高置信决策建议。
- 无需业务配置就能长期准确。

这些承诺会把项目拖向不可控范围。

## 5. 目标架构

目标架构不是重写系统，而是让现有能力逐步收敛到清晰的 bounded context。

```mermaid
flowchart TD
    User["业务用户 / 数据负责人"] --> Web["InsightSQL Web 工作台"]
    Web --> API["FastAPI API Layer"]

    API --> QueryRuntime["Query Agent Runtime"]
    QueryRuntime --> Understanding["Understanding"]
    QueryRuntime --> Semantic["Semantic Layer"]
    QueryRuntime --> Planner["Query Planner"]
    QueryRuntime --> SQLEngine["SQL Generation Engine"]
    QueryRuntime --> Safety["SQL Safety Gateway"]
    QueryRuntime --> Execution["Execution Runtime"]
    QueryRuntime --> Viz["Visualization & Insight"]
    QueryRuntime --> Feedback["Feedback Loop"]

    Semantic --> SemanticStore["Semantic Assets Store"]
    SQLEngine --> PromptRegistry["Prompt / Provider Registry"]
    Safety --> Policy["Policy Engine"]
    Execution --> DataSources["Databases / CSV / DuckDB / Warehouses"]
    Viz --> Reports["Report Artifacts"]
    Feedback --> EvalOps["Evaluation & Training Assets"]
    EvalOps --> QueryRuntime
```

### 5.1 后端 bounded context

建议长期边界：

| Context | 职责 | 不应承担 |
| --- | --- | --- |
| `query-agent-runtime` | step graph、trace、tool call、memory、critic、retry。 | 具体 SQL 字符串拼接。 |
| `semantic-layer` | 指标、维度、术语、时间、权限、血缘、版本、发布。 | 具体前端展示逻辑。 |
| `sql-engine` | Query IR、dialect、compiler、LLM fallback、repair hint。 | 权限审批和业务报告。 |
| `safety-policy` | 只读、敏感字段、列权限、行级过滤、成本、审批。 | SQL 生成。 |
| `execution-runtime` | 数据源适配、参数绑定、执行、超时、结果契约。 | 洞察总结。 |
| `visualization-insight` | ChartSpec、chart recommendation、insight、report artifact。 | SQL 安全。 |
| `evalops` | benchmark、holdout、feedback、release scorecard、失败归因。 | 线上业务查询编排。 |

### 5.2 前端目标架构

QueryWorkbench 应成为“可信问数工作台”，而不是聊天窗口。

核心区域：

- 提问区：自然语言、上下文、追问、澄清。
- 语义证据区：命中的指标、维度、术语、时间规则、表字段。
- 计划区：QueryPlan / LogicalPlan / 风险 / 需要审批原因。
- SQL 区：业务 SQL、执行 SQL、参数、权限过滤、可见性控制。
- 执行区：状态、耗时、错误、repair、重试。
- 结果区：数据表、质量检查、空结果解释。
- 图表区：推荐理由、ChartSpec、备选图。
- 洞察区：结论、证据、限制、下一步下钻。
- 反馈区：正确/错误、口径问题、SQL 问题、图表问题、洞察问题。
- 评测区：该问题是否进入 eval candidate。

### 5.3 统一 Contract

后续开发要优先沉淀这些 contract：

```text
SemanticContext
QueryIntent
GroundingEvidence
QueryPlan
LogicalPlan / QueryIR
TraceEvent
ToolCall / ToolResult
SafetyDecision
RepairAttempt
ExecutionResultContract
ChartSpec
InsightReportSpec
FeedbackRecord
EvalCase
```

这些 contract 比新增页面更重要，因为它们决定系统是否可扩展、可评测、可解释。

## 6. Agent 和问数核心能力路线

### 6.1 成熟度模型

| 等级 | 定义 | InsightSQL 状态 |
| --- | --- | --- |
| L0 | 规则 SQL 查询。 | 已超过。 |
| L1 | 单轮 Text-to-SQL。 | 已超过。 |
| L2 | 语义模型 grounding。 | 已具备。 |
| L3 | 可解释查询规划与修复。 | 接近，但需统一 trace/IR/repair。 |
| L4 | 多轮分析 Agent。 | 尚未达到。 |
| L5 | 主动洞察与决策辅助 Agent。 | 远期目标。 |

当前目标不是直接冲 L5，而是把 L3 做扎实，再向 L4 演进。

### 6.2 下一阶段必须补齐的 Agent 协议

建议建立统一运行时协议：

```text
AgentState
TaskPlan
Step
ToolCall
ToolResult
Observation
CriticResult
ClarificationAction
MemoryRecall
RepairPolicy
TraceContract
```

验收标准：

- 每次问数都能生成完整 trace。
- trace 能解释成功和失败。
- evaluation 能直接消费 trace 做失败归因。
- 前端能按业务用户/管理员权限展示不同层级 trace。

### 6.3 多轮能力最小闭环

短期不要做复杂长期记忆，先做会话级上下文：

- 记住上一个问题的指标、维度、时间范围、过滤条件。
- 支持“继续看华东地区”“按品类拆一下”“为什么下降”。
- 当用户修改意图时，明确生成 intent diff。
- 当歧义较高时，提出澄清，而不是强行生成 SQL。

验收标准：

- 至少 20 个多轮经营问题集。
- 每个问题能标注 context carry-over、intent diff、clarification 或 follow-up plan。

## 7. 语义层开发路线

### 7.1 目标

语义层要从配置文件升级为：

```text
Agent-native Semantic Layer
```

它不仅服务 SQL 生成，还要服务：

- 问题理解。
- 指标口径解释。
- 权限过滤。
- SQL 生成。
- 图表推荐。
- 洞察解释。
- 评测 case 生成。
- 用户反馈归因。

### 7.2 最小产品能力

优先补齐：

- 指标解释：名称、业务含义、公式、聚合、时间规则、适用范围。
- 维度解释：字段映射、枚举值、层级关系、可下钻路径。
- 业务术语：同义词、歧义词、领域词。
- 时间规则：本月、近 7 天、同比、环比、财年等。
- 敏感字段：可见性、脱敏策略、审批策略。
- 示例查询：自然语言、QueryPlan、SQL、预期结果。
- 版本管理：diff、rollback、发布说明。
- 质量检查：缺字段、字段漂移、指标依赖断裂。

### 7.3 不要过早做的能力

- 完整多租户语义市场。
- 复杂图数据库式语义知识图谱。
- 通用百库适配。
- 业务用户拖拽建模大平台。

这些是长期能力，不是下一阶段核心。

### 7.4 开发验收标准

- 新增或修改一个指标后，能看到影响的评测 case。
- schema drift 后，系统能提示哪些指标/维度受影响。
- 每次 query 能展示命中的 semantic evidence。
- 语义层能生成 30-50 个候选真实经营问题。

## 8. SQL 生成、安全和修复路线

### 8.1 目标

SQL 链路应拆成四层：

```text
QueryPlan / QueryIR
-> SQL Compiler
-> SQL Safety Gateway
-> Execution / Repair Runtime
```

LLM 不是 SQL 链路 owner，而是 compiler 或 planner 的一个 provider。

### 8.2 Query IR

Query IR 应表达：

- metric。
- dimensions。
- filters。
- time range。
- granularity。
- joins。
- ordering。
- limit。
- comparison。
- drilldown。
- source mapping。
- required permissions。

目标不是一次设计复杂 DSL，而是把最常见经营问数先结构化。

### 8.3 SQL Safety Gateway

Safety Gateway 应统一处理：

- 只读限制。
- 禁止 DDL/DML。
- AST parse。
- SQL 注入风险。
- 表/列白名单。
- 敏感字段。
- 行级过滤。
- 成本限制。
- limit 强制。
- explain / preflight。
- 审批策略。

验收标准：

- 每次拦截都有可读原因。
- 每次放行都有 safety decision。
- 前端能解释“为什么安全/为什么被拦截”。

### 8.4 Repair Loop

Repair 不应只是兜底。它要反哺 compiler 和 semantic layer。

Repair taxonomy：

- schema mismatch。
- unknown column/table。
- ambiguous metric。
- invalid join path。
- dialect error。
- permission denied。
- sensitive field。
- empty result。
- timeout/cost risk。
- aggregation grain mismatch。
- result contract mismatch。

验收标准：

- 高频 repair 原因进入评测报告。
- 高频 repair 能上移为 planning guard 或 compiler guard。
- 每个 repair attempt 有 before/after SQL、原因、置信度、是否成功。

## 9. 可视化、洞察和报告路线

### 9.1 目标

可视化和洞察不应只是结果装饰，而应成为 Agent 输出 artifact。

目标形态：

```text
SQL Result
-> Result Quality Check
-> ChartSpec
-> Chart Recommendation Reason
-> InsightReportSpec
-> Follow-up / Drill-down Suggestions
```

### 9.2 ChartSpec

ChartSpec 应包含：

- chart type。
- x/y/color/series encoding。
- aggregation。
- sorting。
- filters。
- title/subtitle。
- business reason。
- data quality warning。
- SQL/result reference。

验收标准：

- 图表推荐能解释为什么选这个图。
- 图表字段必须来自执行结果。
- 图表和 SQL 结果一致性可校验。
- 至少支持趋势、排行、构成、对比、异常五类经营图表。

### 9.3 InsightReportSpec

建议标准化报告 artifact：

```text
question
business_context
data_sources
semantic_evidence
sql_refs
charts
key_findings
anomalies
possible_causes
limitations
recommended_followups
feedback_hooks
```

优先产品形态：

- 单次问数洞察报告。
- 周报/月报。
- 异常诊断报告。
- 经营复盘报告。

验收标准：

- 每个结论能追溯到数据、SQL 或图表。
- 报告必须包含限制和置信度。
- 用户反馈能标注到具体 finding。

## 10. 评测体系路线

### 10.1 战略定位

评测不是辅助脚本，而是 InsightSQL 的核心护城河。

商业 Copilot 多数是黑盒，开源 SQL agent 多数只强调能跑。InsightSQL 应把评测做成产品能力：

```text
每一次查询、失败、修复、反馈，都能进入持续改进闭环。
```

### 10.2 分层评测体系

建议九层评测：

| 层级 | 评测对象 | 关键指标 |
| --- | --- | --- |
| Understanding Eval | 意图、slot、歧义。 | intent accuracy、slot F1、clarification precision。 |
| Semantic Eval | 指标、维度、术语、时间。 | semantic match、evidence accuracy。 |
| Planning Eval | QueryPlan / LogicalPlan。 | plan completeness、join path correctness。 |
| SQL Eval | SQL 结构与执行。 | execution accuracy、dialect validity、cost。 |
| Safety Eval | 权限和安全。 | block/allow precision、sensitive leakage。 |
| Repair Eval | 修复能力。 | repair success、repair category、regression。 |
| Result Eval | 结果质量。 | row/column contract、empty result handling。 |
| Visualization Eval | 图表质量。 | chart fit、encoding correctness、consistency。 |
| Insight Eval | 业务结论。 | evidence support、hallucination rate、usefulness。 |

### 10.3 数据集路线

必须建立：

- Golden Dataset：稳定回归。
- Real Holdout：真实业务问题。
- Feedback Dataset：线上反馈转化。
- Repair Benchmark：失败和修复 case。
- Multi-turn Benchmark：多轮追问。
- Safety Benchmark：攻击、敏感字段、权限边界。
- Report Benchmark：洞察报告质量。

近期重点不是追求大数据集，而是追求真实、有标签、可归因。

### 10.4 Release Scorecard

每次版本都应输出：

- 总体通过率。
- 各能力层分数。
- 新增失败。
- 修复回归。
- 安全拦截结果。
- chart/insight 质量。
- feedback 转 eval 数量。
- top failure categories。

验收标准：

- 不允许只用 demo 成功证明系统进步。
- 每个重要能力变更必须有对应 eval case。

## 11. 工程治理路线

### 11.1 核心原则

- 不为短期 demo 破坏 contract。
- 不让 LLM provider 渗透到业务核心。
- 不让 SQL 字符串拼接成为长期主路径。
- 不让前端直接理解后端内部细节。
- 不让评测落后于功能。
- 不做没有场景闭环的泛化扩展。

### 11.2 Provider Abstraction

需要统一：

- LLM provider。
- Embedding provider。
- SQL dialect provider。
- Data source adapter。
- Chart renderer adapter。
- Export provider。

但抽象要服务真实变化，不要为了架构漂亮过度设计。

### 11.3 Observability

必须记录：

- request id。
- session id。
- user context。
- semantic version。
- prompt version。
- model/provider。
- query plan。
- SQL version。
- safety decision。
- execution stats。
- repair attempts。
- chart/insight versions。
- feedback status。

这些字段将支撑 eval、debug、audit 和产品信任。

## 12. 开发优先级

### 12.1 P0：必须先做

这些直接决定项目是否有长期差异化：

1. Trace Contract
   - 统一记录 understanding、grounding、planning、SQL、safety、execution、repair、chart、insight。
   - 前端能展示关键 trace。
   - evaluation 能消费 trace。

2. Semantic Context Layer
   - 从配置读取升级为上下文服务。
   - 输出指标解释、维度解释、业务术语、权限、示例查询。
   - 每次 query 绑定 semantic version。

3. Real Evaluation Flywheel
   - 收集 40-100 个真实经营问题。
   - feedback 自动转 eval candidate。
   - release scorecard 固定化。

4. Repair Taxonomy and Benchmark
   - 统一 repair 分类。
   - 建立失败样本。
   - 高频 repair 上移为 guard。

5. Trust-centered QueryWorkbench
   - 展示语义证据、计划、SQL、安全、修复、图表理由、洞察证据。
   - 不是展示日志，而是展示“为什么可信”。

### 12.2 P1：形成产品差异化

1. Multi-turn Context
   - 支持追问、下钻、意图修正、澄清。

2. Report Artifact
   - 标准化洞察报告。
   - 支持周报/月报。

3. User-aware Execution
   - 用户身份贯穿 prompt、SQL、权限、审计、导出。

4. Semantic Onboarding
   - schema profiling。
   - 候选指标/维度。
   - 自动生成评测问题。

5. Visualization Quality
   - ChartSpec 标准化。
   - 图表推荐理由。
   - 图表与结果一致性校验。

### 12.3 P2：中长期扩展

1. Business Analysis Skills
   - 销售分析。
   - 客户分析。
   - 库存分析。
   - 异常归因。
   - 经营月报。

2. Sandboxed Analysis Worker
   - Python/统计/文件分析隔离执行。

3. Lightweight Multi-source
   - SQLite/Postgres/MySQL/DuckDB/CSV。
   - source mapping。

4. Policy Engine
   - 权限、敏感字段、成本、审批统一组合。

5. Multi-tenant Enterprise Readiness
   - 租户隔离。
   - audit。
   - deployment。
   - backup/restore。

## 13. 路线图

### 13.1 0-2 周：夯实基础能力

目标：

```text
让项目从“功能完整”升级为“方向清晰、可评测、可解释”。
```

任务：

- 制定 Trace Contract 文档。
- 制定 Semantic Context 服务边界。
- 梳理 repair taxonomy。
- 固化 release scorecard。
- 选定 30-50 个真实经营问题。
- QueryWorkbench 明确展示语义证据、计划、安全、repair、洞察证据。
- 明确哪些功能暂不做：复杂多源、完整 BI、复杂多租户、大而全 Agent。

验收：

- 任意一个查询能解释它为什么这样理解、这样生成 SQL、这样被放行或修复。
- 评测能指出失败发生在哪个阶段。

### 13.2 1-2 个月：形成可展示、可评测、可迭代的核心产品

目标：

```text
可信经营问数助手成型。
```

任务：

- Semantic Layer 增强指标解释、版本 diff、schema drift 提示。
- Evaluation 建立 capability benchmark。
- Feedback 自动进入 eval candidate。
- SQL repair 高频问题变成 guard。
- ChartSpec 和 InsightReportSpec 稳定。
- 形成 1-2 个可复现经营报告模板。
- 多轮追问支持下钻和意图修正。

验收：

- 可以稳定演示 10-15 个经营问数场景。
- 每个场景都有 trace、SQL、安全、图表、洞察、反馈和评测结果。

### 13.3 3-6 个月：形成有差异化的智能问数平台

目标：

```text
从 Text-to-SQL 系统进入数据分析 Agent 雏形。
```

任务：

- 引入 Agent runtime：tool call、observation、critic、retry。
- 上线 3-5 个经营分析 skills。
- 支持轻量多源：Postgres/MySQL/SQLite/DuckDB/CSV。
- 语义 onboarding 能生成候选指标、术语和问题。
- Repair Benchmark 持续运行。
- Insight Report 能支持异常诊断和下钻建议。

验收：

- 系统能完成多步分析任务，而不只是生成一次 SQL。
- 失败可归因，修复可追踪，反馈可进入下一轮改进。

### 13.4 6-12 个月：向企业级数据智能平台演进

目标：

```text
具备真实产品化雏形。
```

任务：

- Semantic Layer 平台化。
- Policy Engine 统一权限、安全、成本、审批。
- 多租户和部署运维完善。
- Report/Dashboard Builder 稳定。
- Online feedback flywheel 成熟。
- Trace-based regression 成为发布门禁。
- 支持企业私有部署和审计。

验收：

- 能服务一个真实中小企业经营数据集。
- 有稳定问题池、语义资产、评测报告、反馈闭环和部署手册。

## 14. 反方向清单

以下方向短期不要投入过多：

| 方向 | 为什么不优先 |
| --- | --- |
| 完整拖拽 BI | 成本高，差异化弱，成熟竞品太强。 |
| 追求 100+ 数据源 | 复杂度极高，当前价值不明显。 |
| 只优化 prompt | 没有语义和评测，准确率不可持续。 |
| 只看 SQL 字符串相似度 | 不能代表业务答案正确。 |
| 过早做复杂多租户 | 会拖慢核心问数能力。 |
| 大而全 Agent 平台 | 会失去经营场景聚焦。 |
| 把决策建议讲太满 | 没有诊断证据前容易产生误导。 |
| 只做漂亮 dashboard | 会浪费语义、SQL 安全、repair 和评测资产。 |

## 15. 开发验收总标准

未来每个重要功能都应回答五个问题：

1. 它是否增强了可信问数主链路？
2. 它是否沉淀为语义、trace、评测或反馈资产？
3. 它是否能被前端解释给用户？
4. 它是否有对应 eval case？
5. 它是否避免把项目拉回普通 ChatBI / 低配 BI？

如果一个功能不能回答这些问题，应降低优先级。

## 16. 三视角价值与落地校准

本节从用户、产品经理、开发工程师三个视角重新审查前文优化点，确保它们不仅有战略前瞻性，也能转化为需求和工程任务。

### 16.1 用户视角：这些优化为什么有真实价值

InsightSQL 的用户不只有一个角色。不同用户关心的不是同一件事。

| 用户角色 | 真实痛点 | 对优化点的价值判断 |
| --- | --- | --- |
| 企业老板/经营负责人 | 想快速知道经营变化、原因和下一步动作，不想看 SQL。 | `Report Artifact`、洞察证据、异常诊断最有价值。 |
| 运营/销售/财务人员 | 经常临时问数，不会 SQL，也不确定指标口径。 | 语义层、澄清、多轮追问、图表解释最有价值。 |
| 数据分析师 | 不怕 SQL，怕重复解释口径、反复改报表、无法复用问题。 | Semantic Context、QueryPlan、评测 case、报告模板最有价值。 |
| 数据负责人/管理员 | 关心权限、安全、审计、指标一致性和系统可控。 | SQL Safety Gateway、Policy Engine、trace、audit 最有价值。 |
| 企业 IT/实施人员 | 关心部署、数据源接入、问题定位、可维护性。 | contract、observability、semantic onboarding、release scorecard 最有价值。 |
| 教学/答辩/科研评审 | 关心系统性、研究深度、可解释过程和评测证据。 | trace-based evaluation、repair benchmark、Agent runtime 最有价值。 |

从用户角度看，最有前瞻性的不是“生成 SQL 更快”，而是：

```text
让业务用户敢用，
让数据负责人敢放权，
让分析师愿意复用，
让系统失败时能解释和改进。
```

因此，P0 优化点的用户价值排序应为：

1. Trust-centered QueryWorkbench
   - 用户能看到系统为什么这样回答。
   - 价值：降低不信任感。

2. Semantic Context Layer
   - 用户能理解指标口径，不再依赖口头约定。
   - 价值：减少“同名不同义”的经营混乱。

3. SQL Safety / Policy / Audit
   - 管理员能控制谁能看什么、系统做了什么。
   - 价值：让系统有进入真实企业的条件。

4. Report Artifact
   - 老板和业务团队拿到的是可阅读经营结论，而不是一张表。
   - 价值：从工具变成经营交付物。

5. Evaluation Flywheel
   - 用户反馈不是消失在表单里，而是变成系统变好的证据。
   - 价值：系统越用越贴合企业语义。

用户视角的风险：

- 如果 trace 做成工程日志，普通用户不会看。
- 如果语义配置成本太高，中小企业不会维护。
- 如果报告只会总结表面数字，没有证据链，会被认为是大模型套话。
- 如果权限和敏感字段不可信，企业不会接入真实数据。

用户视角的验收标准：

- 普通业务用户能在 3 分钟内完成一次问数、看图、读结论、继续追问。
- 数据负责人能解释一次查询为什么被允许或拦截。
- 老板能从报告中看到结论、证据、限制和下一步问题。
- 用户反馈能在下一次评测报告中体现。

### 16.2 产品经理视角：这些优化如何变成可落地需求

产品经理视角要把战略能力拆成可交付需求，而不是停留在“建设语义层”“增强 Agent”这类抽象表述。

### 16.2.1 产品主线

产品主线应收敛为三个连续阶段：

| 阶段 | 产品目标 | 主要用户价值 |
| --- | --- | --- |
| 第一阶段：可信问数工作台 | 把一次问数过程讲清楚。 | 让用户敢相信一次回答。 |
| 第二阶段：语义经营分析助手 | 把指标、口径、下钻、多轮追问做稳定。 | 让用户能连续分析一个经营问题。 |
| 第三阶段：自动经营报告与反馈闭环 | 把问数沉淀为报告、评测和改进资产。 | 让系统变成可持续交付的数据产品。 |

### 16.2.2 P0 需求拆解

| 能力 | 产品需求 | 用户故事 | 验收标准 |
| --- | --- | --- | --- |
| Trace Contract | 查询过程可视化。 | 作为业务用户，我想知道系统为什么这样回答，以便判断能不能信。 | 页面展示理解、语义命中、计划、SQL、安全、执行、修复、洞察摘要。 |
| Semantic Context | 指标口径解释。 | 作为运营，我想知道“销售额”怎么算，以免理解错。 | 每个命中指标都能展示公式、字段来源、时间规则和限制。 |
| Safety Gateway | 查询风险提示。 | 作为管理员，我想知道查询为什么被拦截，以便调整权限或问题。 | 拦截原因可读，包含敏感字段/权限/危险 SQL/成本等分类。 |
| Repair Benchmark | 修复过程展示。 | 作为分析师，我想知道系统改了什么 SQL，以便判断修复是否合理。 | repair attempt 展示错误、修复前后差异、修复结果。 |
| Report Artifact | 一键生成洞察报告。 | 作为老板，我想直接看经营结论和证据，而不是自己读表。 | 报告包含问题、图表、关键发现、证据、限制、下一步建议。 |
| Evaluation Flywheel | 反馈进入评测。 | 作为产品负责人，我想知道用户反馈是否推动系统变好。 | feedback 可转 eval candidate，并出现在 release scorecard。 |

### 16.2.3 需求优先级判断

优先级不能按“技术酷不酷”排，而应按四个维度排：

```text
用户信任提升
+ 产品差异化
+ 工程可控性
+ 能否沉淀资产
```

因此产品优先级应是：

1. 查询过程可信展示。
2. 指标口径解释和语义证据。
3. SQL 安全和权限解释。
4. 反馈到评测闭环。
5. 报告 artifact。
6. 多轮追问和下钻。
7. 经营分析 skills。
8. 多源接入和沙箱分析。

### 16.2.4 产品经理必须克制的需求

短期不要把需求写成：

- “支持所有自然语言问题。”
- “自动生成任意 dashboard。”
- “支持所有数据库。”
- “自动给出决策建议。”
- “接入企业所有数据源。”
- “做成类似 Power BI 的完整 BI 平台。”

这些需求没有明确边界，会把研发拖入不可控范围。

产品需求应改写为：

- 支持 30-50 个高频经营问题。
- 支持销售、客户、库存、毛利等有限主题。
- 支持 SQLite/Postgres/MySQL/DuckDB/CSV 等轻量数据源。
- 支持带证据的经营结论和下一步追问。
- 支持固定模板的周报/月报。

### 16.2.5 产品验收方式

每个阶段都要有 demo script 和 eval script。

第一阶段验收：

- 10 个单轮问数场景。
- 每个场景展示 trace、SQL、安全、图表、洞察、反馈。

第二阶段验收：

- 10 个多轮追问场景。
- 每个场景包含下钻、意图修正或澄清。

第三阶段验收：

- 3 个经营报告模板。
- 1 个 feedback -> eval -> scorecard 的闭环演示。

### 16.3 开发工程师视角：这些优化如何真正落地

工程师视角要回答三个问题：

```text
边界是否清楚？
数据结构是否稳定？
是否能渐进式实现？
```

### 16.3.1 不建议大重构

当前项目已经有较完整主链路，不应推倒重来。下一阶段应采用“外壳稳定、内部替换”的方式：

- 先定义 contract。
- 再让现有 orchestrator 输出 contract。
- 再逐步把内部逻辑迁移到更清晰的 service/runtime。
- 最后再考虑 Agent runtime 替换线性编排。

这比直接重写 `QueryAnalysisOrchestrator` 或 SQL engine 更稳。

### 16.3.2 工程落地顺序

推荐开发顺序：

1. 定义 `TraceEvent`
   - 先覆盖现有 pipeline event。
   - 不改变业务流程，只补齐结构字段。

2. 定义 `SemanticContext`
   - 包装现有 `SemanticConfig`。
   - 输出指标、维度、术语、权限、示例和版本。

3. 定义 `SafetyDecision`
   - 统一 SQL safety 输出。
   - 包含 allow/block、reason、policy、visible_to_user。

4. 定义 `RepairAttempt`
   - 统一 preflight/runtime repair 记录。
   - 包含 category、before/after、success、hint。

5. 定义 `InsightReportSpec`
   - 包装现有 insight/chart 结果。
   - 先不做复杂报告编辑器。

6. 修改 QueryWorkbench
   - 消费结构化 trace。
   - 按角色展示业务摘要或技术细节。

7. 修改 evaluation
   - 直接消费 trace。
   - 输出失败阶段和能力分数。

### 16.3.3 建议的最小工程切片

第一刀不要做“完整 Agent runtime”，而做：

```text
Query Trace Contract MVP
```

包含：

- `trace_id`
- `session_id`
- `stage`
- `status`
- `input_summary`
- `output_summary`
- `evidence_refs`
- `risk_flags`
- `duration_ms`
- `visible_level`
- `error`

收益：

- 不改变核心业务逻辑。
- 前端可立即展示。
- evaluation 可立即复用。
- 后续 Agent runtime 可继承。

第二刀：

```text
Semantic Context MVP
```

包含：

- `semantic_version`
- `matched_metrics`
- `matched_dimensions`
- `matched_terms`
- `time_rules`
- `sensitive_fields`
- `role_policies`
- `example_queries`
- `schema_warnings`

第三刀：

```text
Evaluation Flywheel MVP
```

包含：

- feedback -> eval candidate。
- trace -> failure attribution。
- release scorecard -> capability breakdown。

### 16.3.4 工程风险和控制

| 风险 | 可能后果 | 控制方式 |
| --- | --- | --- |
| 一次性重写 runtime | 主链路不稳定，功能回归。 | 先 contract 后替换。 |
| trace 字段过细 | 前端和评测难以消费。 | 先做 stage-level trace，再补 step-level。 |
| Semantic Layer 设计过大 | 长期建模项目吞掉问数主线。 | 从现有 demo semantic config 包装起步。 |
| Report Builder 过早复杂化 | 变成另一个 BI 画布。 | 先做 report artifact，不做拖拽编辑器。 |
| 多源接入过早扩张 | dialect、权限、性能问题爆炸。 | 先支持轻量数据源和 source mapping。 |
| Agent runtime 过早自由化 | 工具调用不可控，难评测。 | 先限定 tools 和 task types。 |

### 16.3.5 工程验收标准

每个开发切片必须满足：

- 有 contract schema。
- 有后端单元/集成测试。
- 有前端最小展示或消费。
- 有 evaluation case。
- 有失败样例。
- 有契约变更准入与退役策略。

这能保证优化不是“战略口号”，而是能被工程系统接住。

### 16.4 三视角共同结论

从三个视角看，最应该先做的不是更多功能，而是可信闭环：

```text
用户需要可信答案。
产品需要可定义需求。
工程需要稳定 contract。

三者交集就是：
Trace Contract + Semantic Context + Safety Decision + Evaluation Flywheel。
```

因此，下一阶段真正的开发起点应是：

```text
用最小工程切片把每一次问数变成可解释、可评测、可反馈的结构化过程。
```

这件事完成后，后续的多轮 Agent、报告生成、经营 skills、多源接入才有可靠基础。

## 17. 终审加固清单

本节是实施前的最后一轮战略审查。结论是：主方向不需要推翻，但必须补强若干“落地门槛”和“创新抓手”，否则后续代码实施容易变成局部功能开发，而不是产品能力升级。

### 17.1 当前方案已经正确的部分

以下判断应保持，不建议动摇：

- 不做普通 ChatBI。
- 不做低配 BI。
- 不把 LLM SQL 生成当核心护城河。
- 把语义层、SQL 安全、trace、repair、评测和反馈作为主线。
- 采用 contract-first、渐进式落地，而不是大重构。
- 优先服务中文中小企业经营问数场景。

这些方向与当前商业趋势和开源趋势一致。2026 年的 AI BI 和 agentic analytics 生态已经非常明确：语义层、治理、评测、反馈、权限和可解释执行正在成为核心基础设施，而不是可选增强。

### 17.2 当前方案还应补强的六个点

#### 17.2.1 第一公里：语义 onboarding 必须提前

当前文档已提到 Semantic Onboarding，但还不够前置。对中小企业来说，最难的不是点开问数框，而是：

- 数据源怎么接。
- 表字段是什么意思。
- 指标怎么定义。
- 谁确认口径。
- 哪些字段不能问。
- 系统如何从零生成第一批可问问题。

因此，语义 onboarding 应从 P1 前移到 P0.5，作为 Trace Contract 之后的第一批落地能力。

最小闭环：

```text
连接数据源
-> schema profile
-> 候选指标/维度/术语
-> 人工确认口径
-> 生成示例问题
-> 生成初始 eval cases
```

验收标准：

- 新接入一个 demo 数据源后，系统能提出候选指标和候选问题。
- 用户可以确认/拒绝候选指标。
- 被确认的指标自动进入 semantic context 和评测候选池。

#### 17.2.2 信任体验：trace 不能做成工程日志

Trace Contract 是对的，但如果前端直接展示工程日志，普通用户不会觉得可信，只会觉得复杂。

应采用三层解释：

| 层级 | 面向对象 | 展示内容 |
| --- | --- | --- |
| 业务解释 | 普通业务用户、老板 | 我理解了什么、用了哪个指标、结论依据是什么、下一步能问什么。 |
| 分析解释 | 分析师、数据负责人 | 指标口径、过滤条件、维度、SQL 摘要、图表推荐理由。 |
| 技术解释 | 管理员、开发者 | 完整 trace、SQL、policy、repair、执行错误、耗时、模型版本。 |

新增要求：

- 每个 trace event 都要有 `user_summary` 和 `technical_detail`。
- 前端默认展示业务解释，技术细节折叠。
- SQL 对普通用户可隐藏，对管理员和分析师可见。

验收标准：

- 普通业务用户不需要看 SQL，也能判断答案是否可信。
- 管理员可以展开完整 trace 复盘问题。

#### 17.2.3 安全与成本边界：必须作为 P0 门禁

当前文档强调 SQL Safety，但还应明确 LLM 数据外发、成本、速率和隐私边界。

必须进入 P0 的策略：

- LLM data minimization：prompt 中只能包含必要 schema、语义和样例，不外发原始敏感数据。
- Prompt audit：记录 prompt version、provider、发送的数据类型，但不记录密钥和敏感原文。
- Cost budget：每次查询记录 token、模型、重试次数和估算成本。
- Rate limit：按用户/租户限制高成本问数。
- Export policy：导出数据和报告必须受权限控制。
- Secret boundary：任何 trace、report、eval artifact 不得写入密钥、连接串、个人联系方式等敏感信息。

验收标准：

- 任意一次查询都能回答：发给了哪个模型、发了什么类型的数据、花费多少、是否包含敏感字段。
- 安全策略失败时默认拒绝，而不是默认放行。

#### 17.2.4 发布门禁：当前真实评测资产不足，不能跳过

现有报告显示：

- real holdout 目标 40 条，当前 approved 5 条，仍缺 35 条。
- runtime feedback 目标 50 条，当前 1 条，仍缺 49 条。
- release scorecard 状态为 `attention`。
- 当前 real holdout source pool 仍不足，不能用 demo/synthetic 结果证明真实泛化。

因此，后续任何“能力提升”都不能只看 demo 演示。

实施前门禁：

```text
没有真实问题池 -> 不宣称准确率提升。
没有 eval case -> 不合并关键能力改动。
没有 failure attribution -> 不宣称 repair 能力提升。
没有 feedback 闭环 -> 不宣称越用越准。
```

最低发布标准：

- 真实经营问题不少于 40 条。
- runtime feedback 不少于 50 条。
- 至少覆盖 10 个多轮问题。
- 至少覆盖 20 个安全/权限/敏感字段 case。
- 至少覆盖 20 个 repair case。

#### 17.2.5 产品运营闭环：需要 North Star 和分层指标

文档已经讲评测，但还缺产品运营指标。真实产品不能只看 SQL 准确率，还要看用户是否愿意继续用。

建议 North Star：

```text
被用户确认有用的可信经营答案数量
```

配套指标：

- Question Activation Rate：用户首次成功问数率。
- Trusted Answer Rate：用户确认可信的答案占比。
- Clarification Success Rate：澄清后成功回答占比。
- Follow-up Rate：用户继续追问占比。
- Report Adoption Rate：报告被打开/导出/复用占比。
- Feedback Conversion Rate：反馈转 eval case 占比。
- Unsafe Query Block Precision：安全拦截准确率。
- Semantic Coverage：真实问题命中的指标/维度覆盖率。

验收标准：

- 每个版本不只输出技术 scorecard，也输出产品使用 scorecard。
- 产品经理可以根据指标决定下一轮优先级，而不是凭感觉排期。

#### 17.2.6 实施路径：需要“决策记录”和“能力开关”

后续进入代码实施后，架构会不断演进。必须避免今天的战略判断在代码里变成隐性决策。

建议补强：

- 每个关键 contract 写 ADR。
- 每个 P0 能力有 feature flag。
- 旧接口有 deprecated policy。
- eval gate 和 release gate 固定进入 CI 或交付脚本。
- 重要 prompt、semantic config、policy config 都要有版本号。

验收标准：

- 能回答“为什么这么设计”。
- 能灰度打开/关闭新能力。
- 能回滚语义和 prompt 版本。

### 17.3 更好的创新点

这些不是短期 P0，但可以作为后续展示、科研和产品差异化的亮点。

#### 17.3.1 Answer Trust Score

为每次回答生成可信度分解，而不是一个模糊 confidence：

```text
Answer Trust Score =
semantic evidence confidence
+ SQL safety confidence
+ execution/result quality
+ chart consistency
+ insight evidence support
+ historical eval performance
```

价值：

- 普通用户能理解答案可信度。
- 管理员能看到风险来源。
- 评测系统能量化能力变化。

#### 17.3.2 Query Flight Recorder

把每次问数当作一次可回放的飞行记录：

- 输入问题。
- 语义版本。
- prompt 版本。
- 模型版本。
- QueryPlan。
- SQL。
- safety decision。
- execution result contract。
- repair attempts。
- chart/insight。
- feedback。

价值：

- 问题复盘。
- 回归测试。
- 教学展示。
- 线上事故定位。

#### 17.3.3 Semantic Drift Detector

不仅检测 schema drift，还检测业务语义漂移：

- 指标公式变了。
- 业务术语含义变了。
- 用户频繁纠正某个指标。
- 某个字段枚举值分布变化。
- 某类问题突然频繁失败。

价值：

- 让语义层从静态配置升级为活资产。
- 形成企业数据契约的雏形。

#### 17.3.4 Evidence-anchored Narrative BI

让报告中的每一句关键结论都有证据锚点：

```text
结论 -> 图表 -> SQL -> 结果单元格 -> 语义指标
```

价值：

- 避免大模型空洞总结。
- 提高老板和数据负责人的信任。
- 适合答辩展示。

#### 17.3.5 Scenario Packs

把经营场景封装成包：

- 销售经营包。
- 客户复购包。
- 库存周转包。
- 毛利分析包。
- 门店经营包。

每个包包含：

- semantic template。
- sample questions。
- charts。
- reports。
- eval cases。
- repair cases。

价值：

- 课程展示更完整。
- 真实产品化更容易交付。
- 后续可扩展为行业模板。

#### 17.3.6 Human-in-the-loop Semantic Memory

不要做自由漂移的长期记忆，而要做可审核的业务记忆：

- 用户纠正口径。
- 数据负责人确认。
- 写入 semantic examples。
- 进入 eval cases。
- 下次查询作为 evidence。

价值：

- 让“越用越准”可治理。
- 避免不可控记忆污染。

### 17.4 备选方案审查

为避免路径依赖，重新审查三种可能方案。

| 方案 | 内容 | 优点 | 风险 | 结论 |
| --- | --- | --- | --- | --- |
| 方案 A：先做完整 Agent Runtime | 直接引入 tool call、planner、critic、memory。 | 技术上漂亮，展示 Agent 感强。 | 风险大，容易破坏主链路，评测跟不上。 | 不推荐作为第一步。 |
| 方案 B：先做完整 Semantic Layer 平台 | 先建设指标中心、血缘、发布、权限。 | 长期正确，资产价值高。 | 容易变成建模平台，问数体验慢。 | 不推荐单独优先。 |
| 方案 C：先做可信问数闭环 | Trace + Semantic Context + SafetyDecision + Evaluation Flywheel。 | 用户可感知，工程可渐进，评测可闭环。 | 短期不够炫，但最稳。 | 最推荐。 |

最终推荐仍是方案 C。

### 17.5 实施前最终门槛

进入代码实施前，必须把第一阶段拆成非常明确的工程任务。建议第一阶段只做四件事：

```text
1. TraceEvent Contract MVP
2. SemanticContext MVP
3. SafetyDecision / RepairAttempt 统一输出
4. Evaluation Flywheel MVP
```

第一阶段不要做：

- 完整 Agent runtime。
- 完整语义层平台。
- 完整 dashboard builder。
- 大规模多源。
- 自动决策建议。
- 长期记忆。

第一阶段成功标准：

- 一次问数可完整追踪。
- 一次失败可归因。
- 一次反馈可进入 eval。
- 一个指标可解释。
- 一个安全拦截可说明。

### 17.6 终审结论

这轮从头审查后，最终方向应进一步收敛为：

```text
不要先追求更聪明的 Agent，
先追求更可信、可解释、可评测的问数闭环。
```

真正的引路灯不是“做更多智能功能”，而是：

```text
可信答案
可解释过程
可治理语义
可控执行
可回放 trace
可评测改进
可交付报告
```

只要后续代码实施围绕这七个词展开，方向就是正确的。

## 18. 最终建议

InsightSQL 下一阶段最重要的任务不是继续扩功能，而是把已有能力组织成一个可信系统。

最应该推进的五件事：

```text
1. Trace Contract：让每次问数过程可解释。
2. Semantic Context Layer：让语义成为核心资产。
3. Evaluation Flywheel：让真实问题和反馈驱动进化。
4. Repair Benchmark：让失败变成系统能力。
5. Report Artifact：让问数结果变成可交付经营洞察。
```

这五件事完成后，InsightSQL 才能真正从“功能完整的 Text-to-SQL 项目”升级为“有差异化的智能经营问数平台”。

## 19. 参考来源

商业产品与平台：

- Power BI Copilot：<https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-introduction>
- Tableau Next：<https://www.tableau.com/products/tableau-next>
- ThoughtSpot Spotter：<https://www.thoughtspot.com/product/agents/spotter>
- Snowflake Cortex Analyst：<https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst>
- Databricks AI/BI：<https://docs.databricks.com/aws/en/ai-bi/>
- Looker Conversational Analytics：<https://docs.cloud.google.com/looker/docs/conversational-analytics-overview>
- Amazon QuickSight Generative BI：<https://docs.aws.amazon.com/quick/latest/userguide/quicksight-gen-bi.html>
- 阿里云 Quick BI 小Q：<https://help.aliyun.com/zh/quick-bi/user-guide/user-guide-for-smart-q-a>
- FineBI ChatBI：<https://help.fanruan.com/finebi/doc-view-2580.html>

开源项目与研究：

- WrenAI：<https://github.com/Canner/WrenAI>
- Vanna：<https://github.com/vanna-ai/vanna>
- DB-GPT：<https://github.com/eosphoros-ai/DB-GPT>
- Dataherald：<https://github.com/Dataherald/dataherald>
- Chat2DB：<https://github.com/OtterMind/Chat2DB>
- PandasAI：<https://github.com/sinaptik-ai/pandas-ai>
- MindsDB Query Engine：<https://github.com/mindsdb/engine>
- Cube：<https://github.com/cube-js/cube>
- Evidence：<https://github.com/evidence-dev/evidence>
- Metabase：<https://github.com/metabase/metabase>
- Apache Superset：<https://github.com/apache/superset>
- SQLCoder：<https://github.com/defog-ai/sqlcoder>
- Defog SQL Eval：<https://github.com/defog-ai/sql-eval>
- Spider：<https://github.com/taoyds/spider>
- Spider 2.0：<https://github.com/xlang-ai/Spider2>
- BIRD Benchmark：<https://bird-bench.github.io/>
- BIRD-CRITIC：<https://bird-critic.github.io/>
- DataMind：<https://github.com/zjunlp/DataMind>
- Bird-Interact：<https://arxiv.org/html/2510.05318v1>
- MotherDuck AI semantic layer discussion：<https://motherduck.com/blog/oops-maybe-we-do-need-semantic-layers/>
- Microsoft Fabric semantic layers：<https://community.fabric.microsoft.com/t5/Power-BI-Updates-Blog/Semantic-Layers-The-foundation-of-enterprise-AI/ba-p/5173921>
