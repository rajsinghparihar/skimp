"""Unit tests for model_overkill and prompt-cache miss detection."""

from __future__ import annotations

import pytest

from skimp.cli import build_sample_otlp_trace
from skimp.detectors.model_overkill import detect_model_overkill
from skimp.models import (
    ModelPricing,
    ModelTier,
    NormalizedSpan,
    NormalizedTrace,
    Severity,
    SkimpConfig,
    SpanStatus,
    WasteCategory,
)
from skimp.parsers.otel import parse_trace_payload


def test_sample_trace_triggers_model_overkill_and_cache_miss() -> None:
    trace = parse_trace_payload(build_sample_otlp_trace())[0]
    findings = detect_model_overkill(trace, daily_runs=1000)

    overkill = [f for f in findings if f.category == WasteCategory.MODEL_OVERKILL]
    cache_miss = [f for f in findings if f.category == WasteCategory.PROMPT_CACHE_MISS]

    assert len(overkill) == 1
    assert overkill[0].metadata["model"] == "claude-opus-4-6"
    assert overkill[0].metadata["recommended_model"] == "claude-haiku-4-5"
    assert overkill[0].estimated_savings_usd > 0
    assert overkill[0].severity == Severity.HIGH

    assert len(cache_miss) == 1
    assert cache_miss[0].metadata["model"] == "gpt-4o"
    assert cache_miss[0].metadata["span_count"] == 4  # turn_2..5 >= 1500 tokens
    assert cache_miss[0].estimated_savings_usd > 0


def test_model_overkill_ignores_long_generation_mini_models_and_errors() -> None:
    trace = NormalizedTrace(
        trace_id="t-clean",
        spans=[
            NormalizedSpan(
                trace_id="t-clean",
                span_id="long-gen",
                name="write_essay",
                operation="chat",
                model="claude-opus-4-6",
                input_tokens=800,
                output_tokens=600,
            ),
            NormalizedSpan(
                trace_id="t-clean",
                span_id="mini-router",
                name="route",
                operation="chat",
                model="gpt-4o-mini",
                input_tokens=200,
                output_tokens=10,
            ),
            NormalizedSpan(
                trace_id="t-clean",
                span_id="err-span",
                name="failed_call",
                operation="chat",
                model="gpt-5",
                input_tokens=200,
                output_tokens=5,
                status=SpanStatus.ERROR,
            ),
        ],
    )
    assert detect_model_overkill(trace) == []


def test_prompt_cache_miss_ignores_traces_with_active_caching_or_no_discount() -> None:
    cached_trace = NormalizedTrace(
        trace_id="t-cached",
        spans=[
            NormalizedSpan(
                trace_id="t-cached",
                span_id="s1",
                name="t1",
                model="gpt-4o",
                input_tokens=3000,
                cached_tokens=0,
            ),
            NormalizedSpan(
                trace_id="t-cached",
                span_id="s2",
                name="t2",
                model="gpt-4o",
                input_tokens=3200,
                cached_tokens=2400,
            ),
        ],
    )
    assert detect_model_overkill(cached_trace) == []

    no_cache_rate_trace = NormalizedTrace(
        trace_id="t-llama",
        spans=[
            NormalizedSpan(
                trace_id="t-llama",
                span_id="l1",
                name="t1",
                model="llama-3.3-70b",
                input_tokens=4000,
                cached_tokens=0,
            ),
            NormalizedSpan(
                trace_id="t-llama",
                span_id="l2",
                name="t2",
                model="llama-3.3-70b",
                input_tokens=4200,
                cached_tokens=0,
            ),
        ],
    )
    assert detect_model_overkill(no_cache_rate_trace) == []


def test_custom_toml_frontier_and_mini_models_supported() -> None:
    cfg = SkimpConfig(
        models={
            "future-frontier-x": ModelPricing(
                input_per_1m=20.0,
                output_per_1m=80.0,
                cached_input_per_1m=2.0,
                tier=ModelTier.FRONTIER,
                provider="acme",
            ),
            "future-mini-x": ModelPricing(
                input_per_1m=0.2,
                output_per_1m=0.8,
                tier=ModelTier.MINI,
                provider="acme",
            ),
        }
    )
    trace = NormalizedTrace(
        trace_id="t-custom",
        spans=[
            NormalizedSpan(
                trace_id="t-custom",
                span_id="c1",
                name="classify",
                operation="chat",
                model="future-frontier-x",
                input_tokens=2000,
                output_tokens=20,
            ),
            NormalizedSpan(
                trace_id="t-custom",
                span_id="c2",
                name="classify-2",
                operation="chat",
                model="future-frontier-x",
                input_tokens=2000,
                output_tokens=20,
            ),
        ],
    )

    findings = detect_model_overkill(trace, config=cfg, daily_runs=100)
    overkill = [f for f in findings if f.category == WasteCategory.MODEL_OVERKILL]
    cache_miss = [f for f in findings if f.category == WasteCategory.PROMPT_CACHE_MISS]

    assert len(overkill) == 2
    assert overkill[0].metadata["recommended_model"] == "future-mini-x"
    assert len(cache_miss) == 1
    assert cache_miss[0].monthly_savings_usd == pytest.approx(
        cache_miss[0].estimated_savings_usd * 100 * 30
    )
