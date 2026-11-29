"""Unit tests for metadata-only context_snowball and retry_loops detectors."""

from __future__ import annotations

import pytest

from skimp.cli import build_sample_otlp_trace
from skimp.detectors.context_snowball import detect_context_snowball
from skimp.detectors.retry_loops import detect_retry_loops
from skimp.models import (
    NormalizedSpan,
    NormalizedTrace,
    Severity,
    SpanStatus,
    WasteCategory,
)
from skimp.parsers.otel import parse_trace_payload


def test_sample_trace_triggers_snowball_and_retry_detectors() -> None:
    trace = parse_trace_payload(build_sample_otlp_trace())[0]

    snowball_findings = detect_context_snowball(trace, daily_runs=500)
    assert len(snowball_findings) == 1
    sb = snowball_findings[0]
    assert sb.category == WasteCategory.CONTEXT_SNOWBALL
    assert sb.severity == Severity.HIGH
    assert len(sb.span_ids) == 5
    assert sb.wasted_tokens > 0
    assert sb.estimated_savings_usd > 0
    assert sb.monthly_savings_usd == pytest.approx(sb.estimated_savings_usd * 500 * 30)

    retry_findings = detect_retry_loops(trace, daily_runs=500)
    assert len(retry_findings) == 1
    rl = retry_findings[0]
    assert rl.category == WasteCategory.RETRY_LOOP
    assert rl.severity == Severity.MEDIUM
    assert len(rl.span_ids) == 3
    assert rl.metadata["tool_name"] == "sql_query_runner"
    assert rl.metadata["error_count"] == 2
    assert rl.metadata["wasted_duration_ms"] == pytest.approx(950 + 980)


def test_context_snowball_ignores_steady_linear_and_tiny_chats() -> None:
    linear_trace = NormalizedTrace(
        trace_id="t-linear",
        spans=[
            NormalizedSpan(
                trace_id="t-linear",
                span_id=f"s{i}",
                parent_span_id="root",
                name=f"turn_{i}",
                operation="chat",
                model="gpt-4o",
                input_tokens=1000 + i * 350,
                output_tokens=120,
            )
            for i in range(7)
        ],
    )
    assert detect_context_snowball(linear_trace) == []

    tiny_trace = NormalizedTrace(
        trace_id="t-tiny",
        spans=[
            NormalizedSpan(
                trace_id="t-tiny",
                span_id=f"t{i}",
                operation="chat",
                name=f"mini_{i}",
                model="gpt-4o",
                input_tokens=tokens,
            )
            for i, tokens in enumerate([10, 30, 90, 270])
        ],
    )
    assert detect_context_snowball(tiny_trace) == []


def test_context_snowball_handles_trailing_short_chat_and_zero_input_safely() -> None:
    trace = NormalizedTrace(
        trace_id="t-mixed",
        spans=[
            NormalizedSpan(
                trace_id="t-mixed",
                span_id="zero",
                parent_span_id="root",
                name="empty",
                operation="chat",
                model="gpt-4o",
                input_tokens=0,
            ),
            NormalizedSpan(
                trace_id="t-mixed",
                span_id="s1",
                parent_span_id="root",
                name="t1",
                operation="chat",
                model="gpt-4o",
                input_tokens=1000,
            ),
            NormalizedSpan(
                trace_id="t-mixed",
                span_id="s2",
                parent_span_id="root",
                name="t2",
                operation="chat",
                model="gpt-4o",
                input_tokens=3000,
            ),
            NormalizedSpan(
                trace_id="t-mixed",
                span_id="s3",
                parent_span_id="root",
                name="t3",
                operation="chat",
                model="gpt-4o",
                input_tokens=8000,
            ),
            NormalizedSpan(
                trace_id="t-mixed",
                span_id="s4",
                parent_span_id="root",
                name="t4",
                operation="chat",
                model="gpt-4o",
                input_tokens=16000,
            ),
            NormalizedSpan(
                trace_id="t-mixed",
                span_id="summary",
                parent_span_id="root",
                name="final_summary",
                operation="chat",
                model="gpt-4o",
                input_tokens=400,
            ),
        ],
    )

    findings = detect_context_snowball(trace)
    assert len(findings) == 1
    assert findings[0].span_ids == ["s1", "s2", "s3", "s4"]


def test_context_snowball_discounts_cached_tokens_and_handles_unpriced_models() -> None:
    uncached = NormalizedTrace(
        trace_id="t-uncached",
        spans=[
            NormalizedSpan(
                trace_id="t-uncached",
                span_id=f"u{i}",
                operation="chat",
                name=f"turn_{i}",
                model="gpt-4o",
                input_tokens=tok,
                cached_tokens=0,
            )
            for i, tok in enumerate([1000, 3000, 8000, 16000])
        ],
    )
    mostly_cached = NormalizedTrace(
        trace_id="t-cached",
        spans=[
            NormalizedSpan(
                trace_id="t-cached",
                span_id=f"c{i}",
                operation="chat",
                name=f"turn_{i}",
                model="gpt-4o",
                input_tokens=tok,
                cached_tokens=int(tok * 0.8),
            )
            for i, tok in enumerate([1000, 3000, 8000, 16000])
        ],
    )
    unpriced = NormalizedTrace(
        trace_id="t-unpriced",
        spans=[
            NormalizedSpan(
                trace_id="t-unpriced",
                span_id=f"p{i}",
                operation="chat",
                name=f"turn_{i}",
                model="custom-unpriced-v1",
                input_tokens=tok,
            )
            for i, tok in enumerate([1000, 3000, 8000, 16000])
        ],
    )

    f_uncached = detect_context_snowball(uncached)[0]
    f_cached = detect_context_snowball(mostly_cached)[0]
    f_unpriced = detect_context_snowball(unpriced)[0]

    assert f_uncached.wasted_tokens == f_cached.wasted_tokens
    assert f_cached.estimated_savings_usd < f_uncached.estimated_savings_usd
    assert f_unpriced.wasted_tokens > 0
    assert f_unpriced.estimated_savings_usd == 0.0


