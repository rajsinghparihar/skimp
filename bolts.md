## Core

/bolt Scaffold pyproject.toml (uv, typer, rich, pydantic, Apache-2.0), the src/skimp/ layout, Pydantic models in models.py, and the `skimp generate-sample --out sample_trace.json` command with 3 baked-in flaws (3x tool retry loop, quadratic context snowballing, and a short routing span on a frontier model).

/bolt Build src/skimp/parsers/otel.py to parse standard OTel JSON traces into our normalized Pydantic span tree. Handle both current gen_ai.* attributes (gen_ai.provider.name, gen_ai.operation.name, gen_ai.usage.input_tokens) and legacy/mixed dialects (gen_ai.system, OpenLLMetry, MLflow trace JSON exports). Add pytest unit tests for malformed or partial spans.

/bolt Build src/skimp/detectors/cost_estimator.py with a clean, maintainable model pricing registry (OpenAI, Anthropic, Gemini, and common open models per 1M input/output/cached tokens). Compute exact per-span cost, total trace cost, and projected monthly spend using a `--daily-runs` CLI flag (default 1000).

/bolt Build two metadata-only detectors: (1) context_snowball.py to flag multi-turn chat spans where input tokens grow sharply across turns, and (2) retry_loops.py to flag repeated execute_tool or failed spans within the same parent trace. Calculate estimated wasted tokens and dollar savings for each finding, with unit tests.

/bolt Build model_overkill.py to flag short, low-output-token spans (e.g., routing, classification, simple extraction) running on expensive frontier models, estimating savings if downgraded to a mini/flash-tier model. Also flag potential prompt-cache misses when large repeated input token counts show zero cached tokens.

/bolt Build src/skimp/report.py and wire everything into `skimp analyze <trace_file> [--html report.html] [--daily-runs 1000]`. Print a clean Rich terminal summary (total cost, projected monthly burn, and ranked waste findings with concrete dollar savings). Generate a self-contained, zero-dependency HTML report with a clean footer CTA linking to the Pro waitlist for CI/CD cost gates.

/bolt Set up GitHub Actions CI (.github/workflows/ci.yml) to run `uv run pytest` and `ruff check`, write a sharp developer-focused README.md with installation and usage examples, and verify `uv build` produces a clean wheel and sdist ready for PyPI.


## Website
/bolt Build a fast, dark-mode developer landing page for `skimp` in `web/` (plain HTML + Tailwind CSS or Astro, zero heavy frameworks) ready to deploy on Cloudflare Pages or Vercel.

Include these exact sections:
1. Hero:
   - Headline: "Skimp on tokens, not on quality."
   - Subheadline: "An open-source OpenTelemetry & MLflow profiler that finds where your AI agents are burning 40% of your token budget—in 60 seconds."
   - Copyable CLI command block: `pip install skimp && skimp analyze trace.json`
   - Two CTAs: "View on GitHub" (secondary) and "Join Pro Waitlist" (primary, scrolls to waitlist).
2. Demo Section:
   - A clean terminal-frame container with a placeholder for `demo.gif` (45-second recording of `skimp analyze` + HTML report).
3. What It Catches (4 compact cards):
   - Context Snowballing (quadratic multi-turn input growth)
   - Retry & Tool Thrashing (repeated failed `execute_tool` loops)
   - Model Overkill (frontier models on simple routing/extraction spans)
   - Broken Prompt Caching (missed cache hits on large repeated prefixes)
   - Note: Highlight "100% Privacy-First: runs locally on OTel span metadata—no prompt content required."
4. Pricing Table (3 columns):
   - Open-Source CLI ($0): Local OTel/MLflow analysis, 4 waste detectors, HTML audit report.
   - Pro ($79/mo — Waitlist): Hosted OTel ingestion (100k spans/mo), Slack cost-drift alerts, CI/CD GitHub Action cost-regression gate.
   - Team ($299/mo — Waitlist): Everything in Pro + Shadow-Replay Simulator (Cost vs. Faithfulness evals) and weekly model-swap recommendations.
5. Waitlist Form Section:
   - Embeddable form container (ready to drop in a Tally.so iframe or Formspree/Resend POST endpoint) with 3 fields: Work Email, Agent/Tracing Stack (LangGraph, OTel, MLflow, etc.), and Approximate Monthly LLM Spend (<$1k, $1k–$5k, $5k–$20k, $20k+).
