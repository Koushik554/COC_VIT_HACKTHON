# M1: Building detector (YOLO nano), P2's guide

Goal: `ml/weights/best.pt` + `ml/metrics.json`. Once both are in the repo, the scan endpoint
(`POST /api/upload/base`) switches from Gemini to our model automatically. Nothing else changes.

## 0. Class names (do this first)
Our class list is fixed in [perception/classes.py](../perception/classes.py). **The index = the YOLO class id.**
Every dataset must use exactly these names, e.g. a Roboflow class `Inferno` → rename to `inferno_tower`.
Drop classes we don't have (decorations, obstacles, traps). Never reorder the list; only append.

## 1. Data: a public Roboflow dataset (fastest)
1. Sign in at https://universe.roboflow.com and search **"clash of clans"**. Pick a dataset that has
   - **whole, zoomed-out Home Villages** (not single buildings, not Builder Base)
   - our buildings as classes (cannon, archer tower, air defense, inferno, x-bow, town hall, ...)
   - a few hundred images or more, and a license that allows use (CC BY 4.0 is fine; credit it in the pitch)
2. **Download Dataset → format "YOLOv8" → "Download zip to computer"**. Unzip it to
   `ml/datasets/raw/<name>/` (the folder with `data.yaml` in it). `ml/datasets/` is git-ignored.
3. Convert it to our class list:
   ```bash
   python -m ml.prepare_dataset ml/datasets/raw/<name> --out ml/datasets/warmind
   ```
   It prints what was **mapped** and what was **DROPPED**. If a dropped class is really one of ours
   (e.g. `Inferno T`), add `--map "Inferno T=inferno_tower"` and run again (delete the out folder first).
   Several datasets? List them all: `python -m ml.prepare_dataset raw/a raw/b --out ...`
4. Zip the **contents** of `ml/datasets/warmind` as `warmind.zip`
   (PowerShell: `Compress-Archive ml/datasets/warmind/* warmind.zip`).

Optional, later: our own screenshots, pre-labelled by Gemini, fixed by hand in Roboflow:
`python -m ml.gemini_prelabel path/to/screenshots ml/datasets/prelabeled` (~30 s per image), upload
`images` + `labels` to Roboflow, fix every box, export YOLOv8, and pass that folder to `prepare_dataset` too.

## 2. Train on Colab (free T4 GPU)
1. Open https://colab.research.google.com → **Upload** → [`ml/train_colab.ipynb`](train_colab.ipynb).
2. **Runtime → Change runtime type → T4 GPU**. Run all cells. Cell 3 asks for `warmind.zip`.
3. ~30–40 min. The last cell downloads **`best.pt`** and **`metrics.json`** (real measured numbers,
   including AP per class).

## 3. Hand over
1. Copy `runs/detect/train/weights/best.pt` → `ml/weights/best.pt` (commit it; `.gitignore` allows this one file).
2. Copy the downloaded `metrics.json` → `ml/metrics.json` (the evaluation page shows it as is).
   It is written by the notebook from `model.val()`: never edit or type in numbers.
3. On the backend machine: `pip install ultralytics`, restart the server, upload a screenshot:
   the response now says `"detector": "yolo"`.

**Security:** a `.pt` file is a Python pickle, and loading one can run code. Only use weights you trained
yourself. Never download a "pretrained CoC model" from a random link and drop it in `ml/weights/`.

**Checkpoints:** first model by **hour 5**; retrain with more labels in hours 17–20.

# M2: Grid mapping (already built, P2 owns it)
[perception/grid_mapper.py](../perception/grid_mapper.py): boxes → 44×44 grid (scale estimated from the
buildings themselves, no corner clicking) + walls read from pixel colours.
- `placement_accuracy()` measures the mapping math on demo bases (100% exact on perfect boxes).
- Known gap: walls come out as lines with gaps, so compartments rarely close. Options: a `wall` class
  in YOLO, or better wall-line fitting. The base editor is the fallback.
- Tune `ISO_RATIO` (0.75) by measuring real screenshots if placements drift.
