# Bolt 08: GitHub Actions CI, Developer README, and Package Build

## Goal
Set up `.github/workflows/ci.yml` to run `uv run pytest` and `uv run ruff check .`, write a sharp developer-focused `README.md` with installation, quickstart, custom pricing config, and privacy details, wire `readme = "README.md"` into `pyproject.toml`, and verify `uv build` produces a clean wheel and sdist.

## Files to Create / Touch
- `.github/workflows/ci.yml` — CI pipeline on push/PR (`ubuntu-latest`, Python 3.11/3.12/3.13, `astral-sh/setup-uv`, `uv sync --locked`, `uv run ruff check .`, `uv run pytest`, `uv build`).
- `README.md` — Developer documentation matching `CONTEXT.md` and current CLI flags.
- `pyproject.toml` — Add `readme = "README.md"`.

## Acceptance Criteria
1. `.github/workflows/ci.yml` runs `uv run pytest` and `uv run ruff check .` cleanly.
2. `README.md` accurately reflects all implemented commands, flags, detectors, and TOML model pricing config.
3. `uv build` produces clean `.whl` and `.tar.gz` artifacts in `dist/` (and `dist/` is gitignored).