def test_retry_loops_attributes_nested_child_llm_tokens_and_dollars() -> None:
    trace = NormalizedTrace(
        trace_id="t-tool-llm",
        spans=[
            NormalizedSpan(
                trace_id="t-tool-llm",
                span_id="tool-1",
                parent_span_id="root",
                operation="execute_tool",
                tool_name="doc_parser",
                name="doc_parser",
                status=SpanStatus.ERROR,
                duration_ms=200.0,
            ),
            NormalizedSpan(
                trace_id="t-tool-llm",
                span_id="llm-1",
                parent_span_id="tool-1",
                operation="chat",
                name="extract",
                model="gpt-4o",  # $2.50/1M in, $10.00/1M out
                input_tokens=100_000,
                output_tokens=10_000,
            ),
            NormalizedSpan(
                trace_id="t-tool-llm",
                span_id="tool-2",
                parent_span_id="root",
                operation="execute_tool",
                tool_name="doc_parser",
                name="doc_parser",
                status=SpanStatus.OK,
                duration_ms=150.0,
            ),
            NormalizedSpan(
                trace_id="t-tool-llm",
                span_id="llm-2",
                parent_span_id="tool-2",
                operation="chat",
                name="extract",
                model="gpt-4o",
                input_tokens=100_000,
                output_tokens=10_000,
            ),
        ],
    )

    findings = detect_retry_loops(trace, daily_runs=100)
    assert len(findings) == 1
    f = findings[0]
    # Redundant attempt is tool-1 (+ child llm-1): 110,000 tokens
    # Cost: 0.1 * 2.50 + 0.01 * 10.00 = 0.25 + 0.10 = 0.35
    assert f.wasted_tokens == 110_000
    assert f.estimated_savings_usd == pytest.approx(0.35)
    assert f.monthly_savings_usd == pytest.approx(0.35 * 100 * 30)


def test_retry_loops_handles_ok_repeats_non_tool_errors_and_interleaved_failures() -> None:
    trace = NormalizedTrace(
        trace_id="t-loops",
        spans=[
            # Non-consecutive 2x OK calls: must NOT be flagged
            NormalizedSpan(
                trace_id="t-loops",
                span_id="ok1",
                parent_span_id="root",
                operation="execute_tool",
                tool_name="search",
                name="search",
                status=SpanStatus.OK,
            ),
            NormalizedSpan(
                trace_id="t-loops",
                span_id="ok-mid",
                parent_span_id="root",
                operation="execute_tool",
                tool_name="fetch",
                name="fetch",
                status=SpanStatus.OK,
            ),
            NormalizedSpan(
                trace_id="t-loops",
                span_id="ok2",
                parent_span_id="root",
                operation="execute_tool",
                tool_name="search",
                name="search",
                status=SpanStatus.OK,
            ),
            # 3x consecutive OK polling calls: flagged as LOW
            NormalizedSpan(
                trace_id="t-loops",
                span_id="poll1",
                parent_span_id="root",
                operation="execute_tool",
                tool_name="poll_job",
                name="poll_job",
                status=SpanStatus.OK,
            ),
            NormalizedSpan(
                trace_id="t-loops",
                span_id="poll2",
                parent_span_id="root",
                operation="execute_tool",
                tool_name="poll_job",
                name="poll_job",
                status=SpanStatus.OK,
            ),
            NormalizedSpan(
                trace_id="t-loops",
                span_id="poll3",
                parent_span_id="root",
                operation="execute_tool",
                tool_name="poll_job",
                name="poll_job",
                status=SpanStatus.OK,
            ),
            # Repeated failed chat spans
            NormalizedSpan(
                trace_id="t-loops",
                span_id="chat-err-1",
                parent_span_id="root",
                operation="chat",
                name="structured_output",
                model="gpt-4o-mini",
                input_tokens=50_000,
                output_tokens=10_000,
                status=SpanStatus.ERROR,
            ),
            NormalizedSpan(
                trace_id="t-loops",
                span_id="chat-err-2",
                parent_span_id="root",
                operation="chat",
                name="structured_output",
                model="gpt-4o-mini",
                input_tokens=50_000,
                output_tokens=10_000,
                status=SpanStatus.ERROR,
            ),
        ],
    )

    findings = detect_retry_loops(trace)
    assert len(findings) == 2

    poll_finding = next(f for f in findings if f.metadata.get("tool_name") == "poll_job")
    assert poll_finding.severity == Severity.LOW
    assert poll_finding.span_ids == ["poll1", "poll2", "poll3"]

    chat_finding = next(f for f in findings if f.metadata.get("operation") == "chat")
    assert chat_finding.severity == Severity.MEDIUM
    assert chat_finding.wasted_tokens == 60_000
    assert chat_finding.estimated_savings_usd > 0
