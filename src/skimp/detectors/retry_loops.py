"""Retry and tool-thrashing loop detector."""

from __future__ import annotations

from skimp.models import Finding, NormalizedTrace, SkimpConfig


def detect_retry_loops(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> list[Finding]:
    """Flag repeated execute_tool calls or failed span loops. Implemented in Bolt 04."""
    raise NotImplementedError("retry_loops detector is scheduled for Bolt 04.")
