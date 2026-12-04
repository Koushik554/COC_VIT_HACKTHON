"""GET /api/eval: the numbers for the evaluation page (demo step 5, "Proof").

Every value is measured, never typed in. Anything we can't measure yet says so ("status").
- evidence: share of agent claims (saved runs) that cite a tool result
- gemini: calls, success rate and latency per purpose (since server start)
- latency: server-side timings per endpoint and for agent runs (since server start)
- detector: read from ml/metrics.json, written by P2 after training (mAP etc.)
- grid_mapper: placement accuracy of the mapping math on the demo bases (synthetic boxes)
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from functools import lru_cache

from fastapi import APIRouter

from backend import db, metrics
from backend.config import ROOT
from backend.llm import stats as llm_stats
from perception.grid_mapper import placement_accuracy
from shared.schemas import BaseLayout

router = APIRouter(prefix="/api", tags=["evaluation"])
ML_METRICS = ROOT / "ml" / "metrics.json"
DETECTOR_KEYS = ("map50", "map50_95", "precision", "recall", "grid_error_tiles", "images_val", "trained_at", "model")


def _evidence() -> dict:
    runs = db.recent_runs(200)
    claims = [e for run in runs for e in run if e.get("agent") != "system"]
    backed = [e for e in claims if e.get("evidence")]
    sources = Counter(ev["source"] for e in backed for ev in e["evidence"])
    return {"runs": len(runs), "claims": len(claims), "with_evidence": len(backed),
            "percent": round(100 * len(backed) / len(claims), 1) if claims else None,
            "by_source": dict(sources)}


def _gemini() -> dict:
    by_purpose = defaultdict(list)
    for c in list(llm_stats.calls):
        by_purpose[c["purpose"]].append(c)
    out = {}
    for purpose, calls in by_purpose.items():
        ok = [c["seconds"] for c in calls if c["ok"]]
        out[purpose] = {"calls": len(calls), "success_percent": round(100 * len(ok) / len(calls), 1),
                        "models": dict(Counter(c["model"] for c in calls)), **metrics.summary(ok)}
    return out


def _detector() -> dict:
    if not ML_METRICS.is_file():
        return {"status": "not trained yet (P2 writes ml/metrics.json after training)"}
    try:
        raw = json.loads(ML_METRICS.read_text(encoding="utf-8")[:10_000])
        return {k: raw[k] for k in DETECTOR_KEYS if k in raw and isinstance(raw[k], (int, float, str))}
    except (ValueError, AttributeError):
        return {"status": "ml/metrics.json is not valid JSON"}


@lru_cache(maxsize=1)
def _grid_mapper() -> dict:
    scores = {}
    for f in sorted((ROOT / "data" / "demo_bases").glob("demo_*.json")):
        layout = BaseLayout.model_validate_json(f.read_text(encoding="utf-8"))
        scores[f.stem] = round(100 * placement_accuracy(layout), 1)
    return {"exact_tile_percent": scores,
            "note": "mapping math only, fed perfect synthetic boxes; detector errors come on top"}


@router.get("/eval")
def evaluation() -> dict:
    return {"evidence": _evidence(), "gemini": _gemini(), "latency": metrics.latency_summary(),
            "detector": _detector(), "grid_mapper": _grid_mapper()}
