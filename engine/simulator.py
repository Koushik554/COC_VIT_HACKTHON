"""Verification engine baseline (M3). Deterministic, no LLM.

Gives every module real numbers from hour 1. Owner M3 improves it, but keeps
the `simulate()` signature and the SimResult format.

Model (keep it explainable, not perfect):
- heatmap[y][x]  = summed DPS of every defense whose range covers the tile (ground or air)
- trap_map[y][x] = 0..1, empty tiles inside walls that are close to defenses
- paths          = A* from the drop tile through the troop's next targets
- est_damage_taken[troop] = DPS taken along the path / (troop HP * group size)
"""
from __future__ import annotations

import heapq
import json
import math
from pathlib import Path

from engine.walls import region_map
from shared.schemas import GRID_SIZE, BaseLayout, CCRange, SimResult, TroopPath, Warning

STATS = json.loads((Path(__file__).resolve().parents[1] / "data" / "game_stats.json").read_text())
DEFENSES = STATS["defenses"]
TROOPS = STATS["troops"]
DANGEROUS = {"inferno_tower", "x_bow", "eagle_artillery", "scattershot", "bomb_tower"}

Grid = list[list[float]]


def _center(b) -> tuple[float, float]:
    return b.x + b.size / 2, b.y + b.size / 2


def _covers(b, tx: int, ty: int) -> bool:
    st = DEFENSES[b.type]
    cx, cy = _center(b)
    d = math.hypot(tx + 0.5 - cx, ty + 0.5 - cy)
    return st["range_min"] <= d <= st["range"] + b.size / 2


def _hits(b, air: bool) -> bool:
    t = DEFENSES[b.type]["targets"]
    return t == "both" or (t == "air") == air


def defenses(layout: BaseLayout):
    return [b for b in layout.buildings if b.type in DEFENSES]


def heatmap(layout: BaseLayout, air: bool = False) -> Grid:
    grid = [[0.0] * GRID_SIZE for _ in range(GRID_SIZE)]
    for b in defenses(layout):
        if not _hits(b, air):
            continue
        dps = DEFENSES[b.type]["dps"]
        for ty in range(GRID_SIZE):
            for tx in range(GRID_SIZE):
                if _covers(b, tx, ty):
                    grid[ty][tx] += dps
    return grid


def occupancy(layout: BaseLayout) -> dict[tuple[int, int], str]:
    occ = {}
    for b in layout.buildings:
        for dx in range(b.size):
            for dy in range(b.size):
                occ[(b.x + dx, b.y + dy)] = b.id
    return occ


def trap_map(layout: BaseLayout) -> Grid:
    """Traps are hidden: score empty tiles inside walls by how many defenses are within 4 tiles."""
    labels = region_map(layout.walls)
    occ = occupancy(layout)
    centers = [_center(b) for b in defenses(layout)]
    grid = [[0.0] * GRID_SIZE for _ in range(GRID_SIZE)]
    for ty in range(GRID_SIZE):
        for tx in range(GRID_SIZE):
            if (tx, ty) in occ or labels[ty][tx] < 0:
                continue
            near = sum(1 for cx, cy in centers if math.hypot(tx + 0.5 - cx, ty + 0.5 - cy) <= 4)
            inside = 1.0 if labels[ty][tx] > 0 else 0.3
            grid[ty][tx] = round(min(1.0, near / 4) * inside, 3)
    return grid


def cc_range(layout: BaseLayout) -> CCRange | None:
    cc = next((b for b in layout.buildings if b.type == "clan_castle"), None)
    if not cc:
        return None
    return CCRange(center=_center(cc), radius=STATS["non_defense"]["clan_castle"]["troop_range"])


def _astar(start, goal_tiles: set, blocked: set, walls: set, wall_cost: float):
    def h(t):
        return min(abs(t[0] - g[0]) + abs(t[1] - g[1]) for g in goal_tiles)

    openq = [(h(start), 0.0, start)]
    came, cost = {start: None}, {start: 0.0}
    while openq:
        _, g, cur = heapq.heappop(openq)
        if cur in goal_tiles:
            path = []
            while cur:
                path.append(cur)
                cur = came[cur]
            return path[::-1]
        if g > cost[cur]:
            continue
        x, y = cur
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            n = (nx, ny)
            if not (0 <= nx < GRID_SIZE and 0 <= ny < GRID_SIZE) or (n in blocked and n not in goal_tiles):
                continue
            ng = g + (wall_cost if n in walls else 1.0)
            if ng < cost.get(n, 1e9):
                cost[n], came[n] = ng, cur
                heapq.heappush(openq, (ng + h(n), ng, n))
    return []


def troop_path(layout: BaseLayout, troop: str, drop: tuple[int, int], max_targets: int = 6) -> list:
    """Walk the troop target-to-target (nearest first). Destroyed buildings stop blocking."""
    st = TROOPS[troop]
    alive = [b for b in layout.buildings
             if st["target"] != "defenses" or b.type in DEFENSES]
    walls = {tuple(w) for w in layout.walls}
    wall_cost = 1.0 if st.get("jumps_walls") or st["air"] else 8.0
    pos, full = drop, [drop]
    for _ in range(max_targets):
        if not alive:
            break
        target = min(alive, key=lambda b: math.dist(pos, _center(b)))
        blocked = set(occupancy(layout).keys()) if not st["air"] else set()
        goal = {(target.x + dx, target.y + dy) for dx in range(target.size) for dy in range(target.size)}
        seg = _astar(pos, goal, blocked, walls if not st["air"] else set(), wall_cost)
        if not seg:
            break
        full += seg[1:]
        pos = seg[-1]
        alive.remove(target)
        layout = layout.model_copy(update={"buildings": [b for b in layout.buildings if b.id != target.id]})
    return full


def simulate(layout: BaseLayout, troops: list[str], drop: tuple[int, int] = (2, 22),
             group_size: int = 10) -> SimResult:
    ground, air = heatmap(layout, air=False), heatmap(layout, air=True)
    traps = trap_map(layout)
    cc = cc_range(layout)
    paths, dmg, warnings = [], {}, []
    for troop in troops:
        st = TROOPS[troop]
        tiles = troop_path(layout, troop, drop)
        heat = air if st["air"] else ground
        seconds_per_tile = 16 / st["speed"]
        taken = sum(heat[y][x] for x, y in tiles) * seconds_per_tile
        dmg[troop] = round(taken / (st["hp"] * group_size), 2)
        paths.append(TroopPath(troop=troop, tiles=tiles))

        warned = set()
        for x, y in tiles:
            for b in defenses(layout):
                if b.type in DANGEROUS and b.id not in warned and _hits(b, st["air"]) and _covers(b, x, y):
                    warned.add(b.id)
                    warnings.append(Warning(id=f"w{len(warnings) + 1}",
                                            text=f"{troop} path enters {b.id} range", tile=(x, y)))
            if not st["air"] and traps[y][x] >= 0.75 and "trap" not in warned:
                warned.add("trap")
                warnings.append(Warning(id=f"w{len(warnings) + 1}",
                                        text=f"{troop} path crosses a likely trap zone", tile=(x, y)))
            if cc and "cc" not in warned and math.dist((x + 0.5, y + 0.5), cc.center) <= cc.radius:
                warned.add("cc")
                warnings.append(Warning(id=f"w{len(warnings) + 1}",
                                        text=f"{troop} path triggers Clan Castle troops", tile=(x, y)))
    return SimResult(heatmap=ground, trap_map=traps, cc_range=cc, paths=paths,
                     est_damage_taken=dmg, warnings=warnings)
