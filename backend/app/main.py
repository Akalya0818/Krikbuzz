from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.ai.moderation import AIChatModerator
from app.ai.provider import build_llm_provider
from app.api.ask import router as ask_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.commentary import router as commentary_router
from app.api.matches import router as matches_router
from app.api.predictions import router as predictions_router
from app.api.push import router as push_router
from app.api.summaries import router as summaries_router
from app.api.ws import router as ws_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, request_id_ctx
from app.db.session import get_engine, get_session_factory
from app.realtime.hub import MatchWebSocketHub
from app.realtime.outbox_dispatcher import BallOutboxDispatcher, count_unpublished_ball_backlog
from app.realtime.redis_bridge import AsyncRedisPubSubTransport, RedisEventBridge
from app.services.bootstrap import ensure_admin_user
from app.services.commentary import CommentaryWorker
from app.services.match_seed import ensure_demo_match_seeded
from app.services.simulator import DemoMatchSimulator

logger = logging.getLogger(__name__)


def check_database_connection(database_url: str) -> str:
    """Verify PostgreSQL connectivity using a lightweight SELECT 1 check."""
    engine: Engine = create_engine(database_url, pool_pre_ping=True, future=True)
    try:
        with engine.connect() as conn:
            version: str = conn.execute(text("SELECT version()")).scalar_one()
            conn.execute(text("SELECT 1"))
            return version
    finally:
        engine.dispose()


