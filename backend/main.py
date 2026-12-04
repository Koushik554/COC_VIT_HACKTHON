"""FastAPI backend. Owner: M5.

Run from the repo root:  uvicorn backend.main:app --reload --port 8000
Then open http://localhost:8000/viewer  (dev viewer, safety net until the Next.js UI is ready)
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from agents.battle_flow import run_battle
from engine.simulator import simulate
from shared.schemas import BaseLayout, SimResult

ROOT = Path(__file__).resolve().parents[1]
BASES_DIR = ROOT / "data" / "demo_bases"

app = FastAPI(title="WarMind API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"],
                   allow_methods=["*"], allow_headers=["*"])


def load_base(base_id: str) -> BaseLayout:
    f = BASES_DIR / f"{base_id}.json"
    if not f.is_file():
        raise HTTPException(404, f"base {base_id} not found")
    return BaseLayout.model_validate_json(f.read_text())


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/bases")
def list_bases() -> list[str]:
    return sorted(p.stem for p in BASES_DIR.glob("*.json"))


@app.get("/api/bases/{base_id}")
def get_base(base_id: str) -> BaseLayout:
    return load_base(base_id)


class SimRequest(BaseModel):
    troops: list[str] = ["hog_rider"]
    drop: tuple[int, int] = (2, 22)


@app.post("/api/bases/{base_id}/simulate")
def run_sim(base_id: str, req: SimRequest) -> SimResult:
    return simulate(load_base(base_id), req.troops, req.drop)


@app.websocket("/ws/battle/{base_id}")
async def battle_ws(ws: WebSocket, base_id: str):
    """Streams AgentEvent JSON, one per message. The UI shows them live."""
    await ws.accept()
    try:
        layout = load_base(base_id)
        for event in run_battle(layout):
            await ws.send_text(event.model_dump_json())
            await asyncio.sleep(0.8)  # pacing for the demo; remove when real LLM latency exists
    except WebSocketDisconnect:
        return
    except HTTPException as e:
        await ws.send_text(f'{{"agent":"system","type":"error","text":"{e.detail}","evidence":[]}}')
    await ws.close()


@app.get("/viewer")
def viewer():
    return FileResponse(ROOT / "frontend" / "dev_viewer.html")
