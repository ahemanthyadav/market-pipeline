"""Langfuse tracing helpers for market-data pipeline LLM calls.

Credentials (loaded lazily at first use, never committed):

    1. Per-project .env file (gitignored) — primary source
    2. ~/.secrets.ai — fallback source

    LANGFUSE_PUBLIC_KEY   pk-lf-...   from Langfuse project Settings > API Keys
    LANGFUSE_SECRET_KEY   sk-lf-...   from Langfuse project Settings > API Keys
    LANGFUSE_BASE_URL     https://us.cloud.langfuse.com

In Kubernetes cronjobs, credentials come from the `langfuse-keys` Secret
(manifests/llm/secret.yaml.example). For local testing, create a .env file.

Best practices (Langfuse instrumentation guide):
- Langfuse client initialized lazily after env vars are loaded.
- Every LLM call is a `generation` observation: model, input, output, tokens.
- `session_id` groups calls by job/kind for the Sessions view.
- Metadata carries feature/kind for dashboard filtering.
- No sensitive data (API keys, DB credentials) is traced.
- `flush()` is called at the end of each cronjob run so traces are sent
  before the short-lived container exits.

Langfuse is *optional*: when the `langfuse` package is not installed, every
helper degrades to a no-op so the LLM scripts still import and run locally
(and in-cluster, where langfuse is installed, tracing is fully active).
"""

from __future__ import annotations

import os
import pathlib
from contextlib import contextmanager
from functools import wraps
from typing import Callable, Optional

try:
    from langfuse import Langfuse, observe, propagate_attributes  # noqa: E402
    from langfuse.types import TraceContext
    _HAS_LANGFUSE = True
except Exception:  # langfuse not installed: tracing stays optional
    Langfuse = None  # type: ignore[assignment]
    observe = None  # type: ignore[assignment]
    propagate_attributes = None  # type: ignore[assignment]
    TraceContext = None  # type: ignore[assignment]
    _HAS_LANGFUSE = False

_langfuse: Optional["Langfuse"] = None  # type: ignore[name-defined]


def _load_env() -> None:
    """Load Langfuse credentials from per-project .env, falling back to ~/.secrets.ai.

    .env is the primary source (gitignored, never committed). ~/.secrets.ai is
    the workstation-wide fallback. Existing environment variables are never
    overwritten. In Kubernetes, the langfuse-keys Secret injects the vars
    directly, so this function is a no-op there (vars already set).
    """
    # Look for .env starting from this file's directory and walking up.
    here = pathlib.Path(__file__).resolve()
    for d in [here.parent] + list(here.parents):
        env_file = d / ".env"
        if env_file.is_file():
            _dotenv_load(env_file)
            return
    # Fallback: workstation-wide secrets file.
    secrets_ai = pathlib.Path.home() / ".secrets.ai"
    if secrets_ai.is_file():
        _dotenv_load(secrets_ai)


def _dotenv_load(path: pathlib.Path) -> None:
    """Parse a simple KEY=VALUE file (no shell expansion, no export prefix).

    Lines starting with # are comments. Blank lines are skipped. Values may be
    quoted with single or double quotes. Existing env vars are preserved.
    """
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _get_langfuse() -> Optional["Langfuse"]:  # type: ignore[name-defined]
    """Lazy singleton: load creds then create the Langfuse client.

    Returns None when langfuse is not installed or not configured.
    """
    global _langfuse
    if not _HAS_LANGFUSE:
        return None
    if _langfuse is None:
        _load_env()
        try:
            _langfuse = Langfuse()
        except Exception:
            _langfuse = None
    return _langfuse


def flush() -> None:
    """Flush pending traces to Langfuse. Call before process exit.

    No-op when langfuse is unavailable; never raises so observability cannot fail a job.
    """
    lf = _get_langfuse()
    if lf is not None:
        try:
            lf.flush()
        except Exception as exc:
            print(f"WARN langfuse flush failed: {exc}", flush=True)


def _maybe_observe(name: str, as_type: str) -> Callable[[Callable], Callable]:
    """Decorator factory: apply langfuse's @observe when available, otherwise pass-through."""
    def wrap(func: Callable) -> Callable:
        if observe is None:
            return func
        return observe(name=name, as_type=as_type, capture_input=True, capture_output=True)(func)
    return wrap


@_maybe_observe("llm.chat", "generation")
def traced_chat(
    messages: list[dict],
    model: str,
    max_tokens: int = 4096,
    temperature: float = 0.2,
    metadata: Optional[dict] = None,
) -> dict:
    """Record an LLM call as a Langfuse generation observation.

    When langfuse is unavailable this is a pass-through that returns the
    observation dict without sending anything.
    """
    return {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "_metadata": metadata or {},
    }


@contextmanager
def start_run_trace(job_name: str, kind: str, run_id: str):
    """Open the root span for a Langfuse trace.

    Use as:

        with start_run_trace("llm-narrative", "daily_market", "2026-12-21"):
            ... run the job ...

    All @observe observations inside this block nest under this trace.
    When langfuse is unavailable (or raises on setup), degrades to a no-op so
    observability never crashes a pipeline job.
    """
    if not _HAS_LANGFUSE:
        yield
        return
    lf = _get_langfuse()
    if lf is None:
        yield
        return
    tags = ["marketdata", "llm-pipeline", job_name, kind]
    try:
        trace_id = lf.create_trace_id(seed=run_id)
        trace_context = TraceContext(trace_id=trace_id)
        obs_cm = lf.start_as_current_observation(
            trace_context=trace_context,
            name=f"marketdata:{job_name}",
            as_type="span",
            metadata={
                "feature": "llm-pipeline",
                "job": job_name,
                "kind": kind,
                "run_id": run_id,
            },
        )
        attr_cm = (
            propagate_attributes(session_id=f"{job_name}:{run_id}", tags=tags)
            if propagate_attributes is not None
            else None
        )
    except Exception as exc:
        print(f"WARN langfuse start_run_trace disabled: {exc}", flush=True)
        yield
        return

    with obs_cm:
        if attr_cm is not None:
            with attr_cm:
                yield
        else:
            yield


def observe_llm_call(func: Callable) -> Callable:
    """Decorate an LLM-calling function (returns (text, model)) so its
    generation is traced. No-op when langfuse is unavailable."""
    return _maybe_observe(f"llm.{func.__name__}", "generation")(func)
