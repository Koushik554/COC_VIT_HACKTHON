"""Detections (pixel boxes) -> BaseLayout on the 44x44 grid.  Owner: M2 (P2).

Used now with Gemini vision as a stand-in detector; P2's YOLO model plugs into the same
`to_layout()` later, so nothing downstream changes.

How it works (no corner clicking needed):
- Clash of Clans uses a fixed isometric camera: one tile is a diamond whose on-screen height is
  ISO_RATIO x its width. Grid x runs down-right on screen, grid y runs down-left.
- Zoom is unknown, so the tile width is estimated from the buildings themselves: a size-3 building's
  box is ~3 tiles wide. The median over all buildings is robust to a few bad boxes.
- A building's footprint is at the BOTTOM of its box (the art rises upward), so its ground center
  is the box's bottom minus half the footprint height.
- Absolute position on the map doesn't matter for the simulation, so the base is centered on the grid.
P2 can later replace the scale estimate with the plan's 3-corner affine transform if it's more accurate.
"""
from __future__ import annotations

import statistics
from collections import Counter
from dataclasses import dataclass

from engine.simulator import STATS
from engine.walls import compute_compartments
from shared.schemas import GRID_SIZE, BaseLayout, Building

ISO_RATIO = 0.75  # on-screen tile height / width for the CoC camera (tunable; measure it on real screenshots)
SIZES = {k: v["size"] for k, v in {**STATS["defenses"], **STATS["non_defense"]}.items()}
SEARCH_RADIUS = 2  # how far (tiles) a building may be nudged to resolve an overlap


@dataclass
class Detection:
    type: str
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 in pixels
    conf: float = 1.0


def _to_grid(px: float, py: float, tw: float, th: float) -> tuple[float, float]:
    """Screen pixel -> fractional grid coords (unshifted)."""
    return px / tw + py / th, py / th - px / tw



def _grass_or_ignored(h: int, s: int) -> bool:
    grass = 30 <= h <= 85 and s > 60
    bubble = 125 <= h <= 170 and s > 60  # pink/purple resource bubbles and UI glow
    return grass or bubble


def runs(tiles, axis):
    """straight runs (len>=3). axis 0: along x in a row y; axis 1: along y in a column x."""
    out = []
    lines = {}
    for x, y in tiles:
        k, v = (y, x) if axis == 0 else (x, y)
        lines.setdefault(k, set()).add(v)
    for k, vs in lines.items():
        vs = sorted(vs); start = prev = vs[0]
        for v in vs[1:] + [None]:
            if v is not None and v == prev + 1:
                prev = v; continue
            if prev - start + 1 >= 3: out.append((k, start, prev))
            if v is not None: start = prev = v
    return out


def nms(rs):
    """thick bands -> one line: among runs in adjacent lines overlapping each other, keep the
    lowest-on-screen (largest k) unless another is clearly longer."""
    rs = sorted(rs, key=lambda r: -r[0]); kept = []
    for k, a, b in rs:
        dup = False
        for k2, a2, b2 in kept:
            if 0 < k2 - k <= 2 and min(b, b2 + 1) - max(a, a2 - 1) >= 0.5 * (b - a + 1):
                dup = True; break
        if not dup: kept.append((k, a, b))
    return kept


def bridge(rs, occupied, axis, max_gap=5):
    """join collinear runs separated by a short gap of free tiles (wall hidden behind a building's art)"""
    by = {}
    for k, a, b in rs: by.setdefault(k, []).append([a, b])
    out = []
    for k, segs in by.items():
        segs.sort(); merged = [segs[0]]
        for a, b in segs[1:]:
            pa, pb = merged[-1]
            gap = [(t, k) if axis == 0 else (k, t) for t in range(pb + 1, a)]
            if a - pb - 1 <= max_gap and not any(g in occupied for g in gap):
                merged[-1][1] = max(pb, b)
            else:
                merged.append([a, b])
        out += [(k, a, b) for a, b in merged]
    return out


