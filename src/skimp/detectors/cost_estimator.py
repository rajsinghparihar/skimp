"""Model pricing registry and per-span/monthly cost estimator."""

from __future__ import annotations

from skimp.models import (
    ModelPricing,
    ModelTier,
    NormalizedSpan,
    NormalizedTrace,
    SkimpConfig,
    SpanCost,
)

DAYS_PER_MONTH = 30

# Reference USD pricing per 1M tokens. Users can override or add any current/future
# model ID via `skimp.toml`, `[tool.skimp]` in `pyproject.toml`, or `--config`.
DEFAULT_MODEL_PRICING: dict[str, ModelPricing] = {
    # OpenAI
    "gpt-5": ModelPricing(
        input_per_1m=1.25,
        output_per_1m=10.00,
        cached_input_per_1m=0.125,
        tier=ModelTier.FRONTIER,
        provider="openai",
    ),
    "gpt-5-mini": ModelPricing(
        input_per_1m=0.25,
        output_per_1m=2.00,
        cached_input_per_1m=0.025,
        tier=ModelTier.MINI,
        provider="openai",
    ),
    "gpt-5-nano": ModelPricing(
        input_per_1m=0.05,
        output_per_1m=0.40,
        cached_input_per_1m=0.005,
        tier=ModelTier.MINI,
        provider="openai",
    ),
    "gpt-4.1": ModelPricing(
        input_per_1m=2.00,
        output_per_1m=8.00,
        cached_input_per_1m=0.50,
        tier=ModelTier.STANDARD,
        provider="openai",
    ),
    "gpt-4.1-mini": ModelPricing(
        input_per_1m=0.40,
        output_per_1m=1.60,
        cached_input_per_1m=0.10,
        tier=ModelTier.MINI,
        provider="openai",
    ),
    "gpt-4.1-nano": ModelPricing(
        input_per_1m=0.10,
        output_per_1m=0.40,
        cached_input_per_1m=0.025,
        tier=ModelTier.MINI,
        provider="openai",
    ),
    "gpt-4o": ModelPricing(
        input_per_1m=2.50,
        output_per_1m=10.00,
        cached_input_per_1m=1.25,
        tier=ModelTier.FRONTIER,
        provider="openai",
    ),
    "gpt-4o-mini": ModelPricing(
        input_per_1m=0.15,
        output_per_1m=0.60,
        cached_input_per_1m=0.075,
        tier=ModelTier.MINI,
        provider="openai",
    ),
    "o3": ModelPricing(
        input_per_1m=2.00,
        output_per_1m=8.00,
        cached_input_per_1m=0.50,
        tier=ModelTier.FRONTIER,
        provider="openai",
    ),
    "o4-mini": ModelPricing(
        input_per_1m=1.10,
        output_per_1m=4.40,
        cached_input_per_1m=0.275,
        tier=ModelTier.MINI,
        provider="openai",
    ),
    "o3-mini": ModelPricing(
        input_per_1m=1.10,
        output_per_1m=4.40,
        cached_input_per_1m=0.55,
        tier=ModelTier.MINI,
        provider="openai",
    ),
    "o1": ModelPricing(
        input_per_1m=15.00,
        output_per_1m=60.00,
        cached_input_per_1m=7.50,
        tier=ModelTier.FRONTIER,
        provider="openai",
    ),
    # Anthropic
    "claude-opus-4-6": ModelPricing(
        input_per_1m=15.00,
        output_per_1m=75.00,
        cached_input_per_1m=1.50,
        tier=ModelTier.FRONTIER,
        provider="anthropic",
    ),
    "claude-opus-4-5": ModelPricing(
        input_per_1m=15.00,
        output_per_1m=75.00,
        cached_input_per_1m=1.50,
        tier=ModelTier.FRONTIER,
        provider="anthropic",
    ),
    "claude-sonnet-4-6": ModelPricing(
        input_per_1m=3.00,
        output_per_1m=15.00,
        cached_input_per_1m=0.30,
        tier=ModelTier.STANDARD,
        provider="anthropic",
    ),
    "claude-sonnet-4-5": ModelPricing(
        input_per_1m=3.00,
        output_per_1m=15.00,
        cached_input_per_1m=0.30,
        tier=ModelTier.STANDARD,
        provider="anthropic",
    ),
    "claude-haiku-4-5": ModelPricing(
        input_per_1m=0.80,
        output_per_1m=4.00,
        cached_input_per_1m=0.08,
        tier=ModelTier.MINI,
        provider="anthropic",
    ),
    "claude-3-7-sonnet": ModelPricing(
        input_per_1m=3.00,
        output_per_1m=15.00,
        cached_input_per_1m=0.30,
        tier=ModelTier.STANDARD,
        provider="anthropic",
    ),
    "claude-3-5-sonnet": ModelPricing(
        input_per_1m=3.00,
        output_per_1m=15.00,
        cached_input_per_1m=0.30,
        tier=ModelTier.STANDARD,
        provider="anthropic",
    ),
    "claude-3-5-haiku": ModelPricing(
        input_per_1m=0.80,
        output_per_1m=4.00,
        cached_input_per_1m=0.08,
        tier=ModelTier.MINI,
        provider="anthropic",
    ),
    "claude-3-opus": ModelPricing(
        input_per_1m=15.00,
        output_per_1m=75.00,
        cached_input_per_1m=1.50,
        tier=ModelTier.FRONTIER,
        provider="anthropic",
    ),
    # Google Gemini
    "gemini-2.5-pro": ModelPricing(
        input_per_1m=1.25,
        output_per_1m=10.00,
        cached_input_per_1m=0.3125,
        tier=ModelTier.FRONTIER,
        provider="google",
    ),
    "gemini-2.5-flash": ModelPricing(
        input_per_1m=0.30,
        output_per_1m=2.50,
        cached_input_per_1m=0.075,
        tier=ModelTier.MINI,
        provider="google",
    ),
    "gemini-2.5-flash-lite": ModelPricing(
        input_per_1m=0.10,
        output_per_1m=0.40,
        cached_input_per_1m=0.025,
        tier=ModelTier.MINI,
        provider="google",
    ),
    "gemini-2.0-flash": ModelPricing(
        input_per_1m=0.10,
        output_per_1m=0.40,
        cached_input_per_1m=0.025,
        tier=ModelTier.MINI,
        provider="google",
    ),
    "gemini-1.5-pro": ModelPricing(
        input_per_1m=1.25,
        output_per_1m=5.00,
        cached_input_per_1m=0.3125,
        tier=ModelTier.STANDARD,
        provider="google",
    ),
    "gemini-1.5-flash": ModelPricing(
        input_per_1m=0.075,
        output_per_1m=0.30,
        cached_input_per_1m=0.01875,
        tier=ModelTier.MINI,
        provider="google",
    ),
    # Common open / third-party models
    "deepseek-chat": ModelPricing(
        input_per_1m=0.27,
        output_per_1m=1.10,
        cached_input_per_1m=0.07,
        tier=ModelTier.OPEN,
        provider="deepseek",
    ),
    "deepseek-reasoner": ModelPricing(
        input_per_1m=0.55,
        output_per_1m=2.19,
        cached_input_per_1m=0.14,
        tier=ModelTier.OPEN,
        provider="deepseek",
    ),
    "llama-3.3-70b": ModelPricing(
        input_per_1m=0.59,
        output_per_1m=0.79,
        tier=ModelTier.OPEN,
        provider="meta",
    ),
    "llama-3.1-405b": ModelPricing(
        input_per_1m=2.00,
        output_per_1m=2.00,
        tier=ModelTier.OPEN,
        provider="meta",
    ),
    "llama-3.1-8b": ModelPricing(
        input_per_1m=0.05,
        output_per_1m=0.08,
        tier=ModelTier.OPEN,
        provider="meta",
    ),
    "qwen-2.5-72b": ModelPricing(
        input_per_1m=0.35,
        output_per_1m=0.40,
        tier=ModelTier.OPEN,
        provider="qwen",
    ),
    "mistral-large": ModelPricing(
        input_per_1m=2.00,
        output_per_1m=6.00,
        tier=ModelTier.OPEN,
        provider="mistral",
    ),
}

