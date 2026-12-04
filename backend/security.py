"""Security helpers: input validators, rate limiting, WebSocket origin check, API key.

Threat model (hackathon, single server, no user accounts):
- Anyone who can reach the server can call it -> validate every input, limit expensive calls.
- Any website the user visits can open our WebSocket (CORS does NOT protect WebSockets)
  -> check the Origin header ourselves.
- Data from the CoC API, screenshots and LLMs is untrusted text -> validate shapes, cap lengths,
  and the UI must never render it as HTML.
"""
from __future__ import annotations

import hmac
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from backend.config import settings

# Clash of Clans tags only use these characters
TAG_RE = re.compile(r"^#[0289PYLQGRJCUV]{3,12}$")
# base ids become SQLite keys and (for demo bases) file names: keep them boring
BASE_ID_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
BUILDING_ID_RE = re.compile(r"^[a-z0-9_]{1,40}$")


def normalize_tag(raw: str) -> str:
    """'#2pp', '2PP', ' #2Pp ' -> '#2PP'. Letter O is a common typo for zero."""
    t = raw.strip().upper().replace("O", "0")
    if not t.startswith("#"):
        t = "#" + t
    if not TAG_RE.fullmatch(t):
        raise HTTPException(422, "invalid player tag")
    return t


def check_base_id(base_id: str) -> str:
    if not BASE_ID_RE.fullmatch(base_id):
        raise HTTPException(422, "invalid base id (use a-z, 0-9, _ or -, max 40)")
    return base_id


# ---------- rate limiting (in memory, per client IP) ----------
LIMITS = {"simulate": 30, "battle": 10, "coc": 10, "write": 30, "vision": 10}  # requests per minute
MAX_SOCKETS_PER_IP = 2


class RateLimiter:
    def __init__(self) -> None:
        self.hits: dict[str, deque] = defaultdict(deque)
        self.sockets: dict[str, int] = defaultdict(int)
        self.lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def open_socket(self, ip: str) -> bool:
        with self.lock:
            if self.sockets[ip] >= MAX_SOCKETS_PER_IP:
                return False
            self.sockets[ip] += 1
            return True

    def close_socket(self, ip: str) -> None:
        with self.lock:
            self.sockets[ip] = max(0, self.sockets[ip] - 1)

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()
            self.sockets.clear()


limiter = RateLimiter()


def client_ip(conn) -> str:
    # We never read X-Forwarded-For here: anyone can forge it to dodge the limit. In deployment
    # (Dockerfile) uvicorn --proxy-headers sets conn.client from the platform proxy, which is the
    # only thing that can reach the container.
    return conn.client.host if conn.client else "unknown"


def rate_limit(bucket: str):
    def dependency(request: Request) -> None:
        if not limiter.allow(f"{bucket}:{client_ip(request)}", LIMITS[bucket]):
            raise HTTPException(429, "too many requests, slow down")
    return dependency


def require_write_key(request: Request) -> None:
    """If WARMIND_API_KEY is set, writes need header X-API-Key. Constant-time compare."""
    if settings.api_key and not hmac.compare_digest(
            request.headers.get("x-api-key", "").encode(), settings.api_key.encode()):
        raise HTTPException(401, "missing or wrong API key")


def origin_allowed(origin: str | None, host: str) -> bool:
    """Blocks cross-site WebSocket hijacking. Browsers always send Origin; CLI tools may not."""
    if origin is None:
        return True
    return origin in set(settings.cors_origins) | {f"http://{host}", f"https://{host}"}


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
        "connect-src 'self' ws: wss:; frame-ancestors 'none'"
    ),
}
