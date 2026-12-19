"""验证容器 Compose 栈构建、启动和可选集成检查。"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from tools.dev.container_runtime import ContainerRuntime, resolve_container_runtime

ROOT_DIR = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT_DIR / "infra" / "docker" / "docker-compose.yml"


def run_command(
    command: list[str],
    *,
    cwd: Path | None = None,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(cwd or ROOT_DIR),
        check=check,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
    )


def wait_for_http(url: str, *, timeout_seconds: int) -> None:
    deadline = time.time() + timeout_seconds
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                if 200 <= response.status < 500:
                    return
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
        time.sleep(2)
    raise RuntimeError(f"等待服务就绪超时：{url}；最后一次错误：{last_error}")


def ensure_container_runtime_available() -> ContainerRuntime:
    runtime = resolve_container_runtime()
    run_command(runtime.command("version"), check=True)
    run_command(runtime.compose_command("version"), check=True)
    return runtime


def compose_command(runtime: ContainerRuntime, *arguments: str) -> list[str]:
    return runtime.compose_command("-f", str(COMPOSE_FILE), *arguments)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="启动容器栈并验证 InsightSQL 端到端联调。")
    parser.add_argument("--no-build", action="store_true", help="启动时不执行镜像构建")
    parser.add_argument("--leave-up", action="store_true", help="验证结束后保留容器运行")
    parser.add_argument("--skip-tests", action="store_true", help="跳过 integration pytest，仅检查容器与 HTTP 健康")
    parser.add_argument("--reset-data", action="store_true", help="启动前执行 compose down -v，清理残留 volume 脏数据")
    parser.add_argument("--timeout", type=int, default=90, help="等待后端健康检查的超时时间（秒）")
    return parser.parse_args()


def dump_compose_diagnostics(runtime: ContainerRuntime) -> None:
    print(f">>> {runtime.name} Compose 服务状态")
    result = run_command(
        compose_command(runtime, "ps", "--format", "json"),
        check=False,
    )
    if result.stdout.strip():
        try:
            print(json.dumps(json.loads(result.stdout), ensure_ascii=False, indent=2))
        except json.JSONDecodeError:
            print(result.stdout)
    elif result.stderr.strip():
        print(result.stderr)

    print(f">>> {runtime.name} Compose 最近日志")
    result = run_command(
        compose_command(runtime, "logs", "--tail", "200"),
        check=False,
    )
    if result.stdout.strip():
        print(result.stdout)
    if result.stderr.strip():
        print(result.stderr, file=sys.stderr)


def pick_frontend_port() -> int:
    configured = os.getenv("INSIGHTSQL_DOCKER_FRONTEND_PORT")
    if configured:
        return int(configured)
    for port in range(4173, 4191):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("0.0.0.0", port))
            except OSError:
                continue
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("0.0.0.0", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    args = parse_args()
    runtime = ensure_container_runtime_available()
    frontend_port = pick_frontend_port()
    compose_env = {"INSIGHTSQL_DOCKER_FRONTEND_PORT": str(frontend_port)}

    if args.reset_data:
        print(f">>> 清理残留 {runtime.name} 栈与 volume")
        run_command(
            compose_command(runtime, "down", "-v", "--remove-orphans"),
            check=False,
            env=compose_env,
        )

    try:
        compose_up_command = compose_command(runtime, "up", "-d")
        if not args.no_build:
            compose_up_command.append("--build")

        print(f">>> 启动 {runtime.name} 栈")
        if frontend_port != 4173:
            print(f">>> 前端端口 4173 不可用，自动改用 {frontend_port}")
        run_command(compose_up_command, check=True, env=compose_env)

        print(">>> 等待后端健康检查")
        wait_for_http("http://127.0.0.1:8000/health", timeout_seconds=args.timeout)
        print(">>> 等待前端可访问")
        wait_for_http(f"http://127.0.0.1:{frontend_port}", timeout_seconds=args.timeout)

        if not args.skip_tests:
            print(">>> 在 backend-app 容器内运行 MySQL/PostgreSQL 集成测试")
            result = run_command(
                compose_command(
                    runtime,
                    "exec",
                    "-T",
                    "backend-app",
                    "sh",
                    "-lc",
                    "INSIGHTSQL_TEST_MYSQL_HOST=mysql-demo "
                    "INSIGHTSQL_TEST_MYSQL_PORT=3306 "
                    "INSIGHTSQL_TEST_POSTGRES_HOST=postgres "
                    "python -m pytest tests/integration/test_external_database_integration.py -q",
                ),
                check=False,
                env=compose_env,
            )
            sys.stdout.write(result.stdout)
            sys.stderr.write(result.stderr)
            if result.returncode != 0:
                raise RuntimeError("集成测试失败，请查看上述 pytest 输出。")

        print(f">>> {runtime.name} 栈联调验证通过")
        return 0
    except Exception:
        dump_compose_diagnostics(runtime)
        raise
    finally:
        if not args.leave_up:
            print(f">>> 停止 {runtime.name} 栈")
            try:
                down_command = compose_command(runtime, "down")
                if args.reset_data:
                    down_command.extend(["-v", "--remove-orphans"])
                run_command(down_command, check=False, env=compose_env)
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    raise SystemExit(main())
