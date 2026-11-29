# Bolt 07: Terminal & HTML Reporting (`report.py`) and Full `analyze` CLI

## Goal
Implement `src/skimp/report.py` (`analyze_trace`, `render_terminal_report`, `render_html_report`) and wire all 4 detectors + cost estimator + reporting into `skimp analyze <trace_file> [--html report.html] [--daily-runs 1000] [--config PATH]`.

## Files to Create / Touch
- `src/skimp/report.py` — Trace analysis orchestrator (`analyze_trace`), Rich terminal summary (`render_terminal_report`), and zero-dependency, XSS-escaped self-contained HTML report (`render_html_report`) with Pro waitlist CTA footer.
- `src/skimp/cli.py` — Wire `analyze` to run `analyze_trace`, `render_terminal_report`, and optional `render_html_report`.
- `tests/test_report.py` — Unit tests for `analyze_trace`, ranked findings, zero-finding traces, Rich terminal rendering, HTML escaping/CTA footer, and `skimp analyze --html` end-to-end.
- `tests/test_cli_sample.py` — Verify `skimp analyze` runs all 4 detectors and generates HTML reports.
- `tests/test_models.py` — Remove obsolete `NotImplementedError` stub assertion now that all modules are implemented.

## Acceptance Criteria
1. `uv run skimp analyze sample_trace.json --html report.html --daily-runs 1000` prints total cost, projected monthly burn, and ranked waste findings, and writes a valid self-contained HTML report.
2. HTML report safely escapes untrusted span/model strings and includes a Pro waitlist CTA footer for CI/CD cost gates.
3. `uv run pytest` and `uv run ruff check .` pass with zero errors.
