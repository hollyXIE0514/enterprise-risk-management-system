"""store/redis.py：Redis 连接 + LangGraph checkpointer（M2 运行时）。"""

from __future__ import annotations

import os

from langgraph.checkpoint.redis import RedisSaver
from redis import Redis

DEFAULT_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")


def get_redis(url: str = DEFAULT_URL) -> Redis:
    """Redis 客户端（二进制，供 checkpoint / streams 使用）。"""
    return Redis.from_url(url, decode_responses=False)


def get_checkpointer(url: str = DEFAULT_URL) -> RedisSaver:
    """LangGraph Redis checkpointer（thread_id = task_id）。

    需 Redis Stack（JSON + Search）；setup() 幂等创建 checkpoint 索引。
    """
    saver = RedisSaver(redis_url=url)
    saver.setup()
    return saver


def get_stream_client(url: str = DEFAULT_URL) -> Redis:
    """流/锁/进度用客户端（decode_responses=True 便于读写 JSON 字符串）。"""
    return Redis.from_url(url, decode_responses=True)
