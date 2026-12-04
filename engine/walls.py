"""Wall compartments: flood-fill the grid, walls block, buildings get grouped by region.

Used by M2 (after detection) and by the demo-base generator. Owner: M2 / M3.
"""
from __future__ import annotations

from collections import deque

from shared.schemas import GRID_SIZE, BaseLayout


def region_map(walls: list[tuple[int, int]]) -> list[list[int]]:
    """Label every non-wall tile with a region id. Region 0 = connected to the map edge (outside)."""
    wall_set = {tuple(w) for w in walls}
    labels = [[-1] * GRID_SIZE for _ in range(GRID_SIZE)]  # [y][x]; -1 = unvisited, -2 = wall
    for x, y in wall_set:
        labels[y][x] = -2

    def fill(sx: int, sy: int, label: int) -> None:
        q = deque([(sx, sy)])
        labels[sy][sx] = label
        while q:
            x, y = q.popleft()
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < GRID_SIZE and 0 <= ny < GRID_SIZE and labels[ny][nx] == -1:
                    labels[ny][nx] = label
                    q.append((nx, ny))

    # outside region = everything reachable from the border
    for i in range(GRID_SIZE):
        for x, y in ((i, 0), (i, GRID_SIZE - 1), (0, i), (GRID_SIZE - 1, i)):
            if labels[y][x] == -1:
                fill(x, y, 0)
    nxt = 1
    for y in range(GRID_SIZE):
        for x in range(GRID_SIZE):
            if labels[y][x] == -1:
                fill(x, y, nxt)
                nxt += 1
    return labels


def compute_compartments(layout: BaseLayout) -> list[list[str]]:
    """Group building ids by the walled region their center tile is in (outside region excluded)."""
    labels = region_map(layout.walls)
    groups: dict[int, list[str]] = {}
    for b in layout.buildings:
        cx, cy = b.x + b.size // 2, b.y + b.size // 2
        lab = labels[cy][cx]
        if lab > 0:
            groups.setdefault(lab, []).append(b.id)
    return [ids for _, ids in sorted(groups.items())]
