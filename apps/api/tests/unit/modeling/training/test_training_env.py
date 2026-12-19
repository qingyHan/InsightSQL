"""训练环境工具测试。

覆盖训练入口对本机代理环境的最小清洗，避免 HuggingFace/httpx 因裸 IPv6
loopback no_proxy 条目导致 smoke 入口不可重复执行。
"""

from __future__ import annotations

from modeling.training.training_env import sanitize_no_proxy_for_httpx


def test_sanitize_no_proxy_for_httpx_removes_bare_ipv6_loopback_entries() -> None:
    env = {
        "NO_PROXY": "127.0.0.1,localhost,::1,127.0.0.0/8,::1/128",
        "no_proxy": "127.0.0.1,localhost,::1,127.0.0.0/8,::1/128",
    }

    sanitize_no_proxy_for_httpx(env)

    assert env["NO_PROXY"] == "127.0.0.1,localhost,127.0.0.0/8"
    assert env["no_proxy"] == "127.0.0.1,localhost,127.0.0.0/8"
