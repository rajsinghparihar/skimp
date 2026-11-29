"""Retry and tool-thrashing loop detector."""

from __future__ import annotations

from skimp.detectors.cost_estimator import DAYS_PER_MONTH, estimate_span_cost
from skimp.models import (
    Finding,
    NormalizedSpan,
    NormalizedTrace,
    Severity,
    SkimpConfig,
    SpanStatus,
    WasteCategory,
)

MIN_CONSECUTIVE_TOOL_CALLS = 3
MIN_FAILED_REPEATS = 2


def _collect_subtree_spans(
    trace: NormalizedTrace,
    root_span_ids: list[str],
) -> list[NormalizedSpan]:
    """Collect root spans plus all descendant spans safely (cycle-guarded)."""
    by_parent: dict[str | None, list[NormalizedSpan]] = {}
    by_id: dict[str, NormalizedSpan] = {}
    for span in trace.spans:
        by_parent.setdefault(span.parent_span_id, []).append(span)
        by_id.setdefault(span.span_id, span)

    visited: set[str] = set()
    collected: list[NormalizedSpan] = []
    stack = [by_id[sid] for sid in root_span_ids if sid in by_id]

    while stack:
        current = stack.pop()
        if current.span_id in visited:
            continue
        visited.add(current.span_id)
        collected.append(current)
        for child in by_parent.get(current.span_id, ()):
            if child.span_id not in visited:
                stack.append(child)

    return collected


def _redundant_spans_for_loop(spans: list[NormalizedSpan]) -> list[NormalizedSpan]:
    """Pick the redundant retry attempts to attribute waste to.

    If at least one attempt succeeded (`OK`), failed (`ERROR`) attempts and any extra
    attempts beyond the first success are redundant. Otherwise, all attempts after the
    first (`spans[1:]`) are redundant.
    """
    error_spans = [s for s in spans if s.status == SpanStatus.ERROR]
    non_error_spans = [s for s in spans if s.status != SpanStatus.ERROR]
    if error_spans and non_error_spans:
        return [*error_spans, *non_error_spans[1:]]
    return spans[1:]


def _summarize_loop_waste(
    trace: NormalizedTrace,
    redundant_roots: list[NormalizedSpan],
    *,
    config: SkimpConfig | None,
) -> tuple[int, float, float]:
    subtree = _collect_subtree_spans(trace, [s.span_id for s in redundant_roots])
    wasted_tokens = sum(s.input_tokens + s.output_tokens for s in subtree)
    savings_usd = sum(estimate_span_cost(s, config=config).cost_usd for s in subtree)
    wasted_ms = sum(s.duration_ms or 0.0 for s in redundant_roots)
    return wasted_tokens, savings_usd, wasted_ms


def _build_retry_finding(
    trace: NormalizedTrace,
    *,
    title: str,
    description: str,
    loop_spans: list[NormalizedSpan],
    redundant_spans: list[NormalizedSpan],
    recommendation: str,
    config: SkimpConfig | None,
    daily_runs: int,
    extra_metadata: dict[str, object],
) -> Finding:
    wasted_tokens, savings_usd, wasted_ms = _summarize_loop_waste(
        trace,
        redundant_spans,
        config=config,
    )
    monthly_savings = savings_usd * daily_runs * DAYS_PER_MONTH
    error_count = sum(1 for s in loop_spans if s.status == SpanStatus.ERROR)

    if error_count >= 3 or len(loop_spans) >= 5:
        severity = Severity.HIGH
    elif error_count >= 1:
        severity = Severity.MEDIUM
    else:
        severity = Severity.LOW

    return Finding(
        trace_id=trace.trace_id,
        category=WasteCategory.RETRY_LOOP,
        severity=severity,
        title=title,
        description=description,
        span_ids=[s.span_id for s in loop_spans],
        wasted_tokens=wasted_tokens,
        estimated_savings_usd=savings_usd,
        monthly_savings_usd=monthly_savings,
        recommendation=recommendation,
        metadata={
            "attempt_count": len(loop_spans),
            "error_count": error_count,
            "wasted_duration_ms": round(wasted_ms, 2),
            **extra_metadata,
        },
    )


