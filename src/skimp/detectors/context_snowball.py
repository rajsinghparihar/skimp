"""Context snowballing detector for multi-turn chat input token growth."""

from __future__ import annotations

from skimp.models import Finding, NormalizedTrace, SkimpConfig


def detect_context_snowball(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> list[Finding]:
    """Flag multi-turn chat sequences with quadratic input growth. Implemented in Bolt 04."""
    raise NotImplementedError("context_snowball detector is scheduled for Bolt 04.")
