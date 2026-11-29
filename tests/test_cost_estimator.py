"""Unit tests for model pricing registry and cost estimator."""

from __future__ import annotations

import pytest

from skimp.detectors.cost_estimator import (
    DEFAULT_MODEL_PRICING,
    estimate_span_cost,
    estimate_trace_cost,
    normalize_model_id,
    project_monthly_cost,
    resolve_model_pricing,
)
from skimp.models import (
    ModelPricing,
    ModelTier,
    NormalizedSpan,
    NormalizedTrace,
    SkimpConfig,
)


def test_registry_covers_major_providers_and_open_models() -> None:
    for model_id in (
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-5",
        "claude-opus-4-6",
        "claude-sonnet-4-6",
        "claude-haiku-4-5",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "deepseek-chat",
        "llama-3.3-70b",
    ):
        assert model_id in DEFAULT_MODEL_PRICING


def test_model_resolution_strips_prefixes_and_matches_dated_snapshots() -> None:
    assert normalize_model_id("openai/GPT-4o") == "gpt-4o"
    assert (
        normalize_model_id("bedrock/anthropic.claude-3-5-sonnet-20241022-v2:0")
        == "claude-3-5-sonnet-20241022-v2:0"
    )
    assert normalize_model_id("models/gemini-2.5-flash") == "gemini-2.5-flash"

    assert resolve_model_pricing("gpt-4o-2024-11-20") == DEFAULT_MODEL_PRICING["gpt-4o"]
    # Boundary prefix matching must not shadow gpt-4o-mini with gpt-4o
    assert resolve_model_pricing("gpt-4o-mini-2024-07-18") == DEFAULT_MODEL_PRICING["gpt-4o-mini"]
    assert (
        resolve_model_pricing("bedrock/anthropic.claude-3-5-sonnet-20241022-v2:0")
        == DEFAULT_MODEL_PRICING["claude-3-5-sonnet"]
    )
    assert resolve_model_pricing("my-custom-fork-gpt-4o") is None
    assert resolve_model_pricing("future-model-2030") is None


def test_user_config_overrides_builtin_and_supports_future_models() -> None:
    config = SkimpConfig(
        models={
            "gpt-4o": ModelPricing(input_per_1m=1.0, output_per_1m=4.0, cached_input_per_1m=0.25),
            "future-model-2030": ModelPricing(
                input_per_1m=0.5,
                output_per_1m=2.0,
                cached_input_per_1m=0.1,
                tier=ModelTier.MINI,
            ),
        }
    )

    assert resolve_model_pricing("gpt-4o", config=config).input_per_1m == 1.0  # type: ignore[union-attr]
    future = resolve_model_pricing("openai/future-model-2030-alpha", config=config)
    assert future is not None
    assert future.output_per_1m == 2.0


def test_estimate_span_cost_with_inclusive_and_additive_cached_tokens() -> None:
    # Standard OTel inclusive input_tokens: 1_000_000 total (600_000 uncached + 400_000 cached)
    inclusive_span = NormalizedSpan(
        trace_id="t1",
        span_id="s1",
        name="chat",
        model="gpt-4o",  # $2.50/1M in, $1.25/1M cached, $10.00/1M out
        input_tokens=1_000_000,
        cached_tokens=400_000,
        output_tokens=500_000,
    )
    sc_inclusive = estimate_span_cost(inclusive_span)
    assert sc_inclusive.pricing_found is True
    # 0.6 * 2.50 + 0.4 * 1.25 + 0.5 * 10.00 = 1.50 + 0.50 + 5.00 = 7.00
    assert sc_inclusive.cost_usd == pytest.approx(7.0)

    # Additive reporting where cached_tokens > input_tokens (no negative uncached clamping bug)
    additive_span = NormalizedSpan(
        trace_id="t1",
        span_id="s2",
        name="chat-anthropic",
        model="claude-sonnet-4-6",  # $3.00/1M in, $0.30/1M cached, $15.00/1M out
        input_tokens=100_000,
        cached_tokens=500_000,
        output_tokens=100_000,
    )
    sc_additive = estimate_span_cost(additive_span)
    # 0.1 * 3.00 + 0.5 * 0.30 + 0.1 * 15.00 = 0.30 + 0.15 + 1.50 = 1.95
    assert sc_additive.cost_usd == pytest.approx(1.95)


def test_estimate_span_cost_falls_back_when_cached_price_unset() -> None:
    span = NormalizedSpan(
        trace_id="t1",
        span_id="s1",
        name="llama",
        model="llama-3.1-8b",  # cached_input_per_1m is None -> uses $0.05/1M
        input_tokens=1_000_000,
        cached_tokens=500_000,
        output_tokens=1_000_000,
    )
    sc = estimate_span_cost(span)
    assert sc.cost_usd == pytest.approx(0.05 + 0.08)


def test_estimate_trace_cost_and_monthly_projection() -> None:
    trace = NormalizedTrace(
        trace_id="t-trace",
        spans=[
            NormalizedSpan(
                trace_id="t-trace", span_id="root", name="agent", operation="invoke_agent"
            ),
            NormalizedSpan(
                trace_id="t-trace",
                span_id="llm1",
                name="router",
                model="gpt-4o-mini",  # $0.15/1M in, $0.60/1M out
                input_tokens=100_000,
                output_tokens=50_000,
            ),
            NormalizedSpan(
                trace_id="t-trace",
                span_id="llm2",
                name="unknown-llm",
                model="unconfigured-future-llm",
                input_tokens=10_000,
                output_tokens=2_000,
            ),
        ],
    )

    span_costs, total_cost = estimate_trace_cost(trace, daily_runs=1000)
    assert len(span_costs) == 3
    assert span_costs[0].pricing_found is False
    assert span_costs[0].cost_usd == 0.0
    assert span_costs[1].pricing_found is True
    # 0.1 * 0.15 + 0.05 * 0.60 = 0.015 + 0.030 = 0.045
    assert span_costs[1].cost_usd == pytest.approx(0.045)
    assert span_costs[2].pricing_found is False
    assert span_costs[2].cost_usd == 0.0
    assert total_cost == pytest.approx(0.045)

    assert project_monthly_cost(total_cost, daily_runs=1000) == pytest.approx(1350.0)
    assert project_monthly_cost(total_cost, daily_runs=200) == pytest.approx(270.0)

    with pytest.raises(ValueError):
        project_monthly_cost(total_cost, daily_runs=0)