def _detect_tool_loops(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None,
    daily_runs: int,
) -> tuple[list[Finding], set[str]]:
    """Detect repeated `execute_tool` calls grouped by parent span."""
    tools_by_parent: dict[str | None, list[NormalizedSpan]] = {}
    for span in trace.spans:
        if span.operation == "execute_tool":
            tools_by_parent.setdefault(span.parent_span_id, []).append(span)

    findings: list[Finding] = []
    flagged_span_ids: set[str] = set()

    for _parent_id, tool_spans in tools_by_parent.items():
        # 1. Contiguous streaks of the same tool under this parent
        runs: list[list[NormalizedSpan]] = []
        current_run: list[NormalizedSpan] = []
        current_key: str | None = None

        for span in tool_spans:
            tool_key = span.tool_name or span.name
            if tool_key == current_key:
                current_run.append(span)
            else:
                if current_run:
                    runs.append(current_run)
                current_run = [span]
                current_key = tool_key
        if current_run:
            runs.append(current_run)

        for run in runs:
            error_count = sum(1 for s in run if s.status == SpanStatus.ERROR)
            if len(run) >= MIN_CONSECUTIVE_TOOL_CALLS or (
                len(run) >= MIN_FAILED_REPEATS and error_count >= 1
            ):
                tool_label = run[0].tool_name or run[0].name
                redundant = _redundant_spans_for_loop(run)
                findings.append(
                    _build_retry_finding(
                        trace,
                        title=f"Repeated tool loop: '{tool_label}' called {len(run)}x",
                        description=(
                            f"Tool '{tool_label}' was invoked {len(run)} consecutive times "
                            f"({error_count} failed) under the same parent span."
                        ),
                        loop_spans=run,
                        redundant_spans=redundant,
                        recommendation=(
                            f"Add input validation, circuit-breaking, or cached fallback "
                            f"for '{tool_label}' to stop repeated retries."
                        ),
                        config=config,
                        daily_runs=daily_runs,
                        extra_metadata={"tool_name": tool_label},
                    )
                )
                flagged_span_ids.update(s.span_id for s in run)

        # 2. Interleaved repeated tool failures under the same parent
        failed_by_tool: dict[str, list[NormalizedSpan]] = {}
        for span in tool_spans:
            if span.span_id in flagged_span_ids:
                continue
            if span.status == SpanStatus.ERROR:
                tool_key = span.tool_name or span.name
                failed_by_tool.setdefault(tool_key, []).append(span)

        for tool_label, failed_spans in failed_by_tool.items():
            if len(failed_spans) >= MIN_FAILED_REPEATS:
                findings.append(
                    _build_retry_finding(
                        trace,
                        title=f"Repeated tool failures: '{tool_label}' failed {len(failed_spans)}x",
                        description=(
                            f"Tool '{tool_label}' failed {len(failed_spans)} times under "
                            f"the same parent span."
                        ),
                        loop_spans=failed_spans,
                        redundant_spans=failed_spans[1:],
                        recommendation=(
                            f"Fix root cause or abort early after repeated '{tool_label}' errors."
                        ),
                        config=config,
                        daily_runs=daily_runs,
                        extra_metadata={"tool_name": tool_label},
                    )
                )
                flagged_span_ids.update(s.span_id for s in failed_spans)

    return findings, flagged_span_ids


def _detect_failed_span_loops(
    trace: NormalizedTrace,
    *,
    already_flagged: set[str],
    config: SkimpConfig | None,
    daily_runs: int,
) -> list[Finding]:
    """Detect repeated `ERROR` spans for non-tool operations under the same parent."""
    failed_groups: dict[tuple[str | None, str | None, str], list[NormalizedSpan]] = {}
    for span in trace.spans:
        if span.span_id in already_flagged or span.status != SpanStatus.ERROR:
            continue
        key = (span.parent_span_id, span.operation, span.name)
        failed_groups.setdefault(key, []).append(span)

    findings: list[Finding] = []
    for (_parent_id, operation, span_name), failed_spans in failed_groups.items():
        if len(failed_spans) < MIN_FAILED_REPEATS:
            continue

        op_label = operation or "span"
        findings.append(
            _build_retry_finding(
                trace,
                title=f"Repeated {op_label} failures: '{span_name}' failed {len(failed_spans)}x",
                description=(
                    f"Span '{span_name}' ({op_label}) failed {len(failed_spans)} times "
                    f"within the same parent context."
                ),
                loop_spans=failed_spans,
                redundant_spans=failed_spans[1:],
                recommendation=(
                    "Add bounded backoff, schema/guardrail checks, or fallback routing "
                    f"before retrying '{span_name}'."
                ),
                config=config,
                daily_runs=daily_runs,
                extra_metadata={"operation": operation, "span_name": span_name},
            )
        )
    return findings


def detect_retry_loops(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> list[Finding]:
    """Flag repeated execute_tool calls or repeated failed spans within the same parent trace."""
    tool_findings, flagged_ids = _detect_tool_loops(
        trace,
        config=config,
        daily_runs=daily_runs,
    )
    failed_findings = _detect_failed_span_loops(
        trace,
        already_flagged=flagged_ids,
        config=config,
        daily_runs=daily_runs,
    )
    return [*tool_findings, *failed_findings]
