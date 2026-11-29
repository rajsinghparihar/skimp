# Bolt 03: OTel Span Tree & Dialect Hardening (`parsers/otel.py`)

## Gap Analysis vs. Bolt 01 & 02
`src/skimp/parsers/otel.py` and `tests/test_otel_parser.py` already cover OTLP JSON, flat OTel/SDK exports, NDJSON, MLflow exports, privacy stripping, and basic malformed spans. Looking at `bolts.md` Line 5 (*"parse standard OTel JSON traces into our normalized Pydantic span tree"*), the remaining targeted enhancements are:

1. **Pydantic Span Tree (`src/skimp/models.py`)**:
   - Add `SpanNode(BaseModel)` (`span: NormalizedSpan`, `children: list[SpanNode] = Field(default_factory=list)`).
   - Add `NormalizedTrace.to_tree() -> list[SpanNode]` to materialize the parent-child span hierarchy while safely treating orphan spans as roots and guarding against cycles (`A -> A` or `A -> B -> A`).
2. **Chronological Ordering & OTLP Resource Fallback (`src/skimp/parsers/otel.py`)**:
   - Stably sort spans within each `NormalizedTrace` by `start_time_ns` (when present) so async/batch-exported child spans appear in execution order for downstream detectors (`context_snowball`, `retry_loops`).
   - Extract OTLP `resource.attributes` (e.g., `service.name`, fallback `gen_ai.provider.name` / `gen_ai.system`) so resource-level provider/service metadata isn't lost.
3. **Additional Dialect & Malformed Span Coverage**:
   - Support older OpenLLMetry `llm.request.type` (`"chat"`, `"completion"`) as an operation fallback and `gen_ai.usage.cache_creation.input_tokens` / `mlflow.chat.tokenUsage.cached_tokens`.
   - Handle `SpanNode` / cycle / self-parenting / out-of-order span tree tests and additional malformed span cases (e.g., non-dict items in `spans`, duplicate `span_id`s, negative duration `end_time_ns < start_time_ns`).

## Files to Touch
- `src/skimp/models.py` — Add `SpanNode` and `NormalizedTrace.to_tree()`.
- `src/skimp/parsers/otel.py` — Chronological span sorting, OTLP `resource.attributes` fallback, and extra OpenLLMetry/MLflow attribute aliases.
- `tests/test_otel_parser.py` — Tests for `to_tree()`, cycle protection, out-of-order spans, resource attributes fallback, OpenLLMetry `llm.request.type`, and additional malformed span cases.

## Acceptance Criteria
1. `NormalizedTrace.to_tree()` returns a validated `list[SpanNode]` tree without recursion failures on cyclic or orphaned spans.
2. Spans exported out of order in OTLP/MLflow are ordered chronologically by `start_time_ns`.
3. `uv run pytest` and `uv run ruff check .` pass with zero errors.
