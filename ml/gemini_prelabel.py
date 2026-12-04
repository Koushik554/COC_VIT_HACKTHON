"""Draft YOLO labels from Gemini, so P2 corrects boxes instead of drawing every one by hand.

Usage (repo root, venv active, GEMINI_API_KEY in .env):
    python -m ml.gemini_prelabel path/to/screenshots ml/datasets/prelabeled [--limit 50]

Output (YOLO format, uploads straight into Roboflow as "YOLOv8"):
    <out>/images/<name>.png    cleaned + downscaled copy of each screenshot (metadata stripped)
    <out>/labels/<name>.txt    one line per box: class_id cx cy w h (all 0-1)
    <out>/data.yaml            class names in perception/classes.py order

These labels are DRAFTS. Gemini mislabels some buildings and misses others (we measured this on
data/samples/th5_video_frame.png): review every image in Roboflow before training.
Walls are not pre-labelled (Gemini can't draw them reliably).

Re-running skips images that already have a label file, so an interrupted run just continues.
~30 s per image on the free Gemini tier.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

from backend.images import safe_image, sniff
from backend.llm import LLMUnavailable, generate_json
from backend.routes.upload import _Scan, _scan_task
from perception.classes import CLASS_ID, CLASSES

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def to_yolo_lines(scan: _Scan) -> list[str]:
    """Gemini box_2d [ymin, xmin, ymax, xmax] (0-1000) -> YOLO 'id cx cy w h' (0-1). Bad boxes dropped."""
    lines = []
    for b in scan.buildings:
        if b.type not in CLASS_ID or b.type == "wall" or len(b.box_2d) != 4:
            continue
        y0, x0, y1, x1 = (min(1000.0, max(0.0, float(v))) / 1000 for v in b.box_2d)
        w, h = x1 - x0, y1 - y0
        if w <= 0.002 or h <= 0.002:
            continue
        lines.append(f"{CLASS_ID[b.type]} {x0 + w / 2:.6f} {y0 + h / 2:.6f} {w:.6f} {h:.6f}")
    return lines


def data_yaml() -> str:
    names = "\n".join(f"  {i}: {n}" for i, n in enumerate(CLASSES))
    return f"train: images\nval: images\nnames:\n{names}\n"  # no path: -> relative to this yaml


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--limit", type=int, default=0, help="stop after N new images (0 = all)")
    args = ap.parse_args()

    files = sorted(p for p in args.src.iterdir() if p.is_file() and not p.is_symlink()
                   and p.suffix.lower() in IMAGE_SUFFIXES)
    (args.out / "images").mkdir(parents=True, exist_ok=True)
    (args.out / "labels").mkdir(parents=True, exist_ok=True)
    (args.out / "data.yaml").write_text(data_yaml(), encoding="utf-8")

    done = skipped = failed = 0
    for f in files:
        stem = re.sub(r"[^A-Za-z0-9_-]", "_", f.stem)[:80]
        label_path = args.out / "labels" / f"{stem}.txt"
        if label_path.exists():
            skipped += 1
            continue
        if args.limit and done >= args.limit:
            break
        data = f.read_bytes()
        if sniff(data) is None:
            print(f"skip  {f.name}: not a PNG/JPEG/WEBP")
            continue
        try:
            png = safe_image(data)
        except Exception as e:  # HTTPException from the validator: too big, damaged, bomb
            print(f"skip  {f.name}: {getattr(e, 'detail', e)}")
            continue
        t0 = time.monotonic()
        try:
            scan = generate_json(_scan_task(), _Scan, images=[(png, "image/png")], purpose="prelabel")
        except LLMUnavailable as e:
            failed += 1
            print(f"FAIL  {f.name}: {e}")
            if failed >= 3:
                print("3 failures: stopping (quota or network). Re-run later; finished images are kept.")
                break
            continue
        lines = to_yolo_lines(scan)
        (args.out / "images" / f"{stem}.png").write_bytes(png)
        label_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        done += 1
        print(f"ok    {f.name}: {len(lines)} boxes in {time.monotonic() - t0:.0f}s")

    print(f"\n{done} labelled, {skipped} already done, {failed} failed -> {args.out}")
    print("Next: upload images/ + labels/ to Roboflow (format YOLOv8) and FIX every box before training.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
