"""Rich terminal summary and self-contained HTML report generator."""

from __future__ import annotations

import html
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from skimp import __version__
from skimp.detectors.context_snowball import detect_context_snowball
from skimp.detectors.cost_estimator import estimate_trace_cost, project_monthly_cost
from skimp.detectors.model_overkill import detect_model_overkill
from skimp.detectors.retry_loops import detect_retry_loops
from skimp.models import (
    Finding,
    NormalizedTrace,
    Severity,
    SkimpConfig,
    TraceAnalysis,
)

_SEVERITY_ORDER: dict[Severity, int] = {
    Severity.CRITICAL: 4,
    Severity.HIGH: 3,
    Severity.MEDIUM: 2,
    Severity.LOW: 1,
}

_SEVERITY_STYLE: dict[Severity, str] = {
    Severity.CRITICAL: "bold red",
    Severity.HIGH: "red",
    Severity.MEDIUM: "yellow",
    Severity.LOW: "cyan",
}

PRO_WAITLIST_URL = "https://rajsinghparihar.github.io/skimp/#waitlist"


def format_usd(amount: float) -> str:
    """Format a USD dollar figure clearly across micro-cent and monthly scales."""
    if amount == 0:
        return "$0.00"
    if amount < 0.01:
        return f"${amount:.6f}".rstrip("0").rstrip(".")
    if amount < 1.0:
        return f"${amount:.4f}"
    return f"${amount:,.2f}"


