"""In-memory performance numbers for the evaluation page (reset on restart; that's fine for a demo)."""
from __future__ import annotations

import statistics
import threading
from collections import defaultdict, deque

_lock = threading.Lock()
_latency: dict[str, deque] = defaultdict(lambda: deque(maxlen=500))  # route -> seconds


def record(key: str, seconds: float) -> None:
    with _lock:
        _latency[key].append(seconds)


def summary(values) -> dict:
    v = sorted(values)
    if not v:
        return {"count": 0}
    p95 = v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]
    return {"count": len(v), "p50_s": round(statistics.median(v), 3), "p95_s": round(p95, 3),
            "max_s": round(v[-1], 3)}


def latency_summary() -> dict:
    with _lock:
        snapshot = {k: list(q) for k, q in _latency.items()}
    return {k: summary(v) for k, v in sorted(snapshot.items())}


def reset() -> None:
    with _lock:
        _latency.clear()