def _ping_database() -> None:
    """Lightweight readiness probe reusing the application SQLAlchemy engine."""
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("Starting Krikbuzz Live backend (env=%s)", cfg.app_env)
        simulator: DemoMatchSimulator | None = None
        dispatcher: BallOutboxDispatcher | None = None
        commentary_worker: CommentaryWorker | None = None
        session_factory = get_session_factory()
        ws_hub = MatchWebSocketHub(
            session_factory=session_factory,
            live_queue_maxsize=cfg.ws_live_queue_maxsize,
            replay_chunk_size=cfg.ws_replay_chunk_size,
            replay_concurrency=cfg.ws_replay_concurrency,
            heartbeat_seconds=cfg.ws_heartbeat_seconds,
            send_timeout_seconds=cfg.ws_send_timeout_seconds,
        )
        app.state.ws_hub = ws_hub
        app.state.outbox_dispatcher = None
        app.state.simulator = None
        app.state.commentary_worker = None
        redis_bridge: RedisEventBridge | None = None
        app.state.redis_bridge = None

        if cfg.redis_enabled and cfg.redis_url:
            transport = AsyncRedisPubSubTransport(
                cfg.redis_url,
                connect_timeout_seconds=cfg.redis_connect_timeout_seconds,
            )
            redis_bridge = RedisEventBridge(
                transport=transport,
                on_remote_event=ws_hub.broadcast_local,
                instance_id=cfg.instance_id,
                channel_prefix=cfg.redis_channel_prefix,
            )
            ws_hub.set_event_bridge(redis_bridge)
            app.state.redis_bridge = redis_bridge
            await redis_bridge.start()

        if cfg.db_check_on_startup:
            db_version = check_database_connection(cfg.database_url)
            logger.info("Database connectivity verified: %s", db_version.split(",")[0])
            if cfg.admin_email and cfg.admin_password:
                with session_factory() as db:
                    ensure_admin_user(db, cfg.admin_email, cfg.admin_password)
            if cfg.simulator_enabled:
                with session_factory() as db:
                    ensure_demo_match_seeded(
                        db,
                        match_id=cfg.demo_match_id,
                        overs_per_innings=cfg.demo_overs_per_innings,
                        base_seed=cfg.demo_seed,
                    )
            if cfg.outbox_enabled:
                dispatcher = BallOutboxDispatcher(
                    engine=get_engine(),
                    session_factory=session_factory,
                    hub=ws_hub,
                    poll_interval_seconds=cfg.outbox_poll_interval_seconds,
                    advisory_lock_key=cfg.outbox_advisory_lock_key,
                    match_id_filter=cfg.outbox_match_id,
                )
                app.state.outbox_dispatcher = dispatcher
                await dispatcher.start()
            if cfg.simulator_enabled:
                simulator = DemoMatchSimulator(
                    engine=get_engine(),
                    session_factory=session_factory,
                    match_id=cfg.demo_match_id,
                    interval_seconds=cfg.simulator_interval_seconds,
                    leader_retry_seconds=cfg.simulator_leader_retry_seconds,
                    advisory_lock_key=cfg.simulator_advisory_lock_key,
                    base_seed=cfg.demo_seed,
                    on_commit=dispatcher.notify if dispatcher is not None else None,
                )
                app.state.simulator = simulator
                await simulator.start()
            if cfg.commentary_worker_enabled:
                commentary_worker = CommentaryWorker(
                    engine=get_engine(),
                    session_factory=session_factory,
                    provider=app.state.llm_provider,
                    match_id=cfg.demo_match_id,
                    batch_size=cfg.commentary_batch_size,
                    flush_interval_seconds=cfg.commentary_flush_interval_seconds,
                    poll_interval_seconds=cfg.commentary_poll_interval_seconds,
                    advisory_lock_key=cfg.commentary_advisory_lock_key,
                    on_commit=dispatcher.notify if dispatcher is not None else None,
                )
                app.state.commentary_worker = commentary_worker
                await commentary_worker.start()
        yield
        # Clean reverse-order shutdown: stop producers -> stop dispatcher -> close WS clients.
        if commentary_worker is not None:
            await commentary_worker.stop()
        if simulator is not None:
            await simulator.stop()
        if dispatcher is not None:
            await dispatcher.stop()
        if redis_bridge is not None:
            ws_hub.set_event_bridge(None)
            await redis_bridge.stop()
        await ws_hub.shutdown()
        logger.info("Shutting down Krikbuzz Live backend")

    is_prod = cfg.app_env == "production"
    app = FastAPI(
        title="Krikbuzz Live API",
        version="0.20.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )
    app.state.settings = cfg
    app.state.started_at = time.monotonic()
    app.state.http_metrics = {
        "requestsTotal": 0,
        "errors4xx": 0,
        "errors5xx": 0,
        "latencyMsSum": 0.0,
    }
    llm_provider = build_llm_provider(cfg)
    app.state.llm_provider = llm_provider
    app.state.chat_moderator = AIChatModerator(
        llm_provider,
        timeout_seconds=cfg.llm_timeout_seconds,
        max_retries=cfg.llm_max_retries,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid4())
        token = request_id_ctx.set(req_id)
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            response.headers["X-Request-ID"] = req_id
            if cfg.security_headers_enabled:
                response.headers.setdefault("X-Content-Type-Options", "nosniff")
                response.headers.setdefault("X-Frame-Options", "DENY")
                response.headers.setdefault(
                    "Referrer-Policy", "strict-origin-when-cross-origin"
                )
                response.headers.setdefault(
                    "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
                )
            metrics = app.state.http_metrics
            metrics["requestsTotal"] += 1
            metrics["latencyMsSum"] += elapsed_ms
            if 400 <= response.status_code < 500:
                metrics["errors4xx"] += 1
            elif response.status_code >= 500:
                metrics["errors5xx"] += 1
            logger.info(
                "http_request method=%s path=%s status=%d latency_ms=%.2f",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
            return response
        finally:
            request_id_ctx.reset(token)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/health/ready")
    async def readiness(request: Request) -> Response:
        """Readiness probe: checks PostgreSQL; reports Redis status without hiding PG health."""
        bridge: RedisEventBridge | None = getattr(request.app.state, "redis_bridge", None)
        redis_state = (
            "disabled"
            if bridge is None
            else ("ok" if bridge.connected and not bridge.degraded else "degraded")
        )
        try:
            await asyncio.to_thread(_ping_database)
            return JSONResponse(
                status_code=200,
                content={"status": "ready", "database": "ok", "redis": redis_state},
            )
        except Exception as exc:
            logger.warning("Readiness check failed: %s", type(exc).__name__)
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "database": "unavailable", "redis": redis_state},
            )

    @app.get("/api/metrics")
    async def metrics(request: Request) -> Response:
        if not cfg.metrics_enabled:
            return JSONResponse(status_code=404, content={"detail": "Metrics disabled."})
        m = request.app.state.http_metrics
        total = int(m["requestsTotal"])
        avg_ms = round(float(m["latencyMsSum"]) / total, 2) if total > 0 else 0.0
        hub: MatchWebSocketHub = request.app.state.ws_hub
        dispatcher: BallOutboxDispatcher | None = request.app.state.outbox_dispatcher
        simulator: DemoMatchSimulator | None = request.app.state.simulator
        commentary_worker: CommentaryWorker | None = request.app.state.commentary_worker
        bridge: RedisEventBridge | None = getattr(request.app.state, "redis_bridge", None)
        return JSONResponse(
            status_code=200,
            headers={"Cache-Control": "no-store"},
            content={
                "uptimeSeconds": round(time.monotonic() - float(request.app.state.started_at), 1),
                "http": {
                    "requestsTotal": total,
                    "errors4xx": int(m["errors4xx"]),
                    "errors5xx": int(m["errors5xx"]),
                    "avgLatencyMs": avg_ms,
                },
                "realtime": {
                    "activeConnections": hub.active_connections,
                    "slowClientCloses": hub.slow_client_closes,
                    "poisonEvents": dispatcher.poison_events if dispatcher is not None else 0,
                    "outboxIsLeader": dispatcher.is_leader if dispatcher is not None else False,
                    "simulatorIsLeader": simulator.is_leader if simulator is not None else False,
                    "commentaryIsLeader": (
                        commentary_worker.is_leader if commentary_worker is not None else False
                    ),
                },
                "redis": (
                    bridge.snapshot()
                    if bridge is not None
                    else {"enabled": False, "connected": False, "degraded": False}
                ),
                "push": {
                    "enabled": cfg.push_enabled,
                    "configured": bool(
                        cfg.push_enabled
                        and cfg.vapid_public_key
                        and cfg.vapid_private_key
                        and cfg.vapid_subject
                    ),
                },
            },
        )

    @app.get("/api/health/realtime")
    async def realtime_health(request: Request) -> dict[str, object]:
        hub: MatchWebSocketHub = request.app.state.ws_hub
        dispatcher: BallOutboxDispatcher | None = request.app.state.outbox_dispatcher
        simulator: DemoMatchSimulator | None = request.app.state.simulator
        backlog = 0
        if dispatcher is not None:
            backlog = await asyncio.to_thread(count_unpublished_ball_backlog, get_session_factory())
        return {
            "activeConnections": hub.active_connections,
            "slowClientCloses": hub.slow_client_closes,
            "unpublishedBallBacklog": backlog,
            "poisonEvents": dispatcher.poison_events if dispatcher is not None else 0,
            "outboxIsLeader": dispatcher.is_leader if dispatcher is not None else False,
            "simulatorIsLeader": simulator.is_leader if simulator is not None else False,
            "commentaryIsLeader": (
                commentary_worker.is_leader
                if (commentary_worker := request.app.state.commentary_worker) is not None
                else False
            ),
        }

    app.include_router(ask_router)
    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(commentary_router)
    app.include_router(matches_router)
    app.include_router(predictions_router)
    app.include_router(push_router)
    app.include_router(summaries_router)
    app.include_router(ws_router)
    return app


app = create_app()
