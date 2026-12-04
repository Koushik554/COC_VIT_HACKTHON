# M1: Building detector (YOLO nano), P2's guide

Goal: `ml/weights/best.pt` + `ml/metrics.json`. Once both are in the repo, the scan endpoint
(`POST /api/upload/base`) switches from Gemini to our model automatically. Nothing else changes.

## 0. Class names (do this first)
Our class list is fixed in [perception/classes.py](../perception/classes.py). **The index = the YOLO class id.**
Every dataset must use exactly these names, e.g. a Roboflow class `Inferno` → rename to `inferno_tower`.
Drop classes we don't have (decorations, obstacles, traps). Never reorder the list; only append.

## 1. Data (start now: training is the slowest step)
1. **Public data:** search Roboflow Universe for "clash of clans" building datasets, pick 1–2 with
   **fully zoomed-out** village views, rename classes as above, export **YOLOv8**.
2. **Our own screenshots:** 30–50 zoomed-out villages, mixed Town Halls (TH5 + TH12–14 at least),
   plus `data/samples/th5_video_frame.png`. Put them in one folder.
3. **Pre-label them with Gemini** (saves hours of box drawing):
   ```bash
   python -m ml.gemini_prelabel path/to/screenshots ml/datasets/prelabeled
   ```
   ~30 s per image. Re-running continues where it stopped.
4. Upload `ml/datasets/prelabeled/images` + `labels` to Roboflow (format YOLOv8) and **fix every box**.
   Gemini mislabels some buildings (we saw it call a cannon "mortar" and miss an air defense).
5. Merge with the public dataset in Roboflow. Split train/val 80/20. Export YOLOv8.

## 2. Train (Colab or Kaggle, free GPU)
```python
!pip install ultralytics
from ultralytics import YOLO
model = YOLO("yolo11n.pt")                      # nano: fast enough for CPU inference
model.train(data="data.yaml", epochs=60, imgsz=1024, batch=16, patience=15)
m = model.val()
print(m.box.map50, m.box.map, m.box.mp, m.box.mr)  # mAP50, mAP50-95, precision, recall
```
`imgsz=1024` matters: buildings are small in a zoomed-out screenshot. ~30–40 min on a T4.

## 3. Hand over
1. Copy `runs/detect/train/weights/best.pt` → `ml/weights/best.pt` (commit it; `.gitignore` allows this one file).
2. Write `ml/metrics.json` (the evaluation page reads it):
   ```json
   {"model": "yolo11n", "map50": 0.81, "map50_95": 0.55, "precision": 0.84, "recall": 0.78,
    "images_val": 40, "trained_at": "2026-12-05"}
   ```
   Use the real numbers from `model.val()`. Never type in numbers you didn't measure.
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
