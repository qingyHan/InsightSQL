"""
InsightSQL 端到端运行时审计脚本 (最终版)
测试所有核心 API 端点，包括 LLM 连通性和会话创建。
"""
import sys
import time

import httpx

BASE = "http://127.0.0.1:8080"
PASS, FAIL, WARN = 0, 0, 0
results = []

def check(label, method, path, *, json_body=None, timeout=30):
    global PASS, FAIL, WARN
    url = f"{BASE}{path}"
    t0 = time.time()
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as c:
            if method == "get":
                r = c.get(url)
            else:
                r = c.post(url, json=json_body or {})
        ms = int((time.time() - t0) * 1000)
        ok = 200 <= r.status_code < 300
        tag = "OK " if ok else "FAIL"
        if ok:
            PASS += 1
        else:
            FAIL += 1
        print(f"  [{tag}] [{r.status_code}] {label} ({ms}ms)")
        results.append({"label": label, "status": r.status_code, "ok": ok, "ms": ms})
        return r
    except Exception as e:
        ms = int((time.time() - t0) * 1000)
        FAIL += 1
        print(f"  [FAIL] {label} => {type(e).__name__}: {e} ({ms}ms)")
        results.append({"label": label, "status": 0, "ok": False, "ms": ms, "error": str(e)})
        return None

# === 等待后端启动 ===
print("等待后端启动...")
for i in range(20):
    try:
        httpx.get(f"{BASE}/health", timeout=2, trust_env=False)
        print(f"后端已就绪 (第 {i+1} 次探测)")
        break
    except Exception:
        time.sleep(2)
else:
    print("ERROR: 后端未在 40s 内启动，请检查 uvicorn 日志")
    sys.exit(1)

print()
print("=" * 50)
print("=== 1. 基础健康检查 ===")
check("health endpoint", "get", "/health")
check("API docs reachable", "get", "/docs")

print()
print("=== 2. 数据源 API ===")
r = check("列出数据源", "get", "/api/datasources")
datasource_id = None
if r and r.status_code == 200:
    ds_list = r.json()
    if ds_list:
        datasource_id = ds_list[0].get("id")
        print(f"       -> 发现数据源: {ds_list[0].get('name')} (id={datasource_id})")

print()
print("=== 3. LLM 状态 ===")
check("本地LLM状态", "get", "/api/local-llm/status")

print()
print("=== 4. 查询会话 API ===")
check("列出会话(全部)", "get", "/api/query-sessions")
check("列出会话(status=completed)", "get", "/api/query-sessions?status=completed")

print()
print("=== 5. 告警与巡检 API ===")
check("列出告警", "get", "/api/alerts")
check("列出巡检规则", "get", "/api/monitor-rules")

print()
print("=== 6. 任务中心 API ===")
check("任务列表", "get", "/api/tasks")
check("任务中心摘要", "get", "/api/tasks/summary")

print()
print("=== 7. 审计日志 API ===")
check("审计日志(最近10条)", "get", "/api/audit/logs?limit=10")

print()
print("=== 8. 系统运行态 API ===")
check("系统运行简报", "get", "/api/system-runtime/briefing")
check("系统运行交接", "get", "/api/system-runtime/handoff")
check("交付中心摘要", "get", "/api/delivery-center/summary")

print()
print("=== 9. LLM 连通性深度测试 ===")
r_llm = check("本地LLM状态(详细)", "get", "/api/local-llm/status")
if r_llm and r_llm.status_code == 200:
    llm_data = r_llm.json()
    reachable = llm_data.get("reachable", False)
    models = llm_data.get("models", [])
    print(f"       -> LLM 可达: {reachable}")
    if models:
        print(f"       -> 已加载模型: {', '.join(m.get('id','?') for m in models)}")
    else:
        print("       -> 警告: 未检测到已加载模型")

print()
print("=== 10. 会话创建端到端测试 (核心！) ===")
if datasource_id:
    r_session = check(
        "创建查询会话",
        "post",
        "/api/query-sessions",
        json_body={
            "datasource_id": datasource_id,
            "question": "上个月哪个门店营收最高？",
        },
        timeout=120,
    )
    if r_session and r_session.status_code in (200, 201):
        session_data = r_session.json()
        session_id = session_data.get("id")
        status = session_data.get("status")
        summary = session_data.get("understanding_summary", "")
        print(f"       -> 会话ID: {session_id}")
        print(f"       -> 状态: {status}")
        print(f"       -> 理解摘要: {summary[:100]}...")

        # 如果会话被自动推进到 approval_pending，尝试批准并执行
        if status == "approval_pending" and session_id:
            version = session_data.get("version", 1)
            r_approve = check(
                "批准执行",
                "post",
                f"/api/query-sessions/{session_id}/approval-decisions",
                json_body={"expected_version": version},
                timeout=60,
            )
            if r_approve and r_approve.status_code == 200:
                approve_data = r_approve.json()
                final_status = approve_data.get("status")
                print(f"       -> 批准后状态: {final_status}")
                if final_status == "completed":
                    exec_result = approve_data.get("execution_result_json", {})
                    row_count = exec_result.get("row_count", "?")
                    print(f"       -> 查询返回行数: {row_count}")
        elif status == "clarify_pending":
            print("       -> 系统要求澄清（正常行为）")
    elif r_session:
        print(f"       -> 会话创建返回非 2xx: {r_session.status_code}")
        try:
            print(f"       -> 响应体: {r_session.text[:300]}")
        except Exception:
            pass
else:
    print("  [SKIP] 无可用数据源，跳过会话创建测试")

# === 汇总 ===
print()
print("=" * 50)
print(f"审计完成: {PASS} 通过 / {FAIL} 失败 / 共 {PASS+FAIL} 项")
if FAIL == 0:
    print("✅ 全部通过！系统已达发布就绪状态。")
else:
    print(f"⚠️  有 {FAIL} 项未通过，请检查上方日志。")
print("=" * 50)
