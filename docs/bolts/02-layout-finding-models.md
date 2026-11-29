# Bolt 02: Complete `src/skimp/` Layout & Finding/Config Pydantic Models

## Gap Analysis vs. Bolt 01
Bolt 01 already implemented `pyproject.toml`, `src/skimp/__init__.py`, `NormalizedSpan`/`NormalizedTrace` in `src/skimp/models.py`, `src/skimp/parsers/otel.py`, and `skimp generate-sample` in `src/skimp/cli.py` (with the 3 required waste patterns).

The remaining gaps from `CONTEXT.md` and `bolts.md` (Line 3) are:
1. **Remaining `src/skimp/` package layout**:
   - `src/skimp/detectors/__init__.py`
   - `src/skimp/detectors/cost_estimator.py` (module stub / protocol interface)
   - `src/skimp/detectors/context_snowball.py` (module stub / protocol interface)
   - `src/skimp/detectors/retry_loops.py` (module stub / protocol interface)
   - `src/skimp/detectors/model_overkill.py` (module stub / protocol interface)
   - `src/skimp/report.py` (module stub / protocol interface)
2. **Missing Pydantic models in `src/skimp/models.py`** (`CONTEXT.md`: *"normalized spans & findings"*):
   - `Severity(str, Enum)`: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`
   - `WasteCategory(str, Enum)`: `CONTEXT_SNOWBALL`, `RETRY_LOOP`, `MODEL_OVERKILL`, `PROMPT_CACHE_MISS`
   - `ModelPricing(BaseModel)`: per-1M token rates (`input_per_1m`, `output_per_1m`, `cached_input_per_1m`, optional `tier: Literal["frontier", "standard", "mini"]`) for configurable current & future model IDs.
   - `SpanCost(BaseModel)`: `span_id`, `model`, `input_tokens`, `output_tokens`, `cached_tokens`, `cost_usd`, `pricing_found: bool`.
   - `Finding(BaseModel)`: `trace_id`, `category`, `severity`, `title`, `description`, `span_ids`, `wasted_tokens`, `estimated_savings_usd`, `monthly_savings_usd`, `recommendation`, `metadata`.
   - `TraceAnalysis(BaseModel)` (or `AnalysisReport`): `trace_id`, `total_spans`, `total_input_tokens`, `total_output_tokens`, `total_cached_tokens`, `total_cost_usd`, `daily_runs`, `projected_monthly_cost_usd`, `projected_monthly_savings_usd`, `span_costs`, `findings`.
3. **CLI & Packaging polish**:
   - Optional `analyze` command placeholder in `src/skimp/cli.py` (with `--html` and `--daily-runs`) returning a clean "not yet implemented" notice, OR deferred to Bolt 06.
   - `pyproject.toml` Ruff rule set (`select = ["E", "F", "I", "UP", "B"]`) and PyPI package metadata (`classifiers`, `keywords`).

## Files to Create / Touch
- `pyproject.toml` — Add PyPI classifiers/keywords and expanded Ruff lint rules.
- `src/skimp/models.py` — Add `Severity`, `WasteCategory`, `ModelPricing`, `SpanCost`, `Finding`, and `TraceAnalysis` Pydantic v2 models.
- `src/skimp/detectors/__init__.py` — Detector package exports/protocol.
- `src/skimp/detectors/cost_estimator.py` — Typed stub/interface for Bolt 03.
- `src/skimp/detectors/context_snowball.py` — Typed stub/interface for Bolt 04.
- `src/skimp/detectors/retry_loops.py` — Typed stub/interface for Bolt 04.
- `src/skimp/detectors/model_overkill.py` — Typed stub/interface for Bolt 05.
- `src/skimp/report.py` — Typed stub/interface for Bolt 06.
- `src/skimp/cli.py` — Optional `analyze` stub (if requested).
- `tests/test_models.py` — Unit tests validating `Finding`, `ModelPricing`, `SpanCost`, `TraceAnalysis` validation, defaults, and non-negative invariants.

## Edge Cases
- **Unknown / future models**: `SpanCost.pricing_found = False` with `cost_usd = 0.0` (instead of crashing) when a trace contains a custom/unconfigured model ID.
- **Zero or missing tokens**: `Finding.wasted_tokens >= 0` and `estimated_savings_usd >= 0.0` validation invariants; `TraceAnalysis` handles empty findings cleanly.
- **Stubs vs. detector logic**: Detector and report stubs must NOT implement heuristic logic early (preserving upcoming Bolts 03–06 scope), while providing clean typed signatures (`NotImplementedError` or empty-list placeholder? — to confirm).

## Acceptance Criteria
1. `src/skimp/` directory structure matches `CONTEXT.md` Section 3 completely.
2. `src/skimp/models.py` defines validated Pydantic v2 models for spans, findings, model pricing, and trace analysis results.
3. `uv run pytest` and `uv run ruff check .` pass with zero errors.
