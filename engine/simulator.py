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

import copy
import heapq
import json
import math
from functools import lru_cache
from pathlib import Path

from engine.walls import region_map
from shared.schemas import GRID_SIZE, BaseLayout, CCRange, SimResult, TroopPath, Warning

STATS = json.loads((Path(__file__).resolve().parents[1] / "data" / "game_stats.json").read_text())
DEFENSES = STATS["defenses"]
TROOPS = STATS["troops"]


@lru_cache(maxsize=32)
def stats_for(th: int) -> tuple[dict, dict]:
    """(defenses, troops) with dps/hp replaced by th_overrides[th] when we have numbers for that TH.
    Ranges, sizes and targeting never change with level, so only those values are overridden."""
    d, t = copy.deepcopy(DEFENSES), copy.deepcopy(TROOPS)
    over = STATS.get("th_overrides", {}).get(str(th), {})
    for name, vals in over.get("defenses", {}).items():
        d[name].update(vals)
    for name, vals in over.get("troops", {}).items():
        t[name].update(vals)
    return d, t


def troops_available(th: int) -> set[str]:
    return {name for name, st in TROOPS.items() if st.get("unlock_th", 1) <= th}


def spells_available(th: int) -> list[str]:
    return sorted(n for n, st in STATS.get("spells", {}).items() if not n.startswith("_") and st["unlock_th"] <= th)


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
        dps = stats_for(layout.town_hall)[0][b.type]["dps"]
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
    return _walk(layout, troop, drop, max_targets)[0]


def _walk(layout: BaseLayout, troop: str, drop: tuple[int, int], max_targets: int = 6):
    """Walk the troop target-to-target (nearest first). Destroyed buildings stop blocking.
    Returns (tiles, arrivals) where arrivals = [(index in tiles, building destroyed there)]."""
    st = TROOPS[troop]
    arrivals = []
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
        arrivals.append((len(full) - 1, target))
        alive.remove(target)
        layout = layout.model_copy(update={"buildings": [b for b in layout.buildings if b.id != target.id]})
    return full, arrivals


def building_hp(b, th: int) -> float:
    defs = stats_for(th)[0]
    if b.type in defs and "hp" in defs[b.type]:
        return defs[b.type]["hp"]
    return STATS["non_defense_hp_by_size"].get(str(b.size), 800)


def army_count(th: int, troop: str, n_types: int) -> int:
    """How many of this troop a full army holds when camp space is split evenly across n_types."""
    caps = STATS["army_capacity"]
    capacity = caps.get(str(th), caps["default"])
    return max(1, round(capacity / n_types / TROOPS[troop]["housing"]))


def simulate(layout: BaseLayout, troops: list[str], drop: tuple[int, int] = (2, 22),
             group_size: int | None = None) -> SimResult:
    """group_size=None: derive each troop's count from army camp capacity and housing space."""
    ground, air = heatmap(layout, air=False), heatmap(layout, air=True)
    traps = trap_map(layout)
    cc = cc_range(layout)
    paths, dmg, warnings = [], {}, []
    for troop in troops:
        st = stats_for(layout.town_hall)[1][troop]
        tiles, arrivals = _walk(layout, troop, drop)
        # Time-stepped damage: walk tile by tile; at each target the group spends time destroying it,
        # and a destroyed defense stops shooting for the rest of the attack.
        defs_th = stats_for(layout.town_hall)[0]
        shooters = [b for b in defenses(layout) if _hits(b, st["air"]) and defs_th[b.type]["dps"] > 0]
        alive = {b.id for b in shooters}
        arrive_at = {i: b for i, b in arrivals}
        seconds_per_tile = 16 / st["speed"]
        count = group_size or army_count(layout.town_hall, troop, len(troops))
        group_dps = max(st["dps"], 1) * count
        taken = 0.0
        alive_at_tile = []
        for i, (x, y) in enumerate(tiles):
            incoming = sum(defs_th[b.type]["dps"] for b in shooters if b.id in alive and _covers(b, x, y))
            taken += incoming * seconds_per_tile
            if i in arrive_at:
                target = arrive_at[i]
                taken += incoming * building_hp(target, layout.town_hall) / group_dps  # time to destroy it
                alive.discard(target.id)
            alive_at_tile.append(set(alive))
        dmg[troop] = round(taken / (st["hp"] * count), 2)
        paths.append(TroopPath(troop=troop, tiles=tiles))

        warned = set()
        for i, (x, y) in enumerate(tiles):
            for b in defenses(layout):
                if (b.type in DANGEROUS and b.id not in warned and b.id in alive_at_tile[i]
                        and _hits(b, st["air"]) and _covers(b, x, y)):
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
