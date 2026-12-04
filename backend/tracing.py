"""Langfuse tracing (optional). On only when LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set.

Rules: tracing must never break the app (every Langfuse error is swallowed and logged), and we
never send screenshots or keys to Langfuse, only task text, model names, timings and agent events.
"""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager

import backend.config  # noqa: F401  (loads .env)

log = logging.getLogger("warmind.tracing")
_client = None
_failed = False


def enabled() -> bool:
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")) and not _failed


def _get():
    global _client, _failed
    if _client is None:
        try:
            from langfuse import Langfuse
            _client = Langfuse(public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
                               secret_key=os.environ["LANGFUSE_SECRET_KEY"],
                               host=os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com"))
        except Exception as e:
            _failed = True
            log.warning("Langfuse disabled: %s", type(e).__name__)
    return _client


@contextmanager
def observe(name: str, **kwargs):
    """with observe("battle_run", as_type="agent", input=...) as obs: ...  (obs is None when off)
    Exceptions from the body always propagate; only Langfuse's own errors are swallowed."""
    cm = obs = None
    if enabled() and _get() is not None:
        try:
            cm = _client.start_as_current_observation(name=name, **kwargs)
            obs = cm.__enter__()
        except Exception as e:
            log.warning("Langfuse observe failed: %s", type(e).__name__)
            cm = obs = None
    try:
        yield obs
    except BaseException as e:
        if cm is not None:
            try:
                cm.__exit__(type(e), e, e.__traceback__)
            except Exception:
                pass
        raise
    else:
        if cm is not None:
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass


def update(obs, **kwargs) -> None:
    if obs is not None:
        try:
            obs.update(**kwargs)
        except Exception:
            pass


def flush() -> None:
    if _client is not None:
        try:
            _client.flush()
        except Exception:
            pass
