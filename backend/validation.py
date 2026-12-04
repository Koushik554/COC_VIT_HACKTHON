"""Deep checks on a BaseLayout coming from a client (base editor) or the detector.

Pydantic checks types; this checks the things an attacker or a buggy editor can still get wrong:
huge lists (DoS), out-of-grid tiles (crash the engine), unknown types, duplicate ids, overlaps.
"""
from __future__ import annotations

from engine.simulator import STATS
from backend.security import BUILDING_ID_RE
from shared.schemas import GRID_SIZE, BaseLayout

SIZES = {k: v["size"] for k, v in {**STATS["defenses"], **STATS["non_defense"]}.items()}
MAX_BUILDINGS = 250
MAX_WALLS = 400
MAX_ERRORS = 20


def layout_errors(layout: BaseLayout) -> list[str]:
    errs: list[str] = []
    if len(layout.buildings) > MAX_BUILDINGS:
        return [f"too many buildings (max {MAX_BUILDINGS})"]
    if len(layout.walls) > MAX_WALLS:
        return [f"too many walls (max {MAX_WALLS})"]

    occupied: dict[tuple[int, int], str] = {}
    seen_ids: set[str] = set()
    for b in layout.buildings:
        if not BUILDING_ID_RE.fullmatch(b.id):
            errs.append("building id must be a-z, 0-9 or _ (max 40)")
            continue
        if b.id in seen_ids:
            errs.append(f"duplicate building id {b.id}")
        seen_ids.add(b.id)
        if b.type not in SIZES:
            errs.append(f"{b.id}: unknown type")
            continue
        if b.size != SIZES[b.type]:
            errs.append(f"{b.id}: size must be {SIZES[b.type]}")
        if b.x + b.size > GRID_SIZE or b.y + b.size > GRID_SIZE:
            errs.append(f"{b.id}: goes off the grid")
            continue
        for dx in range(b.size):
            for dy in range(b.size):
                t = (b.x + dx, b.y + dy)
                if t in occupied:
                    errs.append(f"{b.id} overlaps {occupied[t]}")
                    break
                occupied[t] = b.id
            else:
                continue
            break
        if not 1 <= b.level <= 30:
            errs.append(f"{b.id}: level out of range")

    seen_walls = set()
    for w in layout.walls:
        x, y = w
        if not (0 <= x < GRID_SIZE and 0 <= y < GRID_SIZE):
            errs.append(f"wall {list(w)} is off the grid")
        elif (x, y) in occupied:
            errs.append(f"wall {list(w)} sits on {occupied[(x, y)]}")
        elif (x, y) in seen_walls:
            errs.append(f"duplicate wall {list(w)}")
        seen_walls.add((x, y))
        if len(errs) >= MAX_ERRORS:
            break
    return errs[:MAX_ERRORS]
