from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.api.auth import router as auth_router
from app.api.matches import router as matches_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, request_id_ctx
from app.db.session import get_engine, get_session_factory
from app.services.bootstrap import ensure_admin_user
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


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("Starting Krikbuzz Live backend (env=%s)", cfg.app_env)
        simulator: DemoMatchSimulator | None = None
        if cfg.db_check_on_startup:
            db_version = check_database_connection(cfg.database_url)
            logger.info("Database connectivity verified: %s", db_version.split(",")[0])
            session_factory = get_session_factory()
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
                simulator = DemoMatchSimulator(
                    engine=get_engine(),
                    session_factory=session_factory,
                    match_id=cfg.demo_match_id,
                    interval_seconds=cfg.simulator_interval_seconds,
                    leader_retry_seconds=cfg.simulator_leader_retry_seconds,
                    advisory_lock_key=cfg.simulator_advisory_lock_key,
                    base_seed=cfg.demo_seed,
                )
                app.state.simulator = simulator
                await simulator.start()
        yield
        if simulator is not None:
            await simulator.stop()
        logger.info("Shutting down Krikbuzz Live backend")

    app = FastAPI(
        title="Krikbuzz Live API",
        version="0.5.0",
        lifespan=lifespan,
    )
    app.state.settings = cfg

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
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            request_id_ctx.reset(token)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(matches_router)
    return app


app = create_app()
