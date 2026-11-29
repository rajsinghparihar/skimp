"""Model pricing registry and per-span/monthly cost estimator."""

from __future__ import annotations

from skimp.models import NormalizedTrace, SkimpConfig, SpanCost


def estimate_trace_cost(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> tuple[list[SpanCost], float]:
    """Compute per-span and total trace USD cost. Implemented in Bolt 03."""
    raise NotImplementedError("cost_estimator is scheduled for Bolt 03.")
