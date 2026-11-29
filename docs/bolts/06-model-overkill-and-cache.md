# Bolt 06: Model Overkill & Prompt-Cache Miss Detector

## Goal
Implement `src/skimp/detectors/model_overkill.py` using span metadata only to flag:
1. Short, low-output-token LLM spans running on expensive frontier models (`WasteCategory.MODEL_OVERKILL`), estimating savings by downgrading to a mini/flash-tier model from the same provider (or cheapest configured mini tier).
2. Repeated large-input LLM spans with `cached_tokens == 0` on models that support cached input discounts (`WasteCategory.PROMPT_CACHE_MISS`), estimating savings from prompt caching on repeated prefixes.

## Files to Create / Touch
- `src/skimp/detectors/model_overkill.py` — `detect_model_overkill(trace, *, config=None, daily_runs=1000) -> list[Finding]`.
- `tests/test_model_overkill.py` — Unit tests for frontier overkill, downgrade target selection, large-output spans (not flagged), cache-miss detection, active caching (not flagged), custom TOML mini models, and unpriced models.

## Acceptance Criteria
1. `route_support_intent` (`claude-opus-4-6`, 210 in / 14 out) in the sample trace is flagged as `MODEL_OVERKILL` with savings estimated against `claude-haiku-4-5` (or configured mini model).
2. Repeated large-input spans (`>= 1500` input tokens) with `cached_tokens == 0` are flagged as `PROMPT_CACHE_MISS`.
3. Large-output reasoning spans (`output_tokens > 100`) and traces with active `cached_tokens > 0` produce no false positives.
4. `uv run pytest` and `uv run ruff check .` pass with zero errors.
