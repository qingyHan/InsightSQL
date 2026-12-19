# 项目启动与运行指南

本文档用于本地启动 InsightSQL。当前主要开发环境是 Windows；Linux/macOS 入口继续保留。

## 1. 项目定位与运行边界

InsightSQL 是带语义治理、审批、安全执行、图表洞察和反馈闭环的对话式 Text-to-SQL 平台。一次查询分为“理解与 SQL 草案”和“审批后执行”两个事务阶段。根因调查/DiagBench 当前是离线探索线，尚未接入查询工作台和在线 API。

运行时依赖由这些文件负责：

- Python 3.12+ 与后端依赖：`apps/api/pyproject.toml`、`apps/api/uv.lock`；
- Node.js 20+ 与前端依赖：`apps/web/package.json`、`apps/web/package-lock.json`；
- PostgreSQL、Redis、MySQL：`infra/docker/docker-compose.yml`；
- 环境变量说明：根目录 `.env.example`。

不要在 Windows 上复用从 macOS 复制来的 `.venv` 或 `node_modules`。其中的可执行文件、符号链接和原生扩展不兼容，必须在 Windows 本机重建。

## 2. Windows 首次准备

在仓库根目录使用 PowerShell 7：

```powershell
python --version
node --version
docker compose version

python -m pip install uv
uv sync --project apps/api --extra dev

Set-Location apps/web
npm ci
Set-Location ../..
```

当前 Windows 主开发环境应启动 Docker Desktop，并用 PostgreSQL + Redis + MySQL 真实依赖完成验收。未启动容器时，本地启动脚本仍可降级为 SQLite + memory/thread runtime；该模式仅适合临时 UI 和基础查询链开发，不能作为企业栈验收结果。

## 3. Windows 启动与停止

启动 API、Vite，并在容器可用时启动依赖服务和初始化 demo 数据：

```powershell
pwsh -File tools/dev/start_local_stack.ps1
```

访问：

- 前端：`http://127.0.0.1:5173`
- 后端健康检查：`http://127.0.0.1:8000/health`
- API：`http://127.0.0.1:8000/api`
- 日志：`runtime/logs/`

停止本地 API 和 Vite：

```powershell
pwsh -File tools/dev/stop_local_stack.ps1
```

如果只需要单独启动服务：

```powershell
$env:PYTHONPATH = "apps/api;."
uv run --project apps/api python -m uvicorn app.main:app --app-dir apps/api --reload --port 8000

Set-Location apps/web
npm run dev
```

只启动完整容器栈：

```powershell
docker compose -f infra/docker/docker-compose.yml up --build
docker compose -f infra/docker/docker-compose.yml down
```

本地 `hybrid` 认证且 `INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET` 为空时，容器 Nginx 不注入代理身份头，由后端使用显式开发回退身份；一旦配置共享密钥，Nginx 会携带签名代理身份。生产环境必须使用 `proxy` 模式并配置非空密钥。

## 4. Windows 验证

Windows 不要求安装 GNU Make。以下脚本执行与 `make batch0-verify` 等价的结构守卫、测试治理、lint、mypy、OpenAPI、Python 语法、后端测试、前端测试和构建：

```powershell
pwsh -File tools/dev/verify_windows.ps1
```

窄范围验证示例：

```powershell
uv run --project apps/api pytest apps/api/tests/unit/domain/investigation -q

Set-Location apps/web
npm run lint
npm run check:types
npm test -- --run
npm run build
```

`npm run check:types` 使用 Node 临时目录与二进制比较，不依赖 Unix `/tmp` 或 `diff`。

## 5. Linux/macOS 入口

```bash
uv sync --project apps/api --extra dev
cd apps/web && npm ci && cd ../..

make api-dev
make web-dev
make podman-up
make batch0-verify
```

也可直接使用 `tools/dev/start_local_stack.sh` 和 `tools/dev/stop_local_stack.sh`。macOS 专用的 `tools/dev/start_local_services.sh` 仍仅用于本机安装在 `/usr/local` 下的 PostgreSQL/Redis，不是 Windows 入口。

## 6. Demo 初始化与验收链路

容器服务健康后，管理员可调用：

```text
POST /api/datasources/demo-enterprise-bootstrap-runs
```

推荐验收：

1. 打开 Query Workbench 并选择演示数据源；
2. 输入“上个月各门店营收和毛利对比如何”；
3. 观察理解、grounding、计划、SQL 草案和审批状态；
4. 批准后检查执行结果、图表、洞察和 evidence；
5. 若失败，检查 repair attempt、role scope、schema drift 和 empty result 诊断。

## 7. 重要限制

- `tools/dev/full_verify.py` 会刷新评测/交付产物，日常小改动不要默认执行；
- `diagbench-baseline` 会调用远程 LLM API，需显式配置密钥并确认成本；
- SQLite fallback 不验证 Redis 跨实例事件、外部数据库和多实例任务恢复；
- `.env` 含本地秘密，不应提交或复制到日志和文档。