def extend(h, v, occupied, reach=4):
    """grow each run's ends until they touch a perpendicular wall (walls meet at corners)"""
    def tiles_h(): return {(x, k) for k, a, b in h for x in range(a, b + 1)}
    def tiles_v(): return {(k, y) for k, a, b in v for y in range(a, b + 1)}
    H, V = tiles_h(), tiles_v()
    def grow(runs, other, axis):
        res = []
        for k, a, b in runs:
            for d, end in ((-1, a), (1, b)):
                for step in range(1, reach + 1):
                    t = end + d * step
                    tile = (t, k) if axis == 0 else (k, t)
                    if tile in occupied or not (0 <= t < GRID_SIZE): break
                    if tile in other:
                        if d < 0: a = t
                        else: b = t
                        break
            res.append((k, a, b))
        return res
    return grow(h, V, 0), grow(v, H, 1)


def build_walls(cand: set, occupied: set) -> set[tuple[int, int]]:
    """Wall candidates -> straight wall lines (walls in CoC always run along grid rows/columns)."""
    h = bridge(nms(runs(cand, 0)), occupied, 0); v = bridge(nms(runs(cand, 1)), occupied, 1)
    h, v = extend(h, v, occupied)
    walls = {(x, k) for k, a, b in h for x in range(a, b + 1)} | {(k, y) for k, a, b in v for y in range(a, b + 1)}
    return walls - occupied


def sample_walls(img, tw: float, th: float, off_x: float, off_y: float,
                 boxes: list[tuple[float, float, float, float]], occupied: set) -> set[tuple[int, int]]:
    """Walls without a model: project every grid tile onto the screenshot and look at its colour.
    Grass is green; a tile that isn't grass, isn't under a detected building's box and sits inside
    the built-up area is a wall candidate. Candidates are turned into straight wall lines by build_walls().
    Works for any wall level (we only test 'not grass'), but needs a normal green-grass scenery."""
    import cv2
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    ih, iw = hsv.shape[:2]
    xs = [x for x, _ in occupied] or [0]
    ys = [y for _, y in occupied] or [0]
    x_lo, x_hi, y_lo, y_hi = min(xs), max(xs), min(ys), max(ys)
    cand = set()
    for ty in range(y_lo, y_hi + 1):
        for tx in range(x_lo, x_hi + 1):
            if (tx, ty) in occupied:
                continue
            gx, gy = tx + 0.5 - off_x, ty + 0.5 - off_y
            px, py = (gx - gy) * tw / 2, (gx + gy) * th / 2 - th * 0.35  # wall art sits above the ground point
            if not (0 <= px < iw and 0 <= py < ih):
                continue
            if any(x0 <= px <= x1 and y0 <= py <= y1 for x0, y0, x1, y1 in boxes):
                continue
            h, s_, _ = hsv[int(py), int(px)]
            if not _grass_or_ignored(int(h), int(s_)):
                cand.add((tx, ty))

    return build_walls(cand, occupied)