_PROVIDER_SLASH_PREFIXES = (
    "openai/",
    "anthropic/",
    "google/",
    "gemini/",
    "models/",
    "vertex_ai/",
    "bedrock/",
    "azure/",
    "openrouter/",
    "together_ai/",
    "fireworks_ai/",
    "groq/",
    "deepseek/",
    "meta-llama/",
    "mistralai/",
    "qwen/",
)

_CLOUD_DOT_PREFIXES = (
    "anthropic.",
    "meta.",
    "amazon.",
    "mistral.",
    "cohere.",
)

_BOUNDARY_CHARS = frozenset({"-", ".", ":", "@"})


def build_pricing_registry(config: SkimpConfig | None = None) -> dict[str, ModelPricing]:
    """Merge built-in pricing defaults with user-configured model rates."""
    registry = dict(DEFAULT_MODEL_PRICING)
    if config and config.models:
        for model_id, pricing in config.models.items():
            cleaned = model_id.strip().lower()
            if cleaned:
                registry[cleaned] = pricing
    return registry


def normalize_model_id(model: str) -> str:
    """Trim, lowercase, and strip provider prefixes from a raw model identifier."""
    normalized = model.strip().lower()
    changed = True
    while changed:
        changed = False
        for prefix in _PROVIDER_SLASH_PREFIXES:
            if normalized.startswith(prefix):
                normalized = normalized[len(prefix) :]
                changed = True
                break
        for dot_prefix in _CLOUD_DOT_PREFIXES:
            if normalized.startswith(dot_prefix):
                normalized = normalized[len(dot_prefix) :]
                changed = True
                break
    return normalized


