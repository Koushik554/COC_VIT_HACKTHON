"""Shared data contracts for WarMind. FROZEN after hour 0.

Every module imports from here. Do NOT change a field without telling the team lead:
M2 produces BaseLayout -> M3, M4, M6 consume
M3 produces SimResult  -> M4, M6 consume
M4 produces AgentEvent -> WebSocket -> M6
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

GRID_SIZE = 44  # Clash of Clans village grid is 44x44 tiles

Tile = tuple[int, int]  # (x, y), 0..43


# ---------- BaseLayout (M2 -> M3, M4, M6) ----------
class Building(BaseModel):
    id: str = Field(..., examples=["inferno_1"])
    type: str = Field(..., examples=["inferno_tower"])  # must be a key in data/game_stats.json
    level: int
    level_source: Literal["th_default", "user", "api"] = "th_default"
    x: int = Field(..., ge=0, lt=GRID_SIZE)  # top-left tile
    y: int = Field(..., ge=0, lt=GRID_SIZE)
    size: int = Field(..., ge=1, le=4)
    conf: float = Field(1.0, ge=0, le=1)  # detector confidence; 1.0 for hand-made/editor


class BaseLayout(BaseModel):
    base_id: str
    town_hall: int = Field(..., ge=1, le=17)
    source: Literal["detector", "editor", "demo"]
    buildings: list[Building]
    walls: list[Tile] = []
    compartments: list[list[str]] = []  # each = list of building ids enclosed together


# ---------- SimResult (M3 -> M4, M6) ----------
class CCRange(BaseModel):
    center: tuple[float, float]
    radius: float


class TroopPath(BaseModel):
    troop: str
    tiles: list[Tile]


class Warning(BaseModel):
    id: str
    text: str
    tile: Optional[Tile] = None


class SimResult(BaseModel):
    heatmap: list[list[float]]  # [y][x], 44x44, summed DPS covering each tile
    trap_map: list[list[float]]  # [y][x], 0..1 likelihood
    cc_range: Optional[CCRange] = None
    paths: list[TroopPath] = []
    est_damage_taken: dict[str, float] = {}  # troop -> fraction of HP lost (0..1+)
    warnings: list[Warning] = []


# ---------- AgentEvent (M4 -> WebSocket -> M6) ----------
class Evidence(BaseModel):
    source: Literal["simulator", "api", "detector", "solver", "profile"]
    ref: str  # e.g. "warnings.w1", "est_damage_taken.hog_rider"


class AgentEvent(BaseModel):
    agent: Literal["scout", "tactician", "critic", "economy", "chief", "system"]
    type: Literal["propose", "reject", "approve", "info", "error"]
    text: str
    evidence: list[Evidence] = []
    round: int = 0


# ---------- Player profile (M5, persisted in SQLite) ----------
class PlayerProfile(BaseModel):
    tag: str
    name: str = ""
    town_hall: int
    troops: dict[str, int] = {}  # troop -> level
    heroes: dict[str, int] = {}  # hero -> level
    heroes_upgrading: list[str] = []  # from builder screenshot / edit form
    builders_free: int = 0
    lab_busy_until: Optional[str] = None  # ISO datetime
    war_days: list[str] = []  # ISO dates that must keep heroes available (CWL etc.)