def to_layout(dets: list[Detection], town_hall: int, base_id: str, image_bgr=None
              ) -> tuple[BaseLayout, list[str]]:
    """dets: building boxes from any detector. image_bgr (optional): the screenshot, used to read walls."""
    warnings: list[str] = []
    dets = [d for d in dets if d.type in SIZES and d.type != "wall"]
    if not dets:
        raise ValueError("no recognisable buildings in the image")

    ratios = [(d.box[2] - d.box[0]) / SIZES[d.type] for d in dets if SIZES[d.type] >= 2]
    tw = statistics.median(ratios or [(d.box[2] - d.box[0]) / SIZES[d.type] for d in dets])
    th = tw * ISO_RATIO

    # fractional top-left tile of every building
    raw = []
    for d in dets:
        size = SIZES[d.type]
        cx = (d.box[0] + d.box[2]) / 2
        cy = d.box[3] - size * th / 2
        gx, gy = _to_grid(cx, cy, tw, th)
        raw.append((d, size, gx - size / 2, gy - size / 2))

    # center the base on the grid
    min_x = min(r[2] for r in raw)
    max_x = max(r[2] + r[1] for r in raw)
    min_y = min(r[3] for r in raw)
    max_y = max(r[3] + r[1] for r in raw)
    if max_x - min_x > GRID_SIZE or max_y - min_y > GRID_SIZE:
        warnings.append("buildings spread wider than the grid; scale estimate may be off")
    off_x = (GRID_SIZE - (max_x - min_x)) / 2 - min_x
    off_y = (GRID_SIZE - (max_y - min_y)) / 2 - min_y

    occupied: dict[tuple[int, int], str] = {}
    buildings: list[Building] = []
    counts: Counter = Counter()

    def fits(x: int, y: int, size: int) -> bool:
        return (0 <= x and 0 <= y and x + size <= GRID_SIZE and y + size <= GRID_SIZE
                and all((x + i, y + j) not in occupied for i in range(size) for j in range(size)))

    # place big buildings first: they are the most reliable and hardest to fit
    for d, size, fx, fy in sorted(raw, key=lambda r: -r[1]):
        bx, by = round(fx + off_x), round(fy + off_y)
        spots = sorted(((bx + i, by + j) for i in range(-SEARCH_RADIUS, SEARCH_RADIUS + 1)
                        for j in range(-SEARCH_RADIUS, SEARCH_RADIUS + 1)),
                       key=lambda p: abs(p[0] - bx) + abs(p[1] - by))
        spot = next((p for p in spots if fits(p[0], p[1], size)), None)
        counts[d.type] += 1
        bid = f"{d.type}_{counts[d.type]}"
        if spot is None:
            warnings.append(f"{bid}: dropped, no free space near its detected position")
            continue
        if spot != (bx, by):
            warnings.append(f"{bid}: nudged {abs(spot[0] - bx) + abs(spot[1] - by)} tile(s) to avoid an overlap")
        for i in range(size):
            for j in range(size):
                occupied[(spot[0] + i, spot[1] + j)] = bid
        buildings.append(Building(id=bid, type=d.type, level=1, level_source="th_default",
                                  x=spot[0], y=spot[1], size=size, conf=round(d.conf, 2)))

    walls: set[tuple[int, int]] = set()
    if image_bgr is not None:
        boxes = [d.box for d in dets]
        walls = sample_walls(image_bgr, tw, th, off_x, off_y, boxes, set(occupied))
        if not walls:
            warnings.append("no walls found in the image; draw them in the base editor")
        elif not compute_compartments(BaseLayout(base_id=base_id, town_hall=town_hall, source="detector",
                                                 buildings=buildings, walls=sorted(walls))):
            warnings.append("walls were read approximately and don't close any compartment yet: "
                            "ground troops may slip through the gaps until you fix walls in the base editor")

    layout = BaseLayout(base_id=base_id, town_hall=town_hall, source="detector",
                        buildings=buildings, walls=sorted(walls))
    layout.compartments = compute_compartments(layout)
    return layout, warnings


# ---------------- self-check for the evaluation page ----------------
def synthetic_boxes(layout: BaseLayout, tw: float = 20.0, ox: float = 500.0, oy: float = 40.0,
                    art: float = 1.2) -> list[Detection]:
    """Render a known layout through the isometric camera model into detector-style boxes
    (art = how tall building graphics rise above their footprint, in footprint heights)."""
    th = tw * ISO_RATIO
    dets = []
    for b in layout.buildings:
        s = b.size
        gx, gy = b.x + s / 2, b.y + s / 2
        cx, cy = ox + (gx - gy) * tw / 2, oy + (gx + gy) * th / 2
        bottom = cy + s * th / 2
        dets.append(Detection(type=b.type, box=(cx - s * tw / 2, bottom - s * th - art * s * th, cx + s * tw / 2, bottom)))
    return dets


def placement_accuracy(layout: BaseLayout) -> float:
    """Share of buildings the mapper puts on exactly the right tile (relative to the Town Hall)
    when fed perfect boxes. Measures the mapping math alone, not a detector."""
    out, _ = to_layout(synthetic_boxes(layout), layout.town_hall, "selfcheck")

    def rel(lay):
        th = next((b for b in lay.buildings if b.type == "town_hall"), lay.buildings[0])
        return sorted((b.type, b.x - th.x, b.y - th.y) for b in lay.buildings)
    a, b = rel(layout), rel(out)
    return sum(x == y for x, y in zip(a, b)) / max(1, len(a))
