"""store/locks.py：单任务编辑锁（P3）。

语义：**同一任务同时只允许一个人编辑**，其余人只读。
实现：Redis `SET NX PX` + 持有者校验的续期/释放（Lua 保证原子）。

为什么必须带 TTL：用户关页面不会通知服务端；没有过期就会永久锁死。
心跳（`renew`）每次保存/编辑动作续期 15 分钟，超时自动释放。
"""

from __future__ import annotations

from typing import Optional

from redis import Redis

LOCK_KEY_TMPL = "dr:lock:task:{task_id}"
DEFAULT_TTL_MS = 15 * 60 * 1000  # 15 分钟无心跳即释放

#: 仅当持有者匹配时续期
_RENEW_LUA = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('pexpire', KEYS[1], ARGV[2])
else
  return 0
end
"""

#: 仅当持有者匹配时释放
_RELEASE_LUA = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('del', KEYS[1])
else
  return 0
end
"""


def lock_key(task_id: str) -> str:
    return LOCK_KEY_TMPL.format(task_id=task_id)


def acquire(
    client: Redis,
    task_id: str,
    owner: str,
    ttl_ms: int = DEFAULT_TTL_MS,
) -> bool:
    """抢锁。已是自己持有则视为成功（幂等重入）。"""
    key = lock_key(task_id)
    if client.set(key, owner, nx=True, px=ttl_ms):
        return True
    return client.get(key) == owner


def owner_of(client: Redis, task_id: str) -> Optional[str]:
    value = client.get(lock_key(task_id))
    if value is None:
        return None
    return value.decode() if isinstance(value, bytes) else str(value)


def held_by(client: Redis, task_id: str, owner: str) -> bool:
    return owner_of(client, task_id) == owner


def renew(
    client: Redis,
    task_id: str,
    owner: str,
    ttl_ms: int = DEFAULT_TTL_MS,
) -> bool:
    """心跳续期；非持有者续期失败（不允许"抢续"）。"""
    result = client.eval(_RENEW_LUA, 1, lock_key(task_id), owner, ttl_ms)
    return bool(result)


def release(client: Redis, task_id: str, owner: str) -> bool:
    """释放；非持有者释放失败（防止误删他人锁）。"""
    result = client.eval(_RELEASE_LUA, 1, lock_key(task_id), owner)
    return bool(result)


def ttl_ms(client: Redis, task_id: str) -> int:
    """剩余租期（毫秒）；无锁返回 -2，无过期返回 -1。"""
    return int(client.pttl(lock_key(task_id)))


def ensure_owner(client: Redis, task_id: str, owner: str) -> None:
    """写操作前置校验：不是持有者就抛错（供 P4 的保存接口使用）。"""
    current = owner_of(client, task_id)
    if current is None:
        raise PermissionError(f"任务 {task_id} 未加锁，请先申请编辑锁")
    if current != owner:
        raise PermissionError(f"任务 {task_id} 正被 {current} 编辑，当前只读")
