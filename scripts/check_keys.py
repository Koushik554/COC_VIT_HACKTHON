"""Phase 0 check: are the Gemini and Clash of Clans keys in .env working?

Run from the repo root:  python scripts/check_keys.py "#YOURTAG"
"""
from __future__ import annotations

import os
import sys
import urllib.parse
from pathlib import Path

import httpx

env_file = Path(__file__).resolve().parents[1] / ".env"
if env_file.is_file():
    for line in env_file.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

ok = True

# --- Gemini ---
key = os.environ.get("GEMINI_API_KEY", "")
if not key:
    print("GEMINI   MISSING  - put GEMINI_API_KEY in .env (aistudio.google.com -> Get API key)")
    ok = False
else:
    # key goes in a header, not the URL: URLs end up in proxy and server logs
    r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models",
                  headers={"x-goog-api-key": key}, timeout=15)
    print(f"GEMINI   {'OK' if r.status_code == 200 else 'FAILED'}  (HTTP {r.status_code})")
    ok &= r.status_code == 200

# --- Clash of Clans ---
token = os.environ.get("COC_API_TOKEN", "")
base = os.environ.get("COC_API_BASE", "https://cocproxy.royaleapi.dev/v1")
tag = sys.argv[1] if len(sys.argv) > 1 else ""
if not token:
    print("COC API  MISSING  - put COC_API_TOKEN in .env (developer.clashofclans.com)")
    ok = False
elif not tag:
    print('COC API  SKIPPED  - pass your player tag:  python scripts/check_keys.py "#ABC123"')
    ok = False
else:
    r = httpx.get(f"{base}/players/{urllib.parse.quote(tag)}",
                  headers={"Authorization": f"Bearer {token}"}, timeout=15)
    if r.status_code == 200:
        p = r.json()
        print(f"COC API  OK  - {p['name']}, Town Hall {p['townHallLevel']}, {len(p.get('troops', []))} troops")
    else:
        hint = " (403 = key's allowed IP doesn't match; check the proxy IP)" if r.status_code == 403 else ""
        print(f"COC API  FAILED  (HTTP {r.status_code}){hint}")
        ok = False

# --- Langfuse (optional: tracing) ---
pk, sk = os.environ.get("LANGFUSE_PUBLIC_KEY", ""), os.environ.get("LANGFUSE_SECRET_KEY", "")
if not (pk and sk):
    print("LANGFUSE OFF      - optional; add LANGFUSE_PUBLIC_KEY/SECRET_KEY to .env (cloud.langfuse.com)")
else:
    try:
        from langfuse import Langfuse
        good = Langfuse(public_key=pk, secret_key=sk,
                        host=os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com")).auth_check()
    except Exception as e:  # never print the keys, only the error type
        good = False
        print(f"LANGFUSE error: {type(e).__name__}")
    print("LANGFUSE OK" if good else "LANGFUSE FAILED  (check the keys and LANGFUSE_HOST region: EU cloud. / US us.cloud.)")
    ok &= good

sys.exit(0 if ok else 1)
