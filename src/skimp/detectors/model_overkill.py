"""Model overkill and prompt-cache miss detector."""

from __future__ import annotations

from skimp.models import Finding, NormalizedTrace, SkimpConfig


def detect_model_overkill(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> list[Finding]:
    """Flag short frontier spans and missed prompt-cache hits. Implemented in Bolt 05."""
    raise NotImplementedError("model_overkill detector is scheduled for Bolt 05.")
