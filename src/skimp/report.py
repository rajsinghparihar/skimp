"""Rich terminal summary and self-contained HTML report generator."""

from __future__ import annotations

from pathlib import Path

from skimp.models import TraceAnalysis


def render_terminal_report(analyses: list[TraceAnalysis]) -> None:
    """Render a Rich terminal summary of trace cost and waste findings. Implemented in Bolt 06."""
    raise NotImplementedError("Terminal report rendering is scheduled for Bolt 06.")


def render_html_report(analyses: list[TraceAnalysis], out_path: Path) -> None:
    """Write a self-contained HTML report with a Pro waitlist footer CTA. Implemented in Bolt 06."""
    raise NotImplementedError("HTML report rendering is scheduled for Bolt 06.")
