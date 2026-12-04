"""Turn one or more downloaded YOLO datasets (e.g. Roboflow "YOLOv8" exports) into ONE dataset that uses
our frozen class list (perception/classes.py). Owner: M1 (P2).

    python -m ml.prepare_dataset ml/datasets/raw/roboflow_a [ml/datasets/raw/roboflow_b ...] \
        --out ml/datasets/warmind [--map "Inferno T=inferno_tower" ...] [--val 0.2]

What it does:
- reads each source's data.yaml class names and maps them to OUR names (normalising case, spaces,
  "lvl 12" suffixes and common aliases like "xbow", "TH", "CC"); unknown classes are dropped and reported
- rewrites every label file with OUR class ids, skipping malformed lines (a downloaded dataset is untrusted)
- copies images, merges sources, makes a train/val split if a source has no validation set
- writes data.yaml (our class order) and report.json (what was mapped, dropped, counted)

Then zip the --out folder and upload it to Colab (ml/train_colab.ipynb).
Never runs code from a dataset: it only reads YAML class names, label text and image files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

from perception.classes import CLASS_ID, CLASSES

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
SPLITS = {"train": "train", "valid": "val", "val": "val", "test": "val"}  # test folds into val

ALIASES = {
    "th": "town_hall", "townhall": "town_hall", "towhall": "town_hall", "town_hall": "town_hall",
    "cc": "clan_castle", "clancastle": "clan_castle", "clan_castle": "clan_castle",
    "cannon": "cannon",
    "archertower": "archer_tower", "archer_tower": "archer_tower", "at": "archer_tower",
    "mortar": "mortar",
    "airdefense": "air_defense", "air_defense": "air_defense", "air_defence": "air_defense", "ad": "air_defense",
    "wizardtower": "wizard_tower", "wizard_tower": "wizard_tower", "wiz_tower": "wizard_tower",
    "airsweeper": "air_sweeper", "air_sweeper": "air_sweeper", "sweeper": "air_sweeper",
    "hiddentesla": "hidden_tesla", "hidden_tesla": "hidden_tesla", "tesla": "hidden_tesla",
    "bombtower": "bomb_tower", "bomb_tower": "bomb_tower",
    "xbow": "x_bow", "x_bow": "x_bow",
    "inferno": "inferno_tower", "infernotower": "inferno_tower", "inferno_tower": "inferno_tower",
    "eagle": "eagle_artillery", "eagleartillery": "eagle_artillery", "eagle_artillery": "eagle_artillery",
    "scattershot": "scattershot", "scatter_shot": "scattershot", "scatter": "scattershot",
    "goldstorage": "gold_storage", "gold_storage": "gold_storage",
    "elixirstorage": "elixir_storage", "elixir_storage": "elixir_storage",
    "darkstorage": "dark_storage", "dark_storage": "dark_storage", "dark_elixir_storage": "dark_storage",
    "de_storage": "dark_storage",
    "goldmine": "gold_mine", "gold_mine": "gold_mine", "gold_collector": "gold_mine",
    "elixircollector": "elixir_collector", "elixir_collector": "elixir_collector",
    "elixir_pump": "elixir_collector", "elixir_mine": "elixir_collector",
    "armycamp": "army_camp", "army_camp": "army_camp", "camp": "army_camp",
    "barracks": "barracks", "barrack": "barracks",
    "laboratory": "laboratory", "lab": "laboratory",
    "spellfactory": "spell_factory", "spell_factory": "spell_factory",
    "builderhut": "builder_hut", "builder_hut": "builder_hut", "builders_hut": "builder_hut",
    "wall": "wall", "walls": "wall",
}


def normalise(name: str) -> str:
    n = str(name).strip().lower()
    n = re.sub(r"[\s\-./]+", "_", n)
    n = re.sub(r"_?(lvl|level|lv)?_?\d+$", "", n)  # "cannon_lvl12", "Cannon-12", "inferno 3"
    n = re.sub(r"[^a-z0-9_]", "", n).strip("_")
    return n


def map_names(names: list[str], overrides: dict[str, str]) -> dict[int, int | None]:
    out = {}
    for i, raw in enumerate(names):
        ours = overrides.get(raw) or overrides.get(normalise(raw)) or ALIASES.get(normalise(raw))
        if ours is None and normalise(raw) in CLASS_ID:
            ours = normalise(raw)
        out[i] = CLASS_ID.get(ours) if ours else None
    return out


def read_names(data_yaml: Path) -> list[str]:
    """Reads `names:` from a YOLO data.yaml without a YAML library (list or `id: name` form)."""
    text = data_yaml.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^names:\s*\[(.*?)\]", text, re.M | re.S)
    if m:
        return [x.strip().strip("'\"") for x in m.group(1).split(",") if x.strip()]
    m = re.search(r"^names:\s*\n((?:[ \t]+.*\n?)+)", text, re.M)
    if not m:
        raise ValueError(f"no names: list in {data_yaml}")
    names = {}
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line:
            continue
        kv = re.match(r"^(\d+)\s*:\s*(.+)$", line)
        if kv:
            names[int(kv.group(1))] = kv.group(2).strip().strip("'\"")
        elif line.startswith("- "):
            names[len(names)] = line[2:].strip().strip("'\"")
    return [names[i] for i in sorted(names)]


def convert_label(text: str, mapping: dict[int, int | None]) -> tuple[list[str], Counter, int]:
    lines, kept, bad = [], Counter(), 0
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        try:
            cid = int(parts[0])
            coords = [float(v) for v in parts[1:]]
        except ValueError:
            bad += 1
            continue
        if len(coords) >= 6 and len(coords) % 2 == 0:  # polygon "cls x1 y1 x2 y2 ..." -> its bounding box
            xs, ys = coords[0::2], coords[1::2]
            coords = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)]
        nums = coords
        if len(nums) != 4 or cid not in mapping or not all(0.0 <= v <= 1.0 for v in nums) or 0 in nums[2:]:
            bad += 1  # out-of-range or empty boxes, unknown ids, junk
            continue
        ours = mapping[cid]
        if ours is None:
            continue
        lines.append(f"{ours} " + " ".join(f"{v:.6f}" for v in nums))
        kept[CLASSES[ours]] += 1
    return lines, kept, bad


def is_val(name: str, val_frac: float) -> bool:
    """Deterministic split: the same image always lands in the same split."""
    return int(hashlib.sha1(name.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < val_frac


def prepare(sources: list[Path], out: Path, overrides: dict[str, str], val_frac: float = 0.2) -> dict:
    for split in ("train", "val"):
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)
    report = {"sources": [], "boxes": Counter(), "images": Counter(), "bad_lines": 0}
    for si, src in enumerate(sources):
        names = read_names(src / "data.yaml")
        mapping = map_names(names, overrides)
        has_val = any((src / d / "images").is_dir() for d in ("valid", "val", "test"))
        dirs = [(d, SPLITS[d]) for d in SPLITS if (src / d / "images").is_dir()]
        if not dirs and (src / "images").is_dir():
            dirs = [(".", "train")]
        n_img = 0
        for d, split in dirs:
            for img in sorted((src / d / "images").iterdir()):
                if img.suffix.lower() not in IMAGE_EXT or img.is_symlink() or not img.is_file():
                    continue
                lab = src / d / "labels" / (img.stem + ".txt")
                text = lab.read_text(encoding="utf-8", errors="replace") if lab.is_file() else ""
                lines, kept, bad = convert_label(text, mapping)
                report["bad_lines"] += bad
                if not lines:
                    continue  # nothing of ours in this image
                s = split if has_val else ("val" if is_val(img.name, val_frac) else "train")
                stem = f"s{si}_{re.sub(r'[^A-Za-z0-9_.-]', '_', img.stem)[:120]}"
                shutil.copyfile(img, out / "images" / s / (stem + img.suffix.lower()))
                (out / "labels" / s / (stem + ".txt")).write_text("\n".join(lines) + "\n", encoding="utf-8")
                report["boxes"].update(kept)
                report["images"][s] += 1
                n_img += 1
        report["sources"].append({
            "path": str(src), "images_used": n_img,
            "mapped": {names[i]: CLASSES[c] for i, c in mapping.items() if c is not None},
            "dropped": [names[i] for i, c in mapping.items() if c is None]})
    yaml_names = "\n".join(f"  {i}: {n}" for i, n in enumerate(CLASSES))
    # no "path:" key: Ultralytics then resolves train/val relative to this yaml's folder
    (out / "data.yaml").write_text(f"train: images/train\nval: images/val\nnames:\n{yaml_names}\n",
                                   encoding="utf-8")
    report["boxes"], report["images"] = dict(report["boxes"]), dict(report["images"])
    report["classes_without_boxes"] = [c for c in CLASSES if c not in report["boxes"]]
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("sources", type=Path, nargs="+", help="folders that contain a data.yaml")
    ap.add_argument("--out", type=Path, default=Path("ml/datasets/warmind"))
    ap.add_argument("--map", action="append", default=[], help='"Their Name=our_name" (repeatable)')
    ap.add_argument("--val", type=float, default=0.2, help="val fraction when a source has no val split")
    args = ap.parse_args()
    overrides = {}
    for m in args.map:
        k, _, v = m.partition("=")
        if v.strip() not in CLASS_ID:
            print(f"--map {m!r}: {v.strip()!r} is not one of our classes: {', '.join(CLASSES)}")
            return 2
        overrides[k.strip()] = v.strip()
    if args.out.exists() and any(args.out.iterdir()):
        print(f"{args.out} is not empty; delete it or pick another --out")
        return 2
    r = prepare(args.sources, args.out, overrides, args.val)
    for s in r["sources"]:
        print(f"\n{s['path']}: {s['images_used']} images used")
        print("  mapped :", ", ".join(f"{k}->{v}" for k, v in s["mapped"].items()) or "-")
        print("  DROPPED:", ", ".join(s["dropped"]) or "-", " (add --map 'Name=our_class' if one is ours)")
    print(f"\nimages: {r['images']}   malformed label lines skipped: {r['bad_lines']}")
    print("boxes per class:", r["boxes"])
    print("classes with NO boxes (the model can't learn these):", ", ".join(r["classes_without_boxes"]) or "-")
    print(f"\nNext: zip {args.out} and upload it in ml/train_colab.ipynb")
    return 0


if __name__ == "__main__":
    sys.exit(main())
