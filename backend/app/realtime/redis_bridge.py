"""Optional Redis Pub/Sub bridge for cross-instance WebSocket fan-out (Module 22).

PostgreSQL + transactional outbox remain the SOLE authoritative durable event store.
Redis Pub/Sub is intentionally best-effort, ephemeral cross-instance fan-out:
- Self-echoes are dropped using `origin == instance_id`.
- Clients deduplicate ball events by monotonic `seq` inside MatchWebSocketHub.
- On Redis outage, local clients continue receiving events from the publishing instance,
  health/metrics report `degraded`, and reconnecting clients recover missed balls from PG.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol
from uuid import uuid4

logger = logging.getLogger(__name__)

MessageHandler = Callable[[str, str], Awaitable[None]]


class PubSubTransport(Protocol):
    """Minimal transport interface allowing real redis.asyncio or deterministic tests."""

    async def publish(self, channel: str, message: str) -> None: ...

    async def listen(
        self,
        pattern: str,
        on_message: MessageHandler,
        stop_event: asyncio.Event,
    ) -> None: ...

    async def ping(self) -> bool: ...

    async def close(self) -> None: ...


class AsyncRedisPubSubTransport:
    """Lazy-importing redis.asyncio transport so Redis remains an optional dependency."""

    def __init__(self, redis_url: str, *, connect_timeout_seconds: float = 3.0) -> None:
        self._redis_url = redis_url
        self._connect_timeout = connect_timeout_seconds
        self._client: Any | None = None

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            import redis.asyncio as redis_async  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "REDIS_ENABLED=true requires the optional 'redis' package "
                "(install with: pip install 'redis>=5.2,<6')."
            ) from exc
        self._client = redis_async.from_url(
            self._redis_url,
            decode_responses=True,
            socket_connect_timeout=self._connect_timeout,
            socket_timeout=self._connect_timeout,
            health_check_interval=15,
        )
        return self._client

    async def ping(self) -> bool:
        client = self._ensure_client()
        return bool(await client.ping())

    async def publish(self, channel: str, message: str) -> None:
        client = self._ensure_client()
        await client.publish(channel, message)

    async def listen(
        self,
        pattern: str,
        on_message: MessageHandler,
        stop_event: asyncio.Event,
    ) -> None:
        client = self._ensure_client()
        pubsub = client.pubsub()
        await pubsub.psubscribe(pattern)
        try:
            while not stop_event.is_set():
                raw = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
                if not raw:
                    continue
                if raw.get("type") != "pmessage":
                    continue
                channel = str(raw.get("channel", ""))
                data = raw.get("data")
                if isinstance(data, str):
                    await on_message(channel, data)
        finally:
            try:
                await pubsub.punsubscribe(pattern)
            except Exception:
                pass
            try:
                await pubsub.aclose()
            except Exception:
                pass

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:
                pass
            self._client = None


class RedisEventBridge:
    """Cross-instance event bridge wrapping MatchWebSocketHub local broadcast."""

    def __init__(
        self,
        *,
        transport: PubSubTransport,
        on_remote_event: Callable[[str, dict[str, Any]], Awaitable[None]],
        instance_id: str | None = None,
        channel_prefix: str = "krikbuzz:events",
        reconnect_base_seconds: float = 0.25,
        reconnect_max_seconds: float = 5.0,
    ) -> None:
        self._transport = transport
        self._on_remote_event = on_remote_event
        self.instance_id = instance_id or f"inst-{uuid4().hex[:8]}"
        self._prefix = channel_prefix.rstrip(":")
        self._pattern = f"{self._prefix}:*"
        self._reconnect_base = reconnect_base_seconds
        self._reconnect_max = reconnect_max_seconds

        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

        self.connected = False
        self.degraded = False
        self.published_count = 0
        self.received_count = 0
        self.echo_skipped_count = 0
        self.errors = 0
        self.reconnect_attempts = 0
        self.last_latency_ms = 0.0

    def channel_for(self, match_id: str) -> str:
        return f"{self._prefix}:{match_id}"

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(
            self._subscribe_loop(), name=f"redis-bridge-{self.instance_id}"
        )

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self.connected = False
        await self._transport.close()

    async def publish(self, match_id: str, payload: dict[str, Any]) -> bool:
        """Best-effort publish to other backend instances; never crashes local broadcast."""
        envelope = json.dumps(
            {
                "origin": self.instance_id,
                "matchId": match_id,
                "sentAt": time.time(),
                "payload": payload,
            },
            separators=(",", ":"),
        )
        t0 = time.perf_counter()
        try:
            await self._transport.publish(self.channel_for(match_id), envelope)
            self.last_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            self.published_count += 1
            return True
        except Exception as exc:
            self.errors += 1
            self.degraded = True
            self.connected = False
            logger.warning(
                "Redis publish failed (instance=%s, match_id=%s, err=%s); "
                "local delivery continues and PG outbox remains authoritative.",
                self.instance_id,
                match_id,
                type(exc).__name__,
            )
            return False

    async def _handle_message(self, _channel: str, raw_data: str) -> None:
        try:
            envelope = json.loads(raw_data)
        except json.JSONDecodeError:
            self.errors += 1
            return
        if not isinstance(envelope, dict):
            self.errors += 1
            return
        if envelope.get("origin") == self.instance_id:
            self.echo_skipped_count += 1
            return
        match_id = envelope.get("matchId")
        payload = envelope.get("payload")
        if not isinstance(match_id, str) or not isinstance(payload, dict):
            self.errors += 1
            return
        sent_at = envelope.get("sentAt")
        if isinstance(sent_at, (int, float)):
            self.last_latency_ms = round(max(0.0, (time.time() - float(sent_at)) * 1000.0), 3)
        self.received_count += 1
        await self._on_remote_event(match_id, payload)

    async def _subscribe_loop(self) -> None:
        attempt = 0
        while not self._stop_event.is_set():
            try:
                ok = await self._transport.ping()
                if not ok:
                    raise ConnectionError("Redis ping failed")
                self.connected = True
                self.degraded = False
                attempt = 0
                logger.info(
                    "Redis bridge subscribed (instance=%s, pattern=%s)",
                    self.instance_id,
                    self._pattern,
                )
                await self._transport.listen(self._pattern, self._handle_message, self._stop_event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.connected = False
                self.degraded = True
                self.errors += 1
                self.reconnect_attempts += 1
                attempt += 1
                delay = min(self._reconnect_base * (2 ** min(attempt - 1, 5)), self._reconnect_max)
                logger.warning(
                    "Redis bridge disconnected (instance=%s, err=%s, retry_s=%.2f)",
                    self.instance_id,
                    type(exc).__name__,
                    delay,
                )
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                except TimeoutError:
                    continue

    def snapshot(self) -> dict[str, object]:
        """Safe non-sensitive metrics snapshot (never exposes URLs or passwords)."""
        return {
            "enabled": True,
            "instanceId": self.instance_id,
            "connected": self.connected,
            "degraded": self.degraded,
            "publishedCount": self.published_count,
            "receivedCount": self.received_count,
            "echoSkippedCount": self.echo_skipped_count,
            "errors": self.errors,
            "reconnectAttempts": self.reconnect_attempts,
            "lastLatencyMs": self.last_latency_ms,
        }
