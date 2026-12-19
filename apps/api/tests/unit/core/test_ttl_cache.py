"""TTLCache 基础行为测试。

覆盖 clear 清空全部缓存项和 delete 删除单个缓存项。
不覆盖过期时间推进、并发访问或运行时缓存使用方。
"""

from app.core.ttl_cache import TTLCache


def test_ttl_cache_clear_removes_all_entries():
    cache = TTLCache(ttl_seconds=60, max_entries=8)

    cache.set("alpha", 1)
    cache.set("beta", 2)
    assert cache.get("alpha") == 1
    assert cache.get("beta") == 2

    cache.clear()

    assert cache.get("alpha") is None
    assert cache.get("beta") is None


def test_ttl_cache_delete_removes_single_entry():
    cache = TTLCache(ttl_seconds=60, max_entries=8)

    cache.set("alpha", 1)
    cache.set("beta", 2)

    cache.delete("alpha")

    assert cache.get("alpha") is None
    assert cache.get("beta") == 2
