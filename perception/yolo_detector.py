"""Our trained YOLO model (M1) -> Detections for grid_mapper.to_layout().  Owner: P2.

Turned on automatically when ml/weights/best.pt exists AND the `ultralytics` package is installed;
otherwise the scan endpoint falls back to Gemini vision.

SECURITY: a .pt file is a Python pickle, and loading one can run arbitrary code. Only ever load
weights the team trained itself, from this fixed path in the repo. Never load a model file that
came from an upload, a link in chat, or an unknown dataset page.
"""
from __future__ import annotations

import importlib.util
import threading

from backend.config import ROOT
from perception.classes import CLASS_ID
from perception.grid_mapper import Detection

WEIGHTS = ROOT / "ml" / "weights" / "best.pt"
CONF_THRESHOLD = 0.35
IMGSZ = 1024
_model = None
_lock = threading.Lock()  # one predict at a time: the model object isn't guaranteed thread-safe


def available() -> bool:
    return WEIGHTS.is_file() and importlib.util.find_spec("ultralytics") is not None


def detect(image_bgr) -> list[Detection]:
    global _model
    with _lock:
        if _model is None:
            from ultralytics import YOLO
            _model = YOLO(str(WEIGHTS))
        result = _model.predict(image_bgr, conf=CONF_THRESHOLD, imgsz=IMGSZ, verbose=False)[0]
    names = result.names
    dets = []
    for box, cls, conf in zip(result.boxes.xyxy.tolist(), result.boxes.cls.tolist(), result.boxes.conf.tolist()):
        name = names[int(cls)]
        if name in CLASS_ID and name != "wall":  # walls are read from pixels by grid_mapper for now
            dets.append(Detection(type=name, box=tuple(box), conf=float(conf)))
    return dets
