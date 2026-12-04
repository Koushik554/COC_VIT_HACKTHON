"""Battle Room live stream + replay.

WS /ws/battle/{base_id}           run the agents live, stream AgentEvents, save the run
WS /ws/battle/{base_id}?replay=1  stream the last saved run (demo safety net if Gemini is slow/down)
"""
from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from agents.battle_flow import run_battle
from backend import db, metrics
from backend.config import settings
from backend.tracing import observe, update
from backend.routes.bases import load_base
from backend.security import LIMITS, client_ip, limiter, origin_allowed
from shared.schemas import AgentEvent

router = APIRouter(tags=["battle"])
log = logging.getLogger("warmind.battle")
STEP_TIMEOUT = 90  # seconds one agent step may take (LLM call) before we give up
MAX_EVENTS = 60  # a runaway agent loop can't stream forever


def _error(text: str) -> str:
    return AgentEvent(agent="system", type="error", text=text).model_dump_json()


@router.get("/api/runs/{base_id}/latest")
def latest_run(base_id: str) -> list[AgentEvent]:
    load_base(base_id)  # validates the id and that the base exists
    events = db.latest_run(base_id)
    if events is None:
        raise HTTPException(404, "no saved run for this base")
    return [AgentEvent.model_validate(e) for e in events]


@router.websocket("/ws/battle/{base_id}")
async def battle_ws(ws: WebSocket, base_id: str, replay: bool = False):
    ip = client_ip(ws)
    # Checks happen BEFORE accept(): a refused handshake costs us nothing.
    if not origin_allowed(ws.headers.get("origin"), ws.headers.get("host", "")):
        log.warning("blocked cross-site websocket from origin %r", ws.headers.get("origin"))
        await ws.close(code=1008)
        return
    if not limiter.allow(f"battle:{ip}", LIMITS["battle"]) or not limiter.open_socket(ip):
        await ws.close(code=1013)  # try again later
        return

    try:
        await ws.accept()
        try:
            layout = load_base(base_id)
        except HTTPException as e:
            await ws.send_text(_error(str(e.detail)))
            return

        if replay:
            events = db.latest_run(base_id)
            if events is None:
                await ws.send_text(_error("no saved run for this base yet; run it live once"))
                return
            await ws.send_text(AgentEvent(agent="system", type="info",
                                          text="Replaying the last saved run.").model_dump_json())
            for e in events:
                await ws.send_text(AgentEvent.model_validate(e).model_dump_json())
                await asyncio.sleep(settings.event_delay)
            return

        layout_json = layout.model_dump_json()
        gen = run_battle(layout)
        saved: list[dict] = []
        with observe("battle_run", as_type="agent", input={"base_id": base_id, "town_hall": layout.town_hall}) as obs:
            thinking = await _stream(ws, gen, saved, base_id)
            update(obs, output=saved)
        if saved and saved[-1]["agent"] == "chief":  # only complete runs are kept for replay
            metrics.record("battle_agents_thinking", thinking)
            db.save_run(base_id, db.layout_hash(layout_json), saved)
    except WebSocketDisconnect:
        pass
    finally:
        limiter.close_socket(ip)
        try:
            await ws.close()
        except RuntimeError:
            pass  # already closed


async def _stream(ws: WebSocket, gen, saved: list[dict], base_id: str) -> float:
    """Pull agent events one at a time (each may be a slow LLM call) and send them as they come.
    Returns the agents' thinking time in seconds (display pacing excluded)."""
    thinking = 0.0
    while len(saved) < MAX_EVENTS:
        t0 = time.monotonic()
        try:
            event = await asyncio.wait_for(asyncio.to_thread(next, gen, None), STEP_TIMEOUT)
        except asyncio.TimeoutError:
            await ws.send_text(_error("an agent took too long; try replay mode"))
            return thinking
        except Exception:
            log.exception("agent run failed for base %s", base_id)
            await ws.send_text(_error("the agents hit an internal error; try replay mode"))
            return thinking
        thinking += time.monotonic() - t0
        if event is None:
            break
        saved.append(event.model_dump(mode="json"))
        await ws.send_text(event.model_dump_json())
        await asyncio.sleep(settings.event_delay)
    return thinking
