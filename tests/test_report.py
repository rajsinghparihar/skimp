"""Unit tests for TraceAnalysis orchestration, Rich terminal output, and HTML reports."""

from __future__ import annotations

from pathlib import Path

from rich.console import Console

from skimp.cli import build_sample_otlp_trace
from skimp.models import NormalizedSpan, NormalizedTrace, WasteCategory
from skimp.parsers.otel import parse_trace_payload
from skimp.report import PRO_WAITLIST_URL, analyze_trace, render_html_report, render_terminal_report


def test_analyze_trace_ranks_all_four_waste_categories_on_sample_trace() -> None:
    trace = parse_trace_payload(build_sample_otlp_trace())[0]
    analysis = analyze_trace(trace, daily_runs=1000)

    categories = {f.category for f in analysis.findings}
    assert categories == {
        WasteCategory.CONTEXT_SNOWBALL,
        WasteCategory.RETRY_LOOP,
        WasteCategory.MODEL_OVERKILL,
        WasteCategory.PROMPT_CACHE_MISS,
    }
    savings = [f.monthly_savings_usd for f in analysis.findings]
    assert savings == sorted(savings, reverse=True)
    assert analysis.projected_monthly_cost_usd > 0
    assert 0 < analysis.projected_monthly_savings_usd <= analysis.projected_monthly_cost_usd


def test_terminal_and_html_reports_escape_untrusted_text_and_include_cta(tmp_path: Path) -> None:
    xss_trace = NormalizedTrace(
        trace_id='trace-<script>alert("xss")</script>',
        spans=[
            NormalizedSpan(
                trace_id='trace-<script>alert("xss")</script>',
                span_id="s1",
                name="<img src=x onerror=alert(1)>",
                operation="chat",
                model="claude-opus-4-6",
                input_tokens=300,
                output_tokens=15,
            )
        ],
    )
    analysis = analyze_trace(xss_trace, daily_runs=250)

    rec_console = Console(record=True, width=120)
    render_terminal_report([analysis], console=rec_console)
    terminal_text = rec_console.export_text()
    assert "Ranked Waste Findings" in terminal_text
    assert "Cost & Savings Summary" in terminal_text

    html_path = tmp_path / "nested" / "report.html"
    render_html_report([analysis], html_path)
    content = html_path.read_text(encoding="utf-8")

    assert "<!doctype html>" in content.lower()
    assert "<script>alert(" not in content
    assert "<img src=x onerror=alert(1)>" not in content
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in content
    assert PRO_WAITLIST_URL in content
    assert "Join Pro Waitlist" in content


def test_clean_trace_renders_clean_terminal_and_html_panels(tmp_path: Path) -> None:
    clean = NormalizedTrace(
        trace_id="t-clean",
        spans=[
            NormalizedSpan(
                trace_id="t-clean",
                span_id="s1",
                name="healthy_chat",
                operation="chat",
                model="gpt-4o-mini",
                input_tokens=500,
                output_tokens=200,
            )
        ],
    )
    analysis = analyze_trace(clean)
    assert analysis.findings == []

    rec_console = Console(record=True, width=100)
    render_terminal_report([analysis], console=rec_console)
    assert "Clean Trace" in rec_console.export_text()

    html_path = tmp_path / "clean.html"
    render_html_report([analysis], html_path)
    assert "No structural token waste patterns detected" in html_path.read_text(encoding="utf-8")
