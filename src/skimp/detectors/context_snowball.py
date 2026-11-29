"""Context snowballing detector for multi-turn chat input token growth."""

from __future__ import annotations

from skimp.detectors.cost_estimator import DAYS_PER_MONTH, estimate_span_cost
from skimp.models import (
    Finding,
    NormalizedSpan,
    NormalizedTrace,
    Severity,
    SkimpConfig,
    WasteCategory,
)

MIN_SNOWBALL_TURNS = 3
MIN_GROWTH_RATIO = 3.0
MIN_FINAL_INPUT_TOKENS = 2000
ACCELERATION_RATIO = 1.5
HIGH_STEP_MULTIPLIER = 1.25


def _extract_monotonic_runs(spans: list[NormalizedSpan]) -> list[list[NormalizedSpan]]:
    """Split spans into maximal contiguous runs of non-decreasing positive `input_tokens`."""
    runs: list[list[NormalizedSpan]] = []
    current: list[NormalizedSpan] = []

    for span in spans:
        if span.input_tokens <= 0:
            if current:
                runs.append(current)
                current = []
            continue

        if not current or span.input_tokens >= current[-1].input_tokens:
            current.append(span)
        else:
            runs.append(current)
            current = [span]

    if current:
        runs.append(current)
    return runs


def _is_snowball_run(run: list[NormalizedSpan]) -> bool:
    if len(run) < MIN_SNOWBALL_TURNS:
        return False

    first_in = run[0].input_tokens
    last_in = run[-1].input_tokens
    if first_in <= 0 or last_in < MIN_FINAL_INPUT_TOKENS:
        return False
    if (last_in / first_in) < MIN_GROWTH_RATIO:
        return False

    deltas = [run[i + 1].input_tokens - run[i].input_tokens for i in range(len(run) - 1)]
    positive_deltas = [d for d in deltas if d > 0]
    if len(positive_deltas) < 2:
        return False

    first_delta = positive_deltas[0]
    last_delta = positive_deltas[-1]
    avg_delta = sum(deltas) / len(deltas)

    # Catch accelerating growth (quadratic) or steps vastly exceeding initial context size.
    return (last_delta >= first_delta * ACCELERATION_RATIO) or (
        avg_delta > first_in * HIGH_STEP_MULTIPLIER
    )


def _compute_run_waste(
    run: list[NormalizedSpan],
    *,
    config: SkimpConfig | None,
) -> tuple[int, float]:
    """Estimate wasted input tokens and USD savings over a linear-growth baseline."""
    first_in = run[0].input_tokens
    first_delta = max(1, run[1].input_tokens - first_in)
    linear_step = max(250, min(int(first_in * 0.5), first_delta))

    wasted_tokens = 0
    savings_usd = 0.0

    for idx, span in enumerate(run):
        baseline_in = first_in + idx * linear_step
        excess = max(0, span.input_tokens - baseline_in)
        if excess == 0:
            continue

        wasted_tokens += excess
        span_cost = estimate_span_cost(span, config=config)
        if span_cost.pricing_found and span.input_tokens > 0:
            # Attribute savings proportionally to input/cached pricing (exclude output cost).
            no_output_span = span.model_copy(update={"output_tokens": 0})
            input_only_cost = estimate_span_cost(no_output_span, config=config).cost_usd
            savings_usd += input_only_cost * (excess / span.input_tokens)

    return wasted_tokens, savings_usd


def detect_context_snowball(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> list[Finding]:
    """Flag multi-turn chat sequences where input tokens grow sharply across turns."""
    # Group chat spans by (parent_span_id, model) so unrelated routers/classifiers
    # on a different model under the same parent do not merge into the conversation loop.
    grouped_chats: dict[tuple[str | None, str | None], list[NormalizedSpan]] = {}
    for span in trace.spans:
        if span.operation == "chat":
            key = (span.parent_span_id, span.model)
            grouped_chats.setdefault(key, []).append(span)

    findings: list[Finding] = []
    for (_parent_id, model), chat_spans in grouped_chats.items():
        for run in _extract_monotonic_runs(chat_spans):
            if not _is_snowball_run(run):
                continue

            wasted_tokens, savings_usd = _compute_run_waste(run, config=config)
            if wasted_tokens <= 0:
                continue

            first_in = run[0].input_tokens
            last_in = run[-1].input_tokens
            growth_ratio = last_in / first_in
            monthly_savings = savings_usd * daily_runs * DAYS_PER_MONTH

            if growth_ratio >= 10.0 or last_in >= 20_000:
                severity = Severity.HIGH
            else:
                severity = Severity.MEDIUM

            model_label = model or "unknown model"
            findings.append(
                Finding(
                    trace_id=trace.trace_id,
                    category=WasteCategory.CONTEXT_SNOWBALL,
                    severity=severity,
                    title=f"Context snowballing across {len(run)} chat turns ({model_label})",
                    description=(
                        f"Input tokens grew {growth_ratio:.1f}x across {len(run)} consecutive "
                        f"chat turns ({first_in:,} -> {last_in:,} tokens), wasting ~"
                        f"{wasted_tokens:,} input tokens vs. a bounded-history baseline."
                    ),
                    span_ids=[s.span_id for s in run],
                    wasted_tokens=wasted_tokens,
                    estimated_savings_usd=savings_usd,
                    monthly_savings_usd=monthly_savings,
                    recommendation=(
                        "Summarize or truncate older tool outputs and conversation turns, "
                        "or apply a sliding context window with prompt caching on static prefixes."
                    ),
                    metadata={
                        "turns": len(run),
                        "model": model,
                        "first_input_tokens": first_in,
                        "last_input_tokens": last_in,
                        "growth_ratio": round(growth_ratio, 2),
                    },
                )
            )

    return findings
