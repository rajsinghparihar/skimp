"""Model overkill and prompt-cache miss detector."""

from __future__ import annotations

from skimp.detectors.cost_estimator import (
    DAYS_PER_MONTH,
    build_pricing_registry,
    estimate_span_cost,
    resolve_model_pricing,
)
from skimp.models import (
    Finding,
    ModelPricing,
    ModelTier,
    NormalizedSpan,
    NormalizedTrace,
    Severity,
    SkimpConfig,
    SpanStatus,
    WasteCategory,
)

MAX_OVERKILL_OUTPUT_TOKENS = 100
MAX_OVERKILL_INPUT_TOKENS = 4000
MIN_CACHE_MISS_INPUT_TOKENS = 1500
MIN_CACHE_MISS_SPANS = 2
CACHEABLE_PREFIX_RATIO = 0.8

_PREFERRED_MINI_BY_PROVIDER: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-4-5",
    "google": "gemini-2.5-flash",
}


def _select_mini_replacement(
    source_span: NormalizedSpan,
    source_pricing: ModelPricing,
    registry: dict[str, ModelPricing],
) -> tuple[str, ModelPricing] | None:
    """Pick a mini/flash replacement model, preferring the same provider."""
    provider = (source_span.provider or source_pricing.provider or "").strip().lower()
    preferred = _PREFERRED_MINI_BY_PROVIDER.get(provider)
    if preferred and preferred in registry:
        return preferred, registry[preferred]

    same_provider_minis = [
        (model_id, pricing)
        for model_id, pricing in registry.items()
        if pricing.tier == ModelTier.MINI and (pricing.provider or "").lower() == provider
    ]
    if same_provider_minis:
        return min(
            same_provider_minis,
            key=lambda item: item[1].input_per_1m + item[1].output_per_1m,
        )

    all_minis = [
        (model_id, pricing)
        for model_id, pricing in registry.items()
        if pricing.tier == ModelTier.MINI
    ]
    if not all_minis:
        return None
    return min(all_minis, key=lambda item: item[1].input_per_1m + item[1].output_per_1m)


def _detect_frontier_overkill(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None,
    daily_runs: int,
    registry: dict[str, ModelPricing],
) -> list[Finding]:
    findings: list[Finding] = []

    for span in trace.spans:
        if span.status == SpanStatus.ERROR or not span.model:
            continue
        if span.output_tokens <= 0 or span.output_tokens > MAX_OVERKILL_OUTPUT_TOKENS:
            continue
        if span.input_tokens > MAX_OVERKILL_INPUT_TOKENS:
            continue

        pricing = resolve_model_pricing(span.model, config=config, registry=registry)
        if pricing is None or pricing.tier != ModelTier.FRONTIER:
            continue

        replacement = _select_mini_replacement(span, pricing, registry)
        if replacement is None:
            continue
        target_model, _target_pricing = replacement

        actual_cost = estimate_span_cost(span, config=config, registry=registry).cost_usd
        downgrade_span = span.model_copy(update={"model": target_model})
        downgrade_cost = estimate_span_cost(
            downgrade_span,
            config=config,
            registry=registry,
        ).cost_usd
        savings_usd = max(0.0, actual_cost - downgrade_cost)
        if savings_usd <= 0.0:
            continue

        monthly_savings = savings_usd * daily_runs * DAYS_PER_MONTH
        savings_ratio = (savings_usd / actual_cost) if actual_cost > 0 else 0.0
        severity = (
            Severity.HIGH
            if (monthly_savings >= 100.0 or savings_ratio >= 0.85)
            else Severity.MEDIUM
        )

        findings.append(
            Finding(
                trace_id=trace.trace_id,
                category=WasteCategory.MODEL_OVERKILL,
                severity=severity,
                title=f"Frontier model overkill on '{span.name}' ({span.model})",
                description=(
                    f"Span '{span.name}' generated only {span.output_tokens} output tokens "
                    f"({span.input_tokens:,} input) using frontier model '{span.model}'. "
                    f"Switching to '{target_model}' cuts cost by {savings_ratio * 100:.0f}%."
                ),
                span_ids=[span.span_id],
                wasted_tokens=0,
                estimated_savings_usd=savings_usd,
                monthly_savings_usd=monthly_savings,
                recommendation=(
                    f"Route short classification/extraction step '{span.name}' to "
                    f"'{target_model}' instead of '{span.model}'."
                ),
                metadata={
                    "model": span.model,
                    "recommended_model": target_model,
                    "input_tokens": span.input_tokens,
                    "output_tokens": span.output_tokens,
                    "savings_ratio": round(savings_ratio, 3),
                },
            )
        )

    return findings


