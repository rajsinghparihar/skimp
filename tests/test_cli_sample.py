"""CLI tests for `skimp generate-sample` and round-trip OTel parsing."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from skimp import __version__
from skimp.cli import app
from skimp.models import SpanStatus
from skimp.parsers.otel import parse_trace_file

runner = CliRunner()


def test_cli_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_generate_sample_creates_valid_otlp_trace_with_expected_patterns(tmp_path: Path) -> None:
    out_file = tmp_path / "nested" / "sample_trace.json"
    result = runner.invoke(app, ["generate-sample", "--out", str(out_file)])

    assert result.exit_code == 0, result.output
    assert out_file.exists()

    traces = parse_trace_file(out_file)
    assert len(traces) == 1
    trace = traces[0]
    assert trace.source_format == "otlp"
    assert len(trace.spans) >= 10

    # Verify root invoke_agent span exists
    roots = trace.root_spans()
    assert len(roots) == 1
    assert roots[0].operation == "invoke_agent"

    # Verify 3x repeated execute_tool retry loop
    sql_retries = [
        s
        for s in trace.spans
        if s.operation == "execute_tool" and s.tool_name == "sql_query_runner"
    ]
    assert len(sql_retries) == 3
    assert sum(1 for s in sql_retries if s.status == SpanStatus.ERROR) >= 2

    # Verify multi-turn chat sequence with accelerating (snowballing) input tokens
    snowball_turns = [
        s for s in trace.spans if s.operation == "chat" and s.name.startswith("agent.turn_")
    ]
    assert len(snowball_turns) == 5
    input_counts = [s.input_tokens for s in snowball_turns]
    assert input_counts == sorted(input_counts)
    deltas = [input_counts[i + 1] - input_counts[i] for i in range(len(input_counts) - 1)]
    assert deltas == sorted(deltas)
    assert deltas[-1] > deltas[0] * 2

    # Verify short routing span using an expensive frontier model
    router_spans = [s for s in trace.spans if s.name == "route_support_intent"]
    assert len(router_spans) == 1
    router = router_spans[0]
    assert router.operation == "chat"
    assert router.model == "claude-opus-4-6"
    assert router.output_tokens < 50


def test_analyze_computes_cost_findings_and_writes_html_report(tmp_path: Path) -> None:
    sample_file = tmp_path / "sample.json"
    html_file = tmp_path / "report.html"
    gen_result = runner.invoke(app, ["generate-sample", "--out", str(sample_file)])
    assert gen_result.exit_code == 0

    result = runner.invoke(
        app,
        ["analyze", str(sample_file), "--daily-runs", "2000", "--html", str(html_file)],
    )
    assert result.exit_code == 0, result.output
    assert "Cost & Savings Summary" in result.output
    assert "Ranked Waste Findings" in result.output
    assert "2,000/day" in result.output
    assert "claude-opus-4-6" in result.output
    assert "gpt-4o" in result.output
    assert html_file.exists()
    html_text = html_file.read_text(encoding="utf-8")
    assert "Join Pro Waitlist" in html_text
    assert "context_snowball" in html_text


def test_analyze_uses_custom_config_for_future_model(tmp_path: Path) -> None:
    trace_file = tmp_path / "future.json"
    trace_file.write_text(
        '{"spans": [{"traceId": "t1", "spanId": "s1", "name": "future", '
        '"attributes": {"gen_ai.request.model": "future-x1", '
        '"gen_ai.usage.input_tokens": 1000000, "gen_ai.usage.output_tokens": 1000000}}]}',
        encoding="utf-8",
    )
    cfg_file = tmp_path / "skimp.toml"
    cfg_file.write_text(
        '[models."future-x1"]\ninput_per_1m = 2.0\noutput_per_1m = 8.0\n',
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["analyze", str(trace_file), "--config", str(cfg_file), "--daily-runs", "10"],
    )
    assert result.exit_code == 0, result.output
    assert "$10.00" in result.output
    assert "$3,000.00" in result.output


def test_analyze_invalid_trace_exits_nonzero(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    result = runner.invoke(app, ["analyze", str(missing)])
    assert result.exit_code == 1
    assert "Error:" in result.output
