# skimp — Project Context & MVP Specification

**Tagline:** Skimp on tokens, not on quality.
**License:** Apache-2.0 (Public Open-Source CLI; future hosted SaaS/CI-CD features will live in a separate private repo).

## 1. Product Vision
`skimp` is a local, privacy-first Python CLI that profiles OpenTelemetry (`gen_ai.*`) and MLflow traces from AI agents to diagnose **structural token waste** and estimate monthly dollar burn.

Unlike passive observability dashboards (Langfuse, Phoenix, LangSmith) that only show *what* was spent, `skimp` is prescriptive: it flags *why* tokens were wasted and projects how much money can be saved.

## 2. Architecture & Design Constraints
- **Language & Tooling:** Python 3.11+, managed with `uv` (`pyproject.toml`).
- **Core Libraries:** `typer` (CLI), `rich` (terminal output), `pydantic` (data models/validation).
- **Privacy-First Default:** All 4 core detectors must operate on **span metadata only** (token counts, model names, durations, span hierarchy, status codes) because production OTel setups keep prompt content capture off by default for PII reasons. Prompt-level checks are strictly opt-in when `gen_ai.input.messages` is present.
- **Telemetry Standards:**
  - Support standard OpenTelemetry GenAI semantic conventions: `gen_ai.provider.name`, `gen_ai.operation.name` (`invoke_agent`, `chat`, `execute_tool`, `retrieval`, `plan`), `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`.
  - Include a lightweight normalizer at ingest to handle older/mixed dialects (e.g., `gen_ai.system`, OpenLLMetry, MLflow trace exports).

## 3. Target Project Layout
```text
skimp/
├── LICENSE                 # Apache-2.0
├── CONTEXT.md              # This file
├── pyproject.toml          # uv project, entry point `skimp = "skimp.cli:app"`
└── src/
    └── skimp/
        ├── __init__.py
        ├── cli.py          # Commands: `analyze <trace_file>`, `generate-sample`
        ├── models.py       # Pydantic models for normalized spans & findings
        ├── parsers/
        │   └── otel.py     # OTel JSON & MLflow trace parser + normalizer
        ├── detectors/
        │   ├── context_snowball.py  # Flags quadratic/runaway input token growth across turns
        │   ├── retry_loops.py       # Flags repeated `execute_tool` calls or failed span loops
        │   ├── model_overkill.py    # Flags short/simple spans using expensive frontier models
        │   └── cost_estimator.py    # Maps models to per-1M token pricing & projects monthly waste
        └── report.py       # Rich terminal summary + self-contained HTML report with Pro CTA footer
```
## 4. MVP Milestone (Phase 1)
1. `uv run skimp generate-sample --out sample_trace.json` generates a realistic, noisy multi-step agent OTel JSON trace intentionally containing:
    - A 3x repeated execute_tool retry loop.
    - A multi-turn chat sequence with quadratic input token growth (context snowballing).
    - At least one short routing/classification span using an expensive frontier model.
2. `uv run skimp analyze sample_trace.json` parses the trace, runs all 4 detectors, prints a Rich terminal summary of total cost + detected waste, and optionally exports a self-contained HTML report (`--html report.html`).
