from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import ResponseError
from redis.retry import Retry

from app.monitoring.delivery import DeliveryPolicy

GROUP = "monitoring-workers"
Message = tuple[str, dict[str, str]]


@dataclass(frozen=True)
class Delivery:
    message_id: str
    raw_id: int | None


def decode(message: Message) -> Delivery:
    message_id, fields = message
    # raw_id is a positive SQL INTEGER. Reject all other broker payloads.
    value = fields.get("raw_id", "")
    raw_id = int(value) if value.isascii() and value.isdigit() and len(value) <= 10 else 0
    return Delivery(message_id, raw_id if 0 < raw_id <= 2**31 - 1 else None)


class StreamQueue:
    def __init__(self, client: Redis, stream: str, consumer: str, policy: DeliveryPolicy) -> None:
        self.client = client
        self.stream = stream
        self.consumer = consumer
        self.policy = policy
        self._cursor = "0-0"

    def ensure_group(self) -> None:
        try:
            self.client.xgroup_create(self.stream, GROUP, id="0-0", mkstream=True)
        except ResponseError as error:
            if not str(error).startswith("BUSYGROUP"):
                raise

    def remaining_capacity(self) -> int:
        return max(0, self.policy.stream_capacity - cast(int, self.client.xlen(self.stream)))

    def send(self, raw_id: int) -> None:
        self.client.xadd(self.stream, {"raw_id": str(raw_id)})

    def read(self) -> list[Delivery]:
        cursor, claimed, _deleted = cast(
            tuple[str, list[Message], list[str]],
            self.client.xautoclaim(
                self.stream,
                GROUP,
                self.consumer,
                min_idle_time=self.policy.reclaim_idle_ms,
                start_id=self._cursor,
                count=self.policy.batch_size,
            ),
        )
        self._cursor = cursor
        if claimed:
            return [decode(message) for message in claimed]
        rows = cast(
            list[tuple[str, list[Message]]],
            self.client.xreadgroup(
                GROUP,
                self.consumer,
                {self.stream: ">"},
                count=self.policy.batch_size,
            ),
        )
        return [decode(message) for _, messages in rows for message in messages]

    def ack(self, message: Delivery) -> None:
        # This stream has one group. Delete only as part of acknowledging delivery.
        with self.client.pipeline(transaction=True) as transaction:
            transaction.xack(self.stream, GROUP, message.message_id)
            transaction.xdel(self.stream, message.message_id)
            transaction.execute()


def handle(
    queue: StreamQueue,
    message: Delivery,
    process: Callable[[int], None],
) -> None:
    if message.raw_id is not None:
        process(message.raw_id)
    queue.ack(message)


def redis_client(url: str) -> Redis:
    return Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
        health_check_interval=15,
        retry=Retry(NoBackoff(), 0),
    )
