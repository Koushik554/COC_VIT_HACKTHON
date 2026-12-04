# M1: Building detector (YOLO nano)

Train on a Colab or Kaggle GPU, not on a laptop.

## Steps
1. Find Clash of Clans base datasets on Roboflow Universe (search "clash of clans buildings").
   Pick 1–2 that use a **fully zoomed-out** view. Export in **YOLOv8** format.
2. Map their class names to our type names (the keys in `data/game_stats.json`), e.g. `Inferno` → `inferno_tower`.
   Drop classes we don't use. Add `wall` (plan loophole #4).
3. Label 20–50 of our own screenshots in Roboflow (same classes) and merge them in.
4. Train:
   ```python
   !pip install ultralytics
   from ultralytics import YOLO
   model = YOLO("yolov8n.pt")            # or yolo11n.pt
   model.train(data="data.yaml", epochs=60, imgsz=1024, batch=16)
   metrics = model.val()                 # record metrics.box.map50 and map -> evaluation page
   ```
5. Hand over: `ml/weights/best.pt` and the mAP50 / mAP50-95 numbers (screenshot of the val results).

**Checkpoint:** first trained model by **hour 5**. Retrain with more labels in hours 17–20.

# M2: Grid mapping (same person)
Input: screenshot + detections. Output: a `BaseLayout` (see `shared/schemas.py`).
1. The user (or you) clicks 3 corners of the base's diamond outline → `cv2.getAffineTransform` maps pixels to the 44×44 grid.
2. For each box: bottom-center pixel → grid tile → snap to the building's top-left tile using its `size`.
3. Wall boxes → wall tiles; then call `engine.walls.compute_compartments(layout)`.
4. Measure the **grid-placement error** on the 3 demo screenshots (mean tile distance vs. hand-placed). It goes on the evaluation page.
