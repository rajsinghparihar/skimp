"""Typer CLI entry point for skimp."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from skimp import __version__
from skimp.detectors.cost_estimator import estimate_trace_cost, project_monthly_cost
from skimp.models import SkimpConfig, TraceParseError
from skimp.parsers.otel import parse_trace_file

app = typer.Typer(
    name="skimp",
    help="Local, privacy-first CLI profiler for OpenTelemetry and MLflow AI agent traces.",
    no_args_is_help=True,
)
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"skimp {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show the skimp version and exit.",
        ),
    ] = False,
) -> None:
    """Profile OpenTelemetry and MLflow AI agent traces for structural token waste."""


def _otlp_attr(key: str, value: str | float | bool) -> dict[str, Any]:
    """Encode a key-value attribute into OTLP protobuf-JSON format."""
    if isinstance(value, bool):
        any_val: dict[str, Any] = {"boolValue": value}
    elif isinstance(value, int):
        any_val = {"intValue": str(value)}
    elif isinstance(value, float):
        any_val = {"doubleValue": value}
    else:
        any_val = {"stringValue": value}
    return {"key": key, "value": any_val}


def _make_otlp_span(
    *,
    trace_id: str,
    span_id: str,
    parent_span_id: str | None,
    name: str,
    start_ns: int,
    duration_ms: int,
    attributes: dict[str, str | int | float | bool],
    status_code: int = 1,
    status_message: str | None = None,
) -> dict[str, Any]:
    end_ns = start_ns + duration_ms * 1_000_000
    status: dict[str, Any] = {"code": status_code}
    if status_message:
        status["message"] = status_message

    span: dict[str, Any] = {
        "traceId": trace_id,
        "spanId": span_id,
        "name": name,
        "kind": 1,
        "startTimeUnixNano": str(start_ns),
        "endTimeUnixNano": str(end_ns),
        "attributes": [_otlp_attr(k, v) for k, v in attributes.items()],
        "status": status,
    }
    if parent_span_id is not None:
        span["parentSpanId"] = parent_span_id
    return span


def build_sample_otlp_trace() -> dict[str, Any]:
    """Build a realistic, noisy OTLP JSON trace containing 3 structural waste patterns."""
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    root_span_id = "00f067aa0ba902b7"
    t0 = 1_735_689_600_000_000_000  # 2025-01-01T00:00:00Z in ns

    spans: list[dict[str, Any]] = []
    cursor_ms = 0

    def next_start(offset_ms: int) -> int:
        return t0 + offset_ms * 1_000_000

    # 1. Short routing/classification span on an expensive frontier model (Model Overkill)
    spans.append(
        _make_otlp_span(
            trace_id=trace_id,
            span_id="1000000000000001",
            parent_span_id=root_span_id,
            name="route_support_intent",
            start_ns=next_start(cursor_ms),
            duration_ms=320,
            attributes={
                "gen_ai.provider.name": "anthropic",
                "gen_ai.operation.name": "chat",
                "gen_ai.request.model": "claude-opus-4-6",
                "gen_ai.usage.input_tokens": 210,
                "gen_ai.usage.output_tokens": 14,
                "gen_ai.usage.cache_read.input_tokens": 0,
            },
        )
    )
    cursor_ms += 340

    # 2. Realistic noisy planning, retrieval, and healthy tool spans
    spans.append(
        _make_otlp_span(
            trace_id=trace_id,
            span_id="1000000000000002",
            parent_span_id=root_span_id,
            name="agent.plan_next_step",
            start_ns=next_start(cursor_ms),
            duration_ms=110,
            attributes={
                "gen_ai.operation.name": "plan",
                "gen_ai.provider.name": "openai",
                "gen_ai.request.model": "gpt-4o-mini",
                "gen_ai.usage.input_tokens": 350,
                "gen_ai.usage.output_tokens": 65,
            },
        )
    )
    cursor_ms += 120

    spans.append(
        _make_otlp_span(
            trace_id=trace_id,
            span_id="1000000000000003",
            parent_span_id=root_span_id,
            name="kb.vector_search",
            start_ns=next_start(cursor_ms),
            duration_ms=85,
            attributes={
                "gen_ai.operation.name": "retrieval",
                "db.system": "pgvector",
            },
        )
    )
    cursor_ms += 95

    spans.append(
        _make_otlp_span(
            trace_id=trace_id,
            span_id="1000000000000004",
            parent_span_id=root_span_id,
            name="lookup_account_tier",
            start_ns=next_start(cursor_ms),
            duration_ms=45,
            attributes={
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": "lookup_account_tier",
            },
        )
    )
    cursor_ms += 60

    # 3. 3x repeated execute_tool retry loop (Retry & Tool Thrashing)
    retry_configs = [
        ("1000000000000005", 2, "Timeout querying analytics warehouse", 950),
        ("1000000000000006", 2, "Timeout querying analytics warehouse", 980),
        ("1000000000000007", 1, None, 410),
    ]
    for span_id, status_code, status_msg, dur in retry_configs:
        spans.append(
            _make_otlp_span(
                trace_id=trace_id,
                span_id=span_id,
                parent_span_id=root_span_id,
                name="sql_query_runner",
                start_ns=next_start(cursor_ms),
                duration_ms=dur,
                attributes={
                    "gen_ai.operation.name": "execute_tool",
                    "gen_ai.tool.name": "sql_query_runner",
                },
                status_code=status_code,
                status_message=status_msg,
            )
        )
        cursor_ms += dur + 30

    # 4. Multi-turn chat sequence with quadratic input token growth (Context Snowballing)
    snowball_turns = [
        ("1000000000000008", "agent.turn_1", 1400, 220, 620),
        ("1000000000000009", "agent.turn_2", 4100, 260, 740),
        ("1000000000000010", "agent.turn_3", 9200, 310, 890),
        ("1000000000000011", "agent.turn_4", 17800, 340, 1120),
        ("1000000000000012", "agent.turn_5", 30500, 380, 1450),
    ]
    for span_id, turn_name, in_tok, out_tok, dur in snowball_turns:
        spans.append(
            _make_otlp_span(
                trace_id=trace_id,
                span_id=span_id,
                parent_span_id=root_span_id,
                name=turn_name,
                start_ns=next_start(cursor_ms),
                duration_ms=dur,
                attributes={
                    "gen_ai.provider.name": "openai",
                    "gen_ai.operation.name": "chat",
                    "gen_ai.request.model": "gpt-4o",
                    "gen_ai.usage.input_tokens": in_tok,
                    "gen_ai.usage.output_tokens": out_tok,
                    "gen_ai.usage.cache_read.input_tokens": 0,
                },
            )
        )
        cursor_ms += dur + 40

    # Root invoke_agent span inserted first in output list
    root_span = _make_otlp_span(
        trace_id=trace_id,
        span_id=root_span_id,
        parent_span_id=None,
        name="support_triage_agent",
        start_ns=t0,
        duration_ms=cursor_ms,
        attributes={
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.name": "support-triage-agent",
        },
    )

    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        _otlp_attr("service.name", "skimp-sample-agent"),
                        _otlp_attr("deployment.environment", "staging"),
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "skimp.sample", "version": __version__},
                        "spans": [root_span, *spans],
                    }
                ],
            }
        ]
    }


@app.command("generate-sample")
def generate_sample(
    out: Annotated[
        Path,
        typer.Option(
            "--out",
            "-o",
            help="Destination path for the generated OTel sample trace JSON.",
        ),
    ] = Path("sample_trace.json"),
) -> None:
    """Generate a realistic, noisy OTel JSON trace with structural token waste patterns."""
    payload = build_sample_otlp_trace()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    trace_id = spans[0]["traceId"]

    summary = Table(show_header=False, box=None, padding=(0, 2))
    summary.add_row("[bold]Output File[/bold]", str(out))
    summary.add_row("[bold]Trace ID[/bold]", trace_id)
    summary.add_row("[bold]Total Spans[/bold]", str(len(spans)))
    summary.add_row(
        "[bold]Injected Patterns[/bold]",
        "3x execute_tool retry loop, 5-turn context snowball, frontier-model router span",
    )

    console.print(
        Panel(
            summary,
            title="[bold green]Generated Sample OTel Trace[/bold green]",
            border_style="green",
        )
    )


def _format_usd(amount: float) -> str:
    if amount == 0:
        return "$0.00"
    if amount < 0.01:
        return f"${amount:.6f}".rstrip("0").rstrip(".")
    if amount < 1.0:
        return f"${amount:.4f}"
    return f"${amount:,.2f}"


@app.command("analyze")
def analyze(
    trace_file: Annotated[
        Path,
        typer.Argument(help="Path to an OTel JSON, NDJSON, or MLflow trace file."),
    ],
    html: Annotated[
        Path | None,
        typer.Option(
            "--html",
            help="Optional output path for a self-contained HTML report.",
        ),
    ] = None,
    daily_runs: Annotated[
        int | None,
        typer.Option(
            "--daily-runs",
            min=1,
            show_default="1000 (or config)",
            help="Estimated daily agent runs for projected monthly spend.",
        ),
    ] = None,
    config_path: Annotated[
        Path | None,
        typer.Option(
            "--config",
            help="Path to a TOML config file with custom model pricing.",
        ),
    ] = None,
) -> None:
    """Analyze an OTel/MLflow trace for cost and structural token waste."""
    try:
        config = SkimpConfig.from_toml(config_path) if config_path else SkimpConfig.discover()
        traces = parse_trace_file(trace_file)
    except (OSError, ValueError, TraceParseError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    effective_daily_runs = daily_runs if daily_runs is not None else config.daily_runs
    total_all_traces = 0.0

    for trace in traces:
        span_costs, trace_cost = estimate_trace_cost(
            trace,
            config=config,
            daily_runs=effective_daily_runs,
        )
        total_all_traces += trace_cost
        monthly_cost = project_monthly_cost(trace_cost, daily_runs=effective_daily_runs)

        table = Table(
            title=f"Trace {trace.trace_id} ({trace.source_format})",
            show_lines=False,
        )
        table.add_column("Span", style="bold", overflow="fold")
        table.add_column("Operation")
        table.add_column("Model", no_wrap=True)
        table.add_column("Input", justify="right")
        table.add_column("Cached", justify="right")
        table.add_column("Output", justify="right")
        table.add_column("Cost", justify="right", style="green", no_wrap=True)

        unpriced_models: list[str] = []
        for span, sc in zip(trace.spans, span_costs, strict=True):
            if not sc.model and sc.input_tokens == 0 and sc.output_tokens == 0:
                continue
            if sc.model and not sc.pricing_found and sc.model not in unpriced_models:
                unpriced_models.append(sc.model)
            cost_label = (
                _format_usd(sc.cost_usd) if sc.pricing_found else "[yellow]unpriced[/yellow]"
            )
            table.add_row(
                span.name,
                span.operation or "-",
                sc.model or "-",
                f"{sc.input_tokens:,}",
                f"{sc.cached_tokens:,}",
                f"{sc.output_tokens:,}",
                cost_label,
            )

        console.print(table)

        summary = Table(show_header=False, box=None, padding=(0, 2))
        summary.add_row("[bold]Total Spans[/bold]", str(len(trace.spans)))
        summary.add_row("[bold]Trace Cost[/bold]", _format_usd(trace_cost))
        summary.add_row(
            f"[bold]Projected Monthly (@ {effective_daily_runs:,}/day)[/bold]",
            f"[bold cyan]{_format_usd(monthly_cost)}[/bold cyan]",
        )
        if unpriced_models:
            summary.add_row(
                "[bold yellow]Unpriced Models[/bold yellow]",
                ", ".join(unpriced_models) + " (configure in skimp.toml)",
            )
        if html:
            summary.add_row(
                "[bold yellow]HTML Report[/bold yellow]",
                f"{html} (full HTML export & waste detectors coming in Bolts 05–06)",
            )

        console.print(Panel(summary, title="[bold]Cost Summary[/bold]", border_style="cyan"))

    if len(traces) > 1:
        total_monthly = project_monthly_cost(total_all_traces, daily_runs=effective_daily_runs)
        console.print(
            f"[bold]Combined ({len(traces)} traces):[/bold] "
            f"{_format_usd(total_all_traces)}/run | "
            f"{_format_usd(total_monthly)}/mo (@ {effective_daily_runs:,}/day)"
        )
