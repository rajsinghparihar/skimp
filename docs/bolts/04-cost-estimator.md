# Bolt 04: Model Pricing Registry & Cost Estimator (`cost_estimator.py`)

## Goal
Implement `src/skimp/detectors/cost_estimator.py` with a maintainable, TOML-extensible model pricing registry (OpenAI, Anthropic, Gemini, and common open models per 1M input/output/cached tokens), compute exact per-span and total trace USD costs, project monthly spend via `--daily-runs` (default `1000`), and wire cost estimation into `skimp analyze`.

## Files to Create / Touch
- `src/skimp/detectors/cost_estimator.py` — Built-in `DEFAULT_MODEL_PRICING` registry, model ID normalizer/matcher (exact, provider-prefix-stripped, longest-prefix version match), `resolve_model_pricing()`, `estimate_span_cost()`, `estimate_trace_cost()`, and `project_monthly_cost()`.
- `src/skimp/models.py` — Add optional `days_per_month: int = 30` (if configured) or helper fields on `SkimpConfig` / `TraceAnalysis` if needed.
- `src/skimp/cli.py` — Wire `skimp analyze <trace_file> --daily-runs 1000 [--config PATH]` to parse traces, load `SkimpConfig`, run `estimate_trace_cost()`, and print a concise Rich table of per-span cost, total trace cost, unknown-model warnings, and projected monthly spend (while leaving full detector findings & HTML export for Bolts 05–06).
- `tests/test_cost_estimator.py` — Unit tests for pricing resolution (exact, provider-prefixed, dated snapshots, user TOML overrides, unknown future models), cached token math, monthly projection, and CLI `--daily-runs` / `--config` verification.

## Pricing Registry & Matching Design
1. **Built-in Registry (`DEFAULT_MODEL_PRICING`)**:
   - **OpenAI**: `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-4.1`, `gpt-4.1-mini`, `gpt-4.1-nano`, `gpt-4o`, `gpt-4o-mini`, `o3`, `o3-mini`, `o4-mini`, `o1`.
   - **Anthropic**: `claude-opus-4-6`, `claude-sonnet-4-6`, `claude-haiku-4-5`, `claude-opus-4-5`, `claude-sonnet-4-5`, `claude-3-7-sonnet`, `claude-3-5-sonnet`, `claude-3-5-haiku`, `claude-3-opus`.
   - **Gemini**: `gemini-2.5-pro`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-2.0-flash`, `gemini-1.5-pro`, `gemini-1.5-flash`.
   - **Open / DeepSeek / Llama / Qwen / Mistral**: `deepseek-chat`, `deepseek-reasoner`, `llama-3.3-70b`, `llama-3.1-405b`, `llama-3.1-8b`, `qwen-2.5-72b`, `mistral-large`.
2. **User Config Overrides (`SkimpConfig`)**:
   - `SkimpConfig.discover()` + optional `--config <toml_path>` merge user-defined `[models."<model-id>"]` entries on top of `DEFAULT_MODEL_PRICING`, supporting any current or future model ID.
3. **Model Resolution Order**:
   - Normalize (trim, lowercase, strip provider prefixes such as `openai/`, `anthropic/`, `google/`, `vertex_ai/`, `bedrock/`, `azure/`).
   - Check exact match in merged registry (user overrides first).
   - Check longest matching model prefix on token boundaries (`-`, `.`, `@`, `:`) so dated IDs like `gpt-4o-2024-11-20` resolve to `gpt-4o` without colliding with `gpt-4o-mini`.
   - Return `None` (`pricing_found=False`, `cost_usd=0.0`) for unknown models instead of crashing.

## Edge Cases
- **Cached token accounting**: OTel `input_tokens` typically includes `cached_tokens` (OpenAI/Gemini), whereas Anthropic APIs sometimes emit `input_tokens` as non-cached and `cache_read_input_tokens` separately (meaning `cached_tokens > input_tokens` can occur). Need to confirm clamping/provider rule.
- **Zero/missing model on non-LLM spans**: `execute_tool` or `retrieval` spans with `model=None` and `0` tokens should compute `$0.00` cleanly without flagging missing pricing.
- **Unpriced LLM spans**: Spans with `model != None` (or `tokens > 0`) whose model isn't in built-in or user config return `pricing_found=False` and `cost_usd=0.0`, surfaced cleanly to the user so they can add it to `skimp.toml`.
- **Precision**: Keep internal USD calculations in full `float` precision and format display cleanly (e.g. `$0.0042` for small per-trace costs, `$126.00` for monthly burn).

## Acceptance Criteria
1. `estimate_trace_cost()` computes accurate per-span `SpanCost`, total trace cost, and `projected_monthly_cost_usd` (`total_cost_usd * daily_runs * 30`).
2. Custom model pricing in `skimp.toml` / `pyproject.toml` / `--config` overrides built-in rates and prices arbitrary future model IDs.
3. `uv run skimp analyze <trace_file> --daily-runs 1000` prints per-span costs, total trace cost, and projected monthly spend.
4. `uv run pytest` and `uv run ruff check .` pass with zero errors.