def resolve_model_pricing(
    model: str | None,
    *,
    config: SkimpConfig | None = None,
    registry: dict[str, ModelPricing] | None = None,
) -> ModelPricing | None:
    """Resolve pricing for a model ID using exact, normalized, and boundary-prefix matching."""
    if not model or not model.strip():
        return None

    active_registry = registry if registry is not None else build_pricing_registry(config)
    raw_lower = model.strip().lower()
    if raw_lower in active_registry:
        return active_registry[raw_lower]

    normalized = normalize_model_id(model)
    if normalized in active_registry:
        return active_registry[normalized]

    # Longest boundary-aware prefix match handles dated snapshots (e.g. gpt-4o-2024-11-20)
    # without shadowing distinct variants like gpt-4o-mini.
    for candidate_key in sorted(active_registry, key=len, reverse=True):
        if len(normalized) > len(candidate_key) and normalized.startswith(candidate_key):
            if normalized[len(candidate_key)] in _BOUNDARY_CHARS:
                return active_registry[candidate_key]

    return None


def estimate_span_cost(
    span: NormalizedSpan,
    *,
    config: SkimpConfig | None = None,
    registry: dict[str, ModelPricing] | None = None,
) -> SpanCost:
    """Compute USD cost for a single span based on its model and token counts.

    Standard OTel `input_tokens` includes `cached_tokens`, so uncached input tokens
    are computed as `input_tokens - cached_tokens`. If a span reports
    `cached_tokens > input_tokens` (e.g., additive cache-read reporting),
    `input_tokens` is treated as uncached tokens directly to avoid negative counts.
    """
    pricing = resolve_model_pricing(span.model, config=config, registry=registry)
    if pricing is None:
        return SpanCost(
            span_id=span.span_id,
            model=span.model,
            input_tokens=span.input_tokens,
            output_tokens=span.output_tokens,
            cached_tokens=span.cached_tokens,
            cost_usd=0.0,
            pricing_found=False,
        )

    if span.cached_tokens > span.input_tokens:
        uncached_input_tokens = span.input_tokens
        cached_input_tokens = span.cached_tokens
    else:
        uncached_input_tokens = span.input_tokens - span.cached_tokens
        cached_input_tokens = span.cached_tokens

    cached_rate = (
        pricing.cached_input_per_1m
        if pricing.cached_input_per_1m is not None
        else pricing.input_per_1m
    )

    cost_usd = (
        (uncached_input_tokens / 1_000_000.0) * pricing.input_per_1m
        + (cached_input_tokens / 1_000_000.0) * cached_rate
        + (span.output_tokens / 1_000_000.0) * pricing.output_per_1m
    )

    return SpanCost(
        span_id=span.span_id,
        model=span.model,
        input_tokens=span.input_tokens,
        output_tokens=span.output_tokens,
        cached_tokens=span.cached_tokens,
        cost_usd=cost_usd,
        pricing_found=True,
    )


def estimate_trace_cost(
    trace: NormalizedTrace,
    *,
    config: SkimpConfig | None = None,
    daily_runs: int = 1000,
) -> tuple[list[SpanCost], float]:
    """Compute per-span and total trace USD cost."""
    _ = daily_runs  # Reserved for caller convenience / uniform detector signature
    registry = build_pricing_registry(config)
    span_costs = [estimate_span_cost(span, registry=registry) for span in trace.spans]
    total_cost = sum(sc.cost_usd for sc in span_costs)
    return span_costs, total_cost


def project_monthly_cost(
    trace_cost_usd: float,
    *,
    daily_runs: int = 1000,
    days_per_month: int = DAYS_PER_MONTH,
) -> float:
    """Project 30-day monthly spend from a single trace cost and daily run count."""
    if daily_runs < 1:
        raise ValueError("daily_runs must be at least 1.")
    if days_per_month < 1:
        raise ValueError("days_per_month must be at least 1.")
    return max(0.0, trace_cost_usd) * daily_runs * days_per_month
