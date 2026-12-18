"""Send durable MongoDB outbox intents to a Redis Stream."""


class RedisOutboxRelay:
    def __init__(self, repository, redis_client, stream_name: str = "risk:runs", replay_after_seconds: int = 30):
        self.repository = repository
        self.redis = redis_client
        self.stream_name = stream_name
        self.replay_after_seconds = replay_after_seconds

    def dispatch_pending(self, limit: int = 100) -> int:
        self.repository.requeue_unfinished(self.replay_after_seconds, limit)
        sent = 0
        for intent in self.repository.pending_intents(limit):
            self.redis.xadd(self.stream_name, {
                "task_id": intent["task_id"],
                "generation_id": intent["generation_id"],
            })
            self.repository.mark_delivered(intent["_id"])
            sent += 1
        return sent