def _detect_prompt_cache_misses(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None,
    daily_runs: int,
    registry: dict[str, ModelPricing],
) -> list[Finding]:
    """Flag repeated large-input spans on cache-capable models with zero cached tokens."""
    spans_by_model: dict[str, list[NormalizedSpan]] = {}
    for span in trace.spans:
        if not span.model or span.input_tokens < MIN_CACHE_MISS_INPUT_TOKENS:
            continue
        spans_by_model.setdefault(span.model, []).append(span)

    findings: list[Finding] = []
    for model_name, model_spans in spans_by_model.items():
        if len(model_spans) < MIN_CACHE_MISS_SPANS:
            continue
        # If any large span already shows cache hits, prompt caching is active.
        if any(s.cached_tokens > 0 for s in model_spans):
            continue

        pricing = resolve_model_pricing(model_name, config=config, registry=registry)
        if pricing is None or pricing.cached_input_per_1m is None:
            continue
        discount_per_1m = pricing.input_per_1m - pricing.cached_input_per_1m
        if discount_per_1m <= 0.0:
            continue

        # First call warms the cache; subsequent calls could reuse the shared prefix.
        first_input = model_spans[0].input_tokens
        cacheable_tokens = sum(
            int(min(first_input, span.input_tokens) * CACHEABLE_PREFIX_RATIO)
            for span in model_spans[1:]
        )
        if cacheable_tokens <= 0:
            continue

        savings_usd = (cacheable_tokens / 1_000_000.0) * discount_per_1m
        monthly_savings = savings_usd * daily_runs * DAYS_PER_MONTH
        severity = Severity.HIGH if monthly_savings >= 100.0 else Severity.MEDIUM

        findings.append(
            Finding(
                trace_id=trace.trace_id,
                category=WasteCategory.PROMPT_CACHE_MISS,
                severity=severity,
                title=f"Broken prompt caching across {len(model_spans)} '{model_name}' spans",
                description=(
                    f"{len(model_spans)} spans on '{model_name}' sent "
                    f">={MIN_CACHE_MISS_INPUT_TOKENS:,} input tokens each with 0 cached tokens "
                    f"(~{cacheable_tokens:,} cacheable prefix tokens)."
                ),
                span_ids=[s.span_id for s in model_spans],
                wasted_tokens=0,
                estimated_savings_usd=savings_usd,
                monthly_savings_usd=monthly_savings,
                recommendation=(
                    f"Keep static system instructions and tool definitions at the start of "
                    f"'{model_name}' prompts and enable provider prompt caching."
                ),
                metadata={
                    "model": model_name,
                    "span_count": len(model_spans),
                    "cacheable_tokens": cacheable_tokens,
                },
            )
        )

    return findings


def detect_model_overkill(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> list[Finding]:
    """Flag short frontier-model spans and missed prompt-cache opportunities."""
    registry = build_pricing_registry(config)
    overkill_findings = _detect_frontier_overkill(
        trace,
        config=config,
        daily_runs=daily_runs,
        registry=registry,
    )
    cache_findings = _detect_prompt_cache_misses(
        trace,
        config=config,
        daily_runs=daily_runs,
        registry=registry,
    )
    return [*overkill_findings, *cache_findings]
