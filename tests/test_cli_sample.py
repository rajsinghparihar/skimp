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


def test_analyze_placeholder_exits_cleanly(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.json"
    trace_file.write_text("{}", encoding="utf-8")
    result = runner.invoke(
        app,
        ["analyze", str(trace_file), "--daily-runs", "500", "--html", str(tmp_path / "out.html")],
    )
    assert result.exit_code == 0, result.output
    assert "Bolts 03" in result.output
