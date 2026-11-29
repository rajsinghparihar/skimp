# Bolt 01: Project Scaffold, OTel/MLflow Parser & `generate-sample`

## Goal
Bootstrap the `skimp` Python 3.11+ package (`pyproject.toml` + `src/skimp/` layout), define privacy-first Pydantic v2 models for normalized spans, implement the OTel JSON & MLflow trace parser/normalizer, and implement the `skimp generate-sample` CLI command.

## Files to Create / Touch
- `pyproject.toml` — `uv`-managed package config (`requires-python = ">=3.11"`), dependencies (`typer`, `rich`, `pydantic>=2.0`), dev dependencies (`pytest`), entry point `skimp = "skimp.cli:app"`.
- `src/skimp/__init__.py` — Package version and public exports.
- `src/skimp/models.py` — Pydantic v2 models (`SpanStatus`, `NormalizedSpan`, `NormalizedTrace`, `TraceParseError`).
- `src/skimp/parsers/__init__.py` — Parser exports.
- `src/skimp/parsers/otel.py` — OTel JSON & MLflow trace parser + attribute/dialect normalizer.
- `src/skimp/cli.py` — Typer CLI app with `generate-sample` command (and optional `analyze` placeholder).
- `src/skimp/detectors/__init__.py` & `src/skimp/report.py` — Package/module stubs matching `CONTEXT.md` layout (optional, pending confirmation).
- `tests/test_otel_parser.py` — Unit tests for OTLP JSON, flat OTel spans, MLflow trace exports, dialect fallbacks, privacy filtering, and malformed inputs.
- `tests/test_cli_sample.py` — CLI tests for `generate-sample` and round-trip parsing verification.

## Data Structures (`src/skimp/models.py`)
- `SpanStatus(str, Enum)`: `OK`, `ERROR`, `UNSET`.
- `NormalizedSpan(BaseModel)`:
  - Identifiers & hierarchy: `trace_id: str`, `span_id: str`, `parent_span_id: str | None = None`, `name: str`
  - Timing & status: `start_time_ns: int | None = None`, `end_time_ns: int | None = None`, `duration_ms: float | None = None`, `status: SpanStatus = SpanStatus.UNSET`, `status_message: str | None = None`
  - GenAI metadata (normalized): `provider: str | None = None`, `operation: str | None = None`, `model: str | None = None`, `tool_name: str | None = None`, `input_tokens: int = 0`, `output_tokens: int = 0`
  - Privacy & metadata: `has_prompt_content: bool = False`, `attributes: dict[str, Any] = Field(default_factory=dict)` (with prompt/message content keys excluded by default).
- `NormalizedTrace(BaseModel)`:
  - `trace_id: str`
  - `source_format: Literal["otlp", "otel_flat", "mlflow", "unknown"]`
  - `spans: list[NormalizedSpan]`

## Parser & Normalizer Design (`src/skimp/parsers/otel.py`)
1. **Supported Input Shapes**:
   - Standard OTLP JSON (`resourceSpans` / `resource_spans` -> `scopeSpans` / `scope_spans` -> `spans`).
   - Flat OTel exports (`list[span]`, `{"spans": [...]}`, or single-trace `opentelemetry-sdk` `to_json()` outputs).
   - MLflow trace JSON exports (`{"info": {...}, "data": {"spans": [...]}}`).
2. **Attribute & Dialect Normalization**:
   - Decode OTLP `[{"key": ..., "value": {"stringValue" | "intValue" | "doubleValue" | "boolValue" | "arrayValue" | "kvlistValue": ...}}]` as well as flat `dict` attributes and JSON-encoded string values (common in MLflow).
   - Map `provider`: `gen_ai.provider.name` -> `gen_ai.system` -> `llm.system` -> `openinference.span.kind` / vendor hints.
   - Map `operation`: `gen_ai.operation.name` -> `traceloop.span.kind` / `openinference.span.kind` / `mlflow.spanType` (normalizing e.g. `LLM`/`CHAT_MODEL` -> `chat`, `TOOL` -> `execute_tool`, `RETRIEVER` -> `retrieval`, `AGENT` -> `invoke_agent`).
   - Map `model`: `gen_ai.request.model` -> `gen_ai.response.model` -> `llm.model_name` -> `invocation_params.model`.
   - Map `input_tokens` / `output_tokens`: `gen_ai.usage.input_tokens` / `output_tokens` -> `gen_ai.usage.prompt_tokens` / `completion_tokens` -> `llm.token_count.prompt` / `completion` -> `mlflow.chat.tokenUsage.*`.
   - Map `tool_name`: `gen_ai.tool.name` -> `tool.name` -> span name fallback when `operation == "execute_tool"`.
3. **Edge Cases**:
   - Proto3 JSON encoding integers as strings (`"intValue": "1024"`, `"startTimeUnixNano": "1700000000000000000"`).
   - ISO-8601 timestamp strings (`start_time`, `end_time`) vs nanosecond integers.
   - Empty `parentSpanId` (`""` normalized to `None`).
   - Status code variants (`0/1/2`, `"UNSET"/"OK"/"ERROR"`, `"STATUS_CODE_ERROR"`, MLflow `{"code": "ERROR"}`).
   - Non-numeric, `None`, or negative token counts; missing `attributes`; malformed JSON or unrecognized root structures raising `TraceParseError`.
   - Privacy-first default: detect presence of `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.prompt`, `gen_ai.completion`, `mlflow.spanInputs`, `mlflow.spanOutputs` via `has_prompt_content`, and strip raw message/prompt payloads unless explicitly opted in.

## `generate-sample` CLI Command (`src/skimp/cli.py`)
- `skimp generate-sample [--out PATH]` (default `sample_trace.json`).
- Produces a realistic, noisy multi-step agent trace containing:
  1. Root `invoke_agent` span + realistic `retrieval` / `plan` noise spans.
  2. A 3x repeated `execute_tool` retry loop (same tool name, repeated error/retry pattern).
  3. A multi-turn `chat` sequence exhibiting quadratic/runaway `input_tokens` growth (context snowballing).
  4. At least one short routing/classification `chat` span using an expensive frontier model.
- Prints a concise `rich` summary (output file path, span count, trace ID) and validates cleanly through the OTel parser.

## Acceptance Criteria
1. `uv sync` installs the project cleanly and exposes the `skimp` CLI entry point.
2. `uv run skimp generate-sample --out sample_trace.json` succeeds and outputs a valid trace containing all three waste patterns plus realistic noise.
3. Parsing `sample_trace.json` (and representative OTLP, flat OTel, MLflow, and malformed fixtures) succeeds or raises `TraceParseError` cleanly without unhandled exceptions.
4. `uv run pytest` passes all unit and CLI tests.