def analyze_trace(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> TraceAnalysis:
    """Run cost estimation and all metadata-only waste detectors on a normalized trace."""
    span_costs, total_cost = estimate_trace_cost(
        trace,
        config=config,
        daily_runs=daily_runs,
    )
    projected_monthly_cost = project_monthly_cost(total_cost, daily_runs=daily_runs)

    findings: list[Finding] = [
        *detect_context_snowball(trace, config=config, daily_runs=daily_runs),
        *detect_retry_loops(trace, config=config, daily_runs=daily_runs),
        *detect_model_overkill(trace, config=config, daily_runs=daily_runs),
    ]
    findings.sort(
        key=lambda f: (
            f.monthly_savings_usd,
            _SEVERITY_ORDER.get(f.severity, 0),
            f.wasted_tokens,
        ),
        reverse=True,
    )

    raw_monthly_savings = sum(f.monthly_savings_usd for f in findings)
    projected_monthly_savings = min(projected_monthly_cost, raw_monthly_savings)

    return TraceAnalysis(
        trace_id=trace.trace_id,
        total_spans=len(trace.spans),
        total_input_tokens=sum(s.input_tokens for s in trace.spans),
        total_output_tokens=sum(s.output_tokens for s in trace.spans),
        total_cached_tokens=sum(s.cached_tokens for s in trace.spans),
        total_cost_usd=total_cost,
        daily_runs=daily_runs,
        projected_monthly_cost_usd=projected_monthly_cost,
        projected_monthly_savings_usd=projected_monthly_savings,
        span_costs=span_costs,
        findings=findings,
    )


def render_terminal_report(
    analyses: list[TraceAnalysis],
    *,
    console: Console | None = None,
) -> None:
    """Render a Rich terminal summary of trace cost and ranked waste findings."""
    target = console or Console()
    if not analyses:
        target.print("[yellow]No traces to report.[/yellow]")
        return

    for analysis in analyses:
        unpriced_models: list[str] = []
        cost_table = Table(title=f"Trace {analysis.trace_id} — Span Costs", show_lines=False)
        cost_table.add_column("Span ID", style="dim", no_wrap=True)
        cost_table.add_column("Model", no_wrap=True)
        cost_table.add_column("Input", justify="right")
        cost_table.add_column("Cached", justify="right")
        cost_table.add_column("Output", justify="right")
        cost_table.add_column("Cost", justify="right", style="green", no_wrap=True)

        for sc in analysis.span_costs:
            if not sc.model and sc.input_tokens == 0 and sc.output_tokens == 0:
                continue
            if sc.model and not sc.pricing_found and sc.model not in unpriced_models:
                unpriced_models.append(sc.model)
            cost_label = (
                format_usd(sc.cost_usd) if sc.pricing_found else "[yellow]unpriced[/yellow]"
            )
            cost_table.add_row(
                sc.span_id[:16],
                sc.model or "-",
                f"{sc.input_tokens:,}",
                f"{sc.cached_tokens:,}",
                f"{sc.output_tokens:,}",
                cost_label,
            )

        target.print(cost_table)

        summary = Table(show_header=False, box=None, padding=(0, 2))
        summary.add_row("[bold]Total Spans[/bold]", str(analysis.total_spans))
        summary.add_row(
            "[bold]Total Tokens[/bold]",
            (
                f"{analysis.total_input_tokens:,} in "
                f"({analysis.total_cached_tokens:,} cached) / "
                f"{analysis.total_output_tokens:,} out"
            ),
        )
        summary.add_row("[bold]Trace Cost[/bold]", format_usd(analysis.total_cost_usd))
        summary.add_row(
            f"[bold]Projected Monthly Burn (@ {analysis.daily_runs:,}/day)[/bold]",
            f"[bold cyan]{format_usd(analysis.projected_monthly_cost_usd)}[/bold cyan]",
        )
        summary.add_row(
            "[bold]Projected Monthly Savings[/bold]",
            f"[bold green]{format_usd(analysis.projected_monthly_savings_usd)}[/bold green]",
        )
        if unpriced_models:
            summary.add_row(
                "[bold yellow]Unpriced Models[/bold yellow]",
                ", ".join(unpriced_models) + " (configure in skimp.toml)",
            )
        target.print(
            Panel(summary, title="[bold]Cost & Savings Summary[/bold]", border_style="cyan")
        )

        if not analysis.findings:
            target.print(
                Panel(
                    "No structural token waste patterns detected.",
                    title="[bold green]Clean Trace[/bold green]",
                    border_style="green",
                )
            )
            continue

        findings_table = Table(
            title=f"Ranked Waste Findings ({len(analysis.findings)})",
            show_lines=True,
        )
        findings_table.add_column("#", justify="right", style="bold", no_wrap=True)
        findings_table.add_column("Severity", no_wrap=True)
        findings_table.add_column("Category", no_wrap=True)
        findings_table.add_column("Finding & Fix", overflow="fold")
        findings_table.add_column(
            "Monthly Savings", justify="right", style="bold green", no_wrap=True
        )

        for idx, finding in enumerate(analysis.findings, start=1):
            sev_style = _SEVERITY_STYLE.get(finding.severity, "white")
            detail = (
                f"[bold]{finding.title}[/bold]\n"
                f"{finding.description}\n"
                f"[dim]Fix: {finding.recommendation}[/dim]"
            )
            findings_table.add_row(
                str(idx),
                f"[{sev_style}]{finding.severity.value.upper()}[/{sev_style}]",
                finding.category.value,
                detail,
                f"{format_usd(finding.monthly_savings_usd)}/mo",
            )

        target.print(findings_table)

    if len(analyses) > 1:
        total_cost = sum(a.total_cost_usd for a in analyses)
        total_burn = sum(a.projected_monthly_cost_usd for a in analyses)
        total_save = sum(a.projected_monthly_savings_usd for a in analyses)
        target.print(
            f"[bold]Portfolio ({len(analyses)} traces):[/bold] "
            f"{format_usd(total_cost)}/run | "
            f"{format_usd(total_burn)}/mo burn | "
            f"[green]{format_usd(total_save)}/mo potential savings[/green]"
        )


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _render_span_row(sc: object) -> str:
    from skimp.models import SpanCost

    assert isinstance(sc, SpanCost)
    cost_str = format_usd(sc.cost_usd) if sc.pricing_found else "unpriced"
    return (
        f"<tr>"
        f'<td class="mono">{_esc(sc.span_id)}</td>'
        f'<td class="mono">{_esc(sc.model or "-")}</td>'
        f'<td class="num">{_esc(f"{sc.input_tokens:,}")}</td>'
        f'<td class="num">{_esc(f"{sc.cached_tokens:,}")}</td>'
        f'<td class="num">{_esc(f"{sc.output_tokens:,}")}</td>'
        f'<td class="num">{_esc(cost_str)}</td>'
        f"</tr>"
    )


def render_html_report(analyses: list[TraceAnalysis], out_path: Path) -> None:
    """Write a self-contained, zero-dependency HTML audit report with Pro waitlist CTA."""
    total_cost = sum(a.total_cost_usd for a in analyses)
    total_monthly_burn = sum(a.projected_monthly_cost_usd for a in analyses)
    total_monthly_savings = sum(a.projected_monthly_savings_usd for a in analyses)
    total_findings = sum(len(a.findings) for a in analyses)
    daily_runs = analyses[0].daily_runs if analyses else 1000

    trace_sections: list[str] = []
    for analysis in analyses:
        if analysis.findings:
            finding_cards = "\n".join(
                f"""
                <article class="finding-card sev-{_esc(f.severity.value)}">
                  <div class="finding-head">
                    <span class="badge sev-{_esc(f.severity.value)}">
                      {_esc(f.severity.value.upper())}
                    </span>
                    <span class="category">{_esc(f.category.value)}</span>
                    <span class="savings">Save {_esc(format_usd(f.monthly_savings_usd))}/mo</span>
                  </div>
                  <h3>{_esc(f.title)}</h3>
                  <p>{_esc(f.description)}</p>
                  <p class="rec"><strong>Recommendation:</strong> {_esc(f.recommendation)}</p>
                  <div class="meta">
                    <span>Per-run savings: {_esc(format_usd(f.estimated_savings_usd))}</span>
                    <span>Wasted tokens: {_esc(f"{f.wasted_tokens:,}")}</span>
                    <span>Spans: {_esc(", ".join(f.span_ids))}</span>
                  </div>
                </article>
                """
                for f in analysis.findings
            )
        else:
            finding_cards = (
                '<p class="clean">No structural token waste patterns detected in this trace.</p>'
            )

        span_rows = "\n".join(
            _render_span_row(sc)
            for sc in analysis.span_costs
            if sc.model or sc.input_tokens > 0 or sc.output_tokens > 0
        )

        savings_lbl = _esc(format_usd(analysis.projected_monthly_savings_usd))
        trace_sections.append(
            f"""
            <section class="trace-block">
              <div class="trace-header">
                <h2>Trace <span class="mono">{_esc(analysis.trace_id)}</span></h2>
                <div class="trace-stats">
                  <span>Spans: {_esc(analysis.total_spans)}</span>
                  <span>Trace Cost: {_esc(format_usd(analysis.total_cost_usd))}</span>
                  <span>Monthly Burn: {_esc(format_usd(analysis.projected_monthly_cost_usd))}</span>
                  <span class="green">Potential Savings: {savings_lbl}/mo</span>
                </div>
              </div>
              <div class="findings-list">{finding_cards}</div>
              <details class="spans-details">
                <summary>Per-Span Token &amp; Cost Breakdown</summary>
                <table>
                  <thead>
                    <tr>
                      <th>Span ID</th>
                      <th>Model</th>
                      <th class="num">Input</th>
                      <th class="num">Cached</th>
                      <th class="num">Output</th>
                      <th class="num">Cost</th>
                    </tr>
                  </thead>
                  <tbody>{span_rows}</tbody>
                </table>
              </details>
            </section>
            """
        )

    document = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>skimp Token Waste Audit Report</title>
  <style>
    :root {{
      --bg: #09090b;
      --surface: #0c0c0e;
      --surface-2: #111113;
      --border: #27272a;
      --border-strong: #3f3f46;
      --text: #fafafa;
      --muted: #a1a1aa;
      --subtle: #71717a;
      --accent: #fafafa;
      --green: #34d399;
      --red: #f87171;
      --yellow: #fbbf24;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 2.5rem 1rem 4rem;
      background: var(--bg);
      color: var(--text);
      font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      font-size: 14px;
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
    }}
    .container {{ max-width: 960px; margin: 0 auto; }}
    header {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      flex-wrap: wrap;
      gap: 0.75rem;
      border-bottom: 1px solid var(--border);
      padding-bottom: 1rem;
      margin-bottom: 1.5rem;
    }}
    header h1 {{ margin: 0; font-size: 1.5rem; font-weight: 600; letter-spacing: -0.025em; }}
    .tagline {{ color: var(--muted); font-size: 0.875rem; }}
    .kpis {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 1px;
      background: var(--border);
      border: 1px solid var(--border);
      border-radius: 8px;
      overflow: hidden;
      margin-bottom: 1.75rem;
    }}
    .kpi {{
      background: var(--bg);
      padding: 1rem 1.25rem;
    }}
    .kpi-label {{
      color: var(--subtle);
      font-size: 0.75rem;
      font-weight: 500;
    }}
    .kpi-value {{
      font-size: 1.45rem;
      font-weight: 700;
      letter-spacing: -0.02em;
      font-variant-numeric: tabular-nums;
      margin-top: 0.25rem;
    }}
    .green {{ color: var(--green); }}
    .trace-block {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 1.25rem;
      margin-bottom: 1.25rem;
    }}
    .trace-header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 0.75rem;
      margin-bottom: 1rem;
      padding-bottom: 0.75rem;
      border-bottom: 1px solid var(--border);
    }}
    .trace-header h2 {{ margin: 0; font-size: 1rem; font-weight: 600; }}
    .trace-stats {{
      display: flex;
      flex-wrap: wrap;
      gap: 1rem;
      color: var(--muted);
      font-size: 0.84rem;
    }}
    .findings-list {{ display: grid; gap: 0.75rem; }}
    .finding-card {{
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-left: 3px solid var(--border-strong);
      border-radius: 6px;
      padding: 1rem;
    }}
    .finding-card.sev-high, .finding-card.sev-critical {{ border-left-color: var(--red); }}
    .finding-card.sev-medium {{ border-left-color: var(--yellow); }}
    .finding-head {{
      display: flex;
      align-items: center;
      gap: 0.5rem;
      flex-wrap: wrap;
      margin-bottom: 0.4rem;
    }}
    .badge {{
      font-size: 0.7rem;
      font-weight: 600;
      padding: 0.12rem 0.5rem;
      border-radius: 9999px;
      border: 1px solid var(--border);
      background: #18181b;
      color: var(--muted);
    }}
    .badge.sev-high, .badge.sev-critical {{
      border-color: rgba(248, 113, 113, 0.35);
      color: var(--red);
    }}
    .badge.sev-medium {{
      border-color: rgba(251, 191, 36, 0.35);
      color: var(--yellow);
    }}
    .category {{
      color: var(--subtle);
      font-family: ui-monospace, SFMono-Regular, monospace;
      font-size: 0.78rem;
    }}
    .savings {{ margin-left: auto; color: var(--green); font-weight: 600; font-size: 0.875rem; }}
    .finding-card h3 {{ margin: 0.2rem 0 0.35rem; font-size: 0.98rem; font-weight: 600; }}
    .finding-card p {{ margin: 0.25rem 0; color: var(--muted); font-size: 0.875rem; }}
    .rec {{ color: var(--text); }}
    .meta {{
      display: flex;
      flex-wrap: wrap;
      gap: 1rem;
      margin-top: 0.55rem;
      color: var(--subtle);
      font-size: 0.75rem;
      font-family: ui-monospace, SFMono-Regular, monospace;
    }}
    .spans-details {{ margin-top: 1rem; }}
    .spans-details summary {{ cursor: pointer; color: var(--muted); font-size: 0.85rem; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 0.75rem; font-size: 0.84rem; }}
    th, td {{ padding: 0.5rem 0.6rem; border-bottom: 1px solid var(--border); text-align: left; }}
    th {{ color: var(--subtle); font-weight: 500; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, monospace; }}
    .clean {{ color: var(--green); margin: 0.5rem 0; }}
    footer.cta {{
      margin-top: 2rem;
      padding: 1.25rem 1.5rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 1rem;
    }}
    footer.cta h3 {{ margin: 0 0 0.2rem; font-size: 1rem; font-weight: 600; }}
    footer.cta p {{ margin: 0; color: var(--muted); font-size: 0.875rem; }}
    .cta-btn {{
      display: inline-flex;
      align-items: center;
      height: 36px;
      background: var(--accent);
      color: #09090b;
      font-weight: 600;
      font-size: 0.85rem;
      text-decoration: none;
      padding: 0 1rem;
      border-radius: 6px;
      white-space: nowrap;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>skimp Token Waste Audit</h1>
        <div class="tagline">
          Skimp on tokens, not on quality. &middot;
          Privacy-first metadata analysis (v{_esc(__version__)})
        </div>
      </div>
      <div class="tagline">Projection: {_esc(f"{daily_runs:,}")} runs/day</div>
    </header>

    <section class="kpis">
      <div class="kpi">
        <div class="kpi-label">Trace Cost</div>
        <div class="kpi-value">{_esc(format_usd(total_cost))}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Projected Monthly Burn</div>
        <div class="kpi-value">{_esc(format_usd(total_monthly_burn))}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Projected Monthly Savings</div>
        <div class="kpi-value green">{_esc(format_usd(total_monthly_savings))}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Waste Findings</div>
        <div class="kpi-value">{_esc(total_findings)}</div>
      </div>
    </section>

    {"".join(trace_sections)}

    <footer class="cta">
      <div>
        <h3>Catch token regressions before they ship to production</h3>
        <p>
          Join the skimp Pro waitlist for automated CI/CD GitHub Action cost gates,
          OTel ingestion, and Slack drift alerts.
        </p>
      </div>
      <a
        class="cta-btn"
        href="{_esc(PRO_WAITLIST_URL)}"
        target="_blank"
        rel="noopener noreferrer"
      >Join Pro Waitlist &rarr;</a>
    </footer>
  </div>
</body>
</html>
"""

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(document, encoding="utf-8")
