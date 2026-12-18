"""Send durable MongoDB outbox intents to a Redis Stream."""


class RedisOutboxRelay:
    def __init__(self, repository, redis_client, stream_name: str = "risk:runs", replay_after_seconds: int = 30,
                 stream_maxlen: int = 10_000):
        self.repository = repository
        self.redis = redis_client
        self.stream_name = stream_name
        self.replay_after_seconds = replay_after_seconds
        self.stream_maxlen = stream_maxlen

    def dispatch_pending(self, limit: int = 100) -> int:
        self.repository.requeue_unfinished(self.replay_after_seconds, limit)
        sent = 0
        for intent in self.repository.pending_intents(limit):
            # 精确裁剪：demo 消费组长期无消费者时，未被 ACK 的消息会滞留，
            # 无上限的 stream 最终吃满 Redis 内存（见运行手册 Redis 一节）。
            self.redis.xadd(self.stream_name, {
                "task_id": intent["task_id"],
                "generation_id": intent["generation_id"],
            }, maxlen=self.stream_maxlen, approximate=False)
            self.repository.mark_delivered(intent["_id"])
            sent += 1
        return sent
