from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.core.config import Settings
from app.db.models import Match
from app.db.session import get_session_factory
from app.realtime.hub import MatchWebSocketHub

logger = logging.getLogger(__name__)
router = APIRouter()

_PG_BIGINT_MAX = 9_223_372_036_854_775_807


def _match_exists_sync(session_factory, match_id: str) -> bool:
    with session_factory() as db:
        found = db.execute(select(Match.id).where(Match.id == match_id)).scalar_one_or_none()
        return found is not None


@router.websocket("/ws")
async def match_websocket(websocket: WebSocket) -> None:
    """Public match-scoped WebSocket: /ws?matchId=<id>&since=<seq>."""
    settings: Settings = websocket.app.state.settings
    hub: MatchWebSocketHub = websocket.app.state.ws_hub
    session_factory = getattr(websocket.app.state, "session_factory", None) or get_session_factory()

    # Validate browser Origin when supplied; non-browser clients omitting Origin are allowed.
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in settings.ws_allowed_origin_list:
        logger.warning("WS rejected disallowed origin (origin=%s)", origin)
        await websocket.close(code=1008, reason="Origin not allowed")
        return

    match_id = websocket.query_params.get("matchId", "").strip()
    if not match_id:
        await websocket.close(code=1008, reason="matchId required")
        return

    since_raw = websocket.query_params.get("since", "0").strip()
    try:
        since = int(since_raw)
        if since < 0 or since > _PG_BIGINT_MAX:
            raise ValueError("out of range")
    except ValueError:
        await websocket.close(code=1008, reason="Invalid since parameter")
        return

    exists = await asyncio.to_thread(_match_exists_sync, session_factory, match_id)
    if not exists:
        await websocket.close(code=1008, reason="Match not found")
        return

    await websocket.accept()
    session = await hub.register_and_start(match_id, websocket, since)
    try:
        while True:
            # Drain/ignore incoming client frames to detect normal disconnects promptly.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.unregister(session)
