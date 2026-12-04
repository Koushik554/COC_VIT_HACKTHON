"""Generate the 3 hand-made demo bases into data/demo_bases/. Owner: M7.

Run from the repo root:  python -m data.make_demo_bases
Edit the BASE_01 list to tweak the layout; the script refuses overlapping buildings.
"""
from __future__ import annotations

import json
from pathlib import Path

from engine.walls import compute_compartments
from shared.schemas import GRID_SIZE, BaseLayout, Building

STATS = json.loads((Path(__file__).parent / "game_stats.json").read_text())
SIZES = {k: v["size"] for k, v in {**STATS["defenses"], **STATS["non_defense"]}.items()}

# (type, x, y) top-left tile. Core walls: (16..27), outer walls: (8..35).
BASE_01 = [
    # core
    ("town_hall", 21, 21), ("eagle_artillery", 21, 17), ("inferno_tower", 17, 17),
    ("inferno_tower", 25, 25), ("clan_castle", 17, 20), ("x_bow", 17, 24),
    ("hidden_tesla", 25, 17), ("hidden_tesla", 25, 21),
    # middle ring
    ("air_defense", 11, 11), ("air_defense", 30, 11), ("air_defense", 11, 30), ("air_defense", 30, 30),
    ("wizard_tower", 21, 10), ("wizard_tower", 21, 31), ("wizard_tower", 10, 21), ("wizard_tower", 31, 21),
    ("x_bow", 14, 13), ("x_bow", 27, 28),
    ("mortar", 26, 13), ("mortar", 14, 28), ("bomb_tower", 13, 17),
    ("scattershot", 28, 17), ("scattershot", 17, 29),
    ("air_sweeper", 29, 25), ("archer_tower", 13, 24), ("archer_tower", 24, 29),
    ("cannon", 17, 11), ("cannon", 27, 32), ("inferno_tower", 28, 22),
    ("dark_storage", 13, 21), ("laboratory", 25, 9),
    # outside the walls
    ("gold_storage", 3, 3), ("elixir_storage", 38, 3), ("gold_mine", 3, 38), ("elixir_collector", 38, 38),
    ("army_camp", 20, 2), ("army_camp", 20, 38), ("barracks", 2, 20), ("builder_hut", 40, 20),
]


def rect_walls(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    w = [(x, y0) for x in range(x0, x1 + 1)] + [(x, y1) for x in range(x0, x1 + 1)]
    w += [(x0, y) for y in range(y0 + 1, y1)] + [(x1, y) for y in range(y0 + 1, y1)]
    return w


def build(base_id: str, th: int, items, walls, transform=None, drop=()) -> BaseLayout:
    occupied: dict[tuple[int, int], str] = {}
    buildings, counts = [], {}
    wall_set = set(walls)
    for typ, x, y in items:
        if typ in drop:
            continue
        size = SIZES[typ]
        if transform:
            x, y = transform(x, y, size)
        counts[typ] = counts.get(typ, 0) + 1
        bid = f"{typ}_{counts[typ]}"
        for dx in range(size):
            for dy in range(size):
                t = (x + dx, y + dy)
                assert 0 <= t[0] < GRID_SIZE and 0 <= t[1] < GRID_SIZE, f"{bid} off grid"
                assert t not in occupied, f"{bid} overlaps {occupied[t]} at {t}"
                assert t not in wall_set, f"{bid} sits on a wall at {t}"
                occupied[t] = bid
        # TODO(M7): replace with the max level for this Town Hall (plan loophole #3)
        buildings.append(Building(id=bid, type=typ, level=1, x=x, y=y, size=size))
    layout = BaseLayout(base_id=base_id, town_hall=th, source="demo", buildings=buildings, walls=walls)
    layout.compartments = compute_compartments(layout)
    return layout


def main() -> None:
    walls = rect_walls(16, 16, 27, 27) + rect_walls(8, 8, 35, 35)
    mirror = lambda x, y, s: (GRID_SIZE - x - s, y)  # noqa: E731
    transpose = lambda x, y, s: (y, x)  # noqa: E731
    mirror_walls = [(GRID_SIZE - 1 - x, y) for x, y in walls]
    transpose_walls = [(y, x) for x, y in walls]
    bases = [
        build("demo_01", 14, BASE_01, walls),
        build("demo_02", 13, BASE_01, mirror_walls, transform=mirror),
        build("demo_03", 12, BASE_01, transpose_walls, transform=transpose, drop=("scattershot",)),
    ]
    out = Path(__file__).parent / "demo_bases"
    out.mkdir(exist_ok=True)
    for b in bases:
        (out / f"{b.base_id}.json").write_text(b.model_dump_json(indent=1))
        print(f"wrote {b.base_id}: {len(b.buildings)} buildings, {len(b.walls)} walls, "
              f"{len(b.compartments)} compartments")


if __name__ == "__main__":
    main()
