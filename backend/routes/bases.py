"""Bases: list, read, save (base editor), simulate."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from backend import db
from backend.config import ROOT
from backend.security import check_base_id, rate_limit, require_write_key
from backend.validation import layout_errors
from engine.simulator import TROOPS, simulate, troops_available
from engine.walls import compute_compartments
from shared.schemas import GRID_SIZE, BaseLayout, SimResult

router = APIRouter(prefix="/api/bases", tags=["bases"])
DEMO_DIR = (ROOT / "data" / "demo_bases").resolve()


def load_base(base_id: str) -> BaseLayout:
    """Saved (editor) bases first, then read-only demo files. base_id is regex-checked first,
    and the demo path is re-checked after resolving, so no path traversal is possible."""
    check_base_id(base_id)
    saved = db.get_base(base_id)
    if saved:
        return BaseLayout.model_validate_json(saved)
    f = (DEMO_DIR / f"{base_id}.json").resolve()
    if f.parent != DEMO_DIR or not f.is_file():
        raise HTTPException(404, "base not found")
    return BaseLayout.model_validate_json(f.read_text(encoding="utf-8"))


@router.get("")
def list_bases() -> list[str]:
    return sorted({p.stem for p in DEMO_DIR.glob("*.json")} | set(db.list_bases()))


@router.get("/{base_id}")
def get_base(base_id: str) -> BaseLayout:
    return load_base(base_id)


@router.put("/{base_id}", dependencies=[Depends(require_write_key), Depends(rate_limit("write"))])
def save_base(base_id: str, layout: BaseLayout) -> BaseLayout:
    """Base editor save. The server recomputes compartments: never trust client-side derived data."""
    check_base_id(base_id)
    if base_id.startswith("demo_"):
        raise HTTPException(403, "demo bases are read-only; save under a new id")
    if layout.base_id != base_id:
        raise HTTPException(422, "base_id in body must match the URL")
    errors = layout_errors(layout)
    if errors:
        raise HTTPException(422, errors)
    layout.source = "editor"
    layout.compartments = compute_compartments(layout)
    db.save_base(base_id, layout.model_dump_json())
    return layout


Coord = Annotated[int, Field(ge=0, lt=GRID_SIZE)]


class SimRequest(BaseModel):
    troops: list[str] = Field(default_factory=lambda: ["hog_rider"], min_length=1, max_length=4)
    drop: tuple[Coord, Coord] = (2, 22)

    @field_validator("troops")
    @classmethod
    def known_troops(cls, v: list[str]) -> list[str]:
        unknown = [t for t in v if t not in TROOPS]
        if unknown:
            raise ValueError(f"unknown troops; allowed: {sorted(TROOPS)}")
        return v


@router.post("/{base_id}/simulate", dependencies=[Depends(rate_limit("simulate"))])
def run_sim(base_id: str, req: SimRequest) -> SimResult:
    layout = load_base(base_id)
    missing = set(req.troops) - troops_available(layout.town_hall)
    if missing:
        raise HTTPException(422, f"not available at Town Hall {layout.town_hall}: {sorted(missing)}")
    return simulate(layout, req.troops, req.drop)
