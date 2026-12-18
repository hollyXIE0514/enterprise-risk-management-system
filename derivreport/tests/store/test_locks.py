"""P3：编辑锁（Redis SET NX PX + 持有者校验）测试。"""

from __future__ import annotations

from uuid import uuid4

import pytest

from deriv_report.store import locks
from deriv_report.store.redis import get_stream_client


@pytest.fixture
def r():
    client = get_stream_client()
    try:
        client.ping()
    except Exception:  # Redis 未启动 → 跳过（不是代码失败）
        pytest.skip("Redis 不可用")
    yield client


def _tid() -> str:
    return f"T-LOCK-{uuid4().hex[:8]}"


def test_acquire_blocks_second_owner(r):
    task_id = _tid()
    assert locks.acquire(r, task_id, "alice")
    assert locks.owner_of(r, task_id) == "alice"

    assert locks.acquire(r, task_id, "bob") is False
    assert locks.owner_of(r, task_id) == "alice"

    assert locks.release(r, task_id, "alice") is True
    assert locks.owner_of(r, task_id) is None
    locks.release(r, task_id, "alice")


def test_acquire_is_idempotent_for_same_owner(r):
    task_id = _tid()
    assert locks.acquire(r, task_id, "alice")
    assert locks.acquire(r, task_id, "alice") is True
    locks.release(r, task_id, "alice")


def test_release_by_non_owner_fails(r):
    task_id = _tid()
    locks.acquire(r, task_id, "alice")
    assert locks.release(r, task_id, "bob") is False
    assert locks.owner_of(r, task_id) == "alice"
    locks.release(r, task_id, "alice")


def test_renew_only_by_owner(r):
    task_id = _tid()
    locks.acquire(r, task_id, "alice", ttl_ms=2_000)
    ttl_before = locks.ttl_ms(r, task_id)
    assert 0 < ttl_before <= 2_000

    assert locks.renew(r, task_id, "bob", ttl_ms=60_000) is False
    assert locks.ttl_ms(r, task_id) <= 2_000

    assert locks.renew(r, task_id, "alice", ttl_ms=60_000) is True
    assert locks.ttl_ms(r, task_id) > 20_000
    locks.release(r, task_id, "alice")


def test_expired_lock_is_released_automatically(r):
    task_id = _tid()
    locks.acquire(r, task_id, "alice", ttl_ms=80)
    import time

    time.sleep(0.25)
    assert locks.owner_of(r, task_id) is None
    assert locks.acquire(r, task_id, "bob") is True
    locks.release(r, task_id, "bob")


def test_ensure_owner_raises_for_others(r):
    task_id = _tid()
    with pytest.raises(PermissionError):
        locks.ensure_owner(r, task_id, "alice")  # 无锁

    locks.acquire(r, task_id, "alice")
    locks.ensure_owner(r, task_id, "alice")
    with pytest.raises(PermissionError):
        locks.ensure_owner(r, task_id, "bob")
    locks.release(r, task_id, "alice")
