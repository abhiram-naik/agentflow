"""Runtime settings, read once from environment variables.

Nothing secret is ever logged or returned by the API. ``ANTHROPIC_API_KEY`` is read by the
Anthropic SDK itself; we only check whether it is present to decide if live mode is available.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # LLM (live mode)
    model: str = field(default_factory=lambda: os.environ.get("AGENTFLOW_MODEL", "claude-opus-5-5"))
    effort: str = field(default_factory=lambda: os.environ.get("AGENTFLOW_EFFORT", "medium"))
    max_output_tokens: int = field(default_factory=lambda: _int("AGENTFLOW_MAX_OUTPUT_TOKENS", 4000))
    live_enabled: bool = field(default_factory=lambda: bool(os.environ.get("ANTHROPIC_API_KEY")))
    # Optional shared secret so a public deployment does not spend your API credits for strangers.
    live_access_code: str = field(default_factory=lambda: os.environ.get("LIVE_ACCESS_CODE", ""))

    # Execution limits
    max_concurrent_runs: int = field(default_factory=lambda: _int("AGENTFLOW_MAX_CONCURRENT_RUNS", 4))
    max_parallel_nodes: int = field(default_factory=lambda: _int("AGENTFLOW_MAX_PARALLEL_NODES", 4))
    max_run_seconds: float = field(default_factory=lambda: _float("AGENTFLOW_MAX_RUN_SECONDS", 600))
    max_nodes: int = 30
    max_input_chars: int = 6000
    # Backoff before retry n is retry_base_delay * 2**(n-1) seconds.
    retry_base_delay: float = field(default_factory=lambda: _float("AGENTFLOW_RETRY_BASE_DELAY", 0.8))

    # Demo mode: seconds between streamed words (0 = instant, used by tests).
    demo_delay: float = field(default_factory=lambda: _float("AGENTFLOW_DEMO_DELAY", 0.018))

    # Storage
    db_path: Path = field(
        default_factory=lambda: Path(os.environ.get("AGENTFLOW_DB", str(ROOT / "data" / "agentflow.db")))
    )
    max_saved_runs: int = 200

    # Where the built React app lives (served at "/")
    static_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("STATIC_DIR", str(ROOT / "frontend" / "dist")))
    )


def get_settings() -> Settings:
    return Settings()
