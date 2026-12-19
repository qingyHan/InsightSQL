"""
改进的 LLM 服务——增强故障转移和重试策略
"""

import logging
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class LLMRetryStrategy:
    """LLM 调用重试策略"""

    max_retries: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    backoff_multiplier: float = 2.0
    jitter_factor: float = 0.1  # 随机抖动因子

    def calculate_delay(self, attempt: int) -> float:
        """指数退避延迟计算，带随机抖动防止雷鸣羊群"""
        delay = min(
            self.base_delay_seconds * (self.backoff_multiplier**attempt),
            self.max_delay_seconds,
        )
        # 添加随机抖动 ±10%
        jitter = delay * self.jitter_factor * (2 * (time.time() % 1) - 1)
        return max(0, delay + jitter)


@dataclass
class FallbackChain:
    """故障转移链配置"""

    primary: tuple  # (provider, model) e.g., ("local", "xiyan_sql")
    fallbacks: list[tuple]  # [(provider, model), ...]
    circuit_breaker_threshold: int = 3  # 连续失败多少次后熔断


# 改进的配置示例（保留供参考，LLM 各阶段可按需引入）
RETRY_STRATEGIES = {
    "understanding": LLMRetryStrategy(
        max_retries=2,
        base_delay_seconds=0.5,
        backoff_multiplier=2.0,
    ),
    "sql_generation": LLMRetryStrategy(
        max_retries=3,
        base_delay_seconds=1.0,
        backoff_multiplier=1.5,
    ),
    "insight_generation": LLMRetryStrategy(
        max_retries=2,
        base_delay_seconds=0.5,
        backoff_multiplier=2.0,
    ),
}
