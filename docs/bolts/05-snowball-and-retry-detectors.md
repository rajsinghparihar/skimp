# Bolt 05: Context Snowball & Retry Loop Detectors

## Goal
Implement two privacy-first, metadata-only detectors in `src/skimp/detectors/`:
1. `context_snowball.py` — Flag multi-turn `chat` sequences where `input_tokens` grows sharply/quadratically across turns.
2. `retry_loops.py` — Flag repeated `execute_tool` calls or repeated failed (`ERROR`) spans within the same trace/parent.

Compute `wasted_tokens`, `estimated_savings_usd`, and `monthly_savings_usd` (at `daily_runs`) for each `Finding`, with comprehensive `pytest` unit tests.

## Files to Create / Touch
- `src/skimp/detectors/context_snowball.py` — `detect_context_snowball(trace, *, config=None, daily_runs=1000) -> list[Finding]`.
- `src/skimp/detectors/retry_loops.py` — `detect_retry_loops(trace, *, config=None, daily_runs=1000) -> list[Finding]`.
- `tests/test_detectors.py` — Unit tests for both detectors (positive detections, threshold boundaries, non-snowball linear chats, single healthy tool calls, unpriced models, privacy-first verification without prompt attributes).

## Detector Designs
### 1. `context_snowball.py`
- **Candidate selection**: Group `chat` spans (`operation == "chat"`) by `parent_span_id` (preserving chronological order), then identify contiguous non-decreasing subsequences of `input_tokens`.
- **Detection criteria** (metadata-only):
  - At least 3 turns (`len >= 3`).
  - Sharp growth: `last_input / first_input >= 3.0` (with `first_input > 0`) and `last_input >= 2000` (avoiding noisy flags on tiny token counts).
  - Super-linear / snowball shape: average per-turn delta grows across the sequence (e.g., `final_delta > initial_delta * 1.5`, or total cumulative input tokens significantly exceed a linear baseline).
- **Savings calculation**:
  - Estimate excess input tokens above a bounded/linear-growth baseline (`sum(max(0, t_i - baseline_i))`, accounting for `cached_tokens` discount if uncached).
  - Price wasted tokens per span using `resolve_model_pricing(span.model, config=config)` and scale by `daily_runs * 30` for `monthly_savings_usd`.

### 2. `retry_loops.py`
- **Candidate selection** (metadata-only):
  - **Tool loops**: Group `execute_tool` spans by `(parent_span_id, tool_name or name)` and detect consecutive or repeated clusters (`>= 3` calls, or `>= 2` calls when at least one has `SpanStatus.ERROR`).
  - **Failed span loops**: Group non-tool `ERROR` spans by `(parent_span_id, operation, name)` and flag `>= 2` consecutive/repeated failures.
- **Savings calculation**:
  - Count redundant attempts (`total_calls - 1`, or all failed attempts when a subsequent attempt succeeds).
  - Sum tokens from redundant spans (plus child LLM spans under redundant tool calls if nested, or adjacent retry `chat` turns if applicable) and price via `resolve_model_pricing()`.
  - Record `wasted_duration_ms` and `attempt_count` in `Finding.metadata`.

## Edge Cases
- **Mixed siblings under one parent**: A short router `chat` span (`210` tokens) or trailing summary span under the same `parent_span_id` must not hide an adjacent 5-turn snowball sequence.
- **Zero-token `execute_tool` spans**: Tool spans themselves often carry `0` LLM tokens (as in `generate-sample`). If no nested/associated LLM span tokens exist, `wasted_tokens` may be `0` while still flagging the retry loop with wasted latency metadata (or optionally attributing immediately preceding retry `chat` turns).
- **Zero/missing `first_input` or unpriced models**: Guard against division by zero (`first_input == 0`); unpriced models still produce a valid `Finding` with `wasted_tokens > 0` and `$0.00` savings.
- **Privacy**: Never read prompt/message attributes; verify tests pass with `attributes={}`.

## Acceptance Criteria
1. Running both detectors against `build_sample_otlp_trace()` flags the 5-turn context snowball and the 3x `sql_query_runner` retry loop, while ignoring `lookup_account_tier`.
2. Linear/steady multi-turn chats and single tool calls produce zero false positives.
3. `uv run pytest` and `uv run ruff check .` pass with zero errors.
