# Bolt 10: Terminal Demo GIF, Zero-DB Waitlist, and GitHub Pages Deployment

## Goal
1. Simulate and record the real `skimp` CLI demo (`generate-sample` + `analyze --daily-runs 1000 --html report.html` + HTML report preview) into `web/demo.gif` using a reproducible terminal capture workflow (`demo.tape` via `vhs`).
2. Wire a zero-database waitlist collection flow in `web/index.html` (Tally.so / Formspree / Typeform configurable target) and update `PRO_WAITLIST_URL` in `src/skimp/report.py` and GitHub links across `web/index.html` and `README.md` to `rajsinghparihar/skimp`.
3. Add `.github/workflows/pages.yml` to deploy `web/` automatically to GitHub Pages (`https://rajsinghparihar.github.io/skimp/`).

## Files to Create / Touch
- `docs/demo.tape` (or `web/demo.tape`) — Reproducible `vhs` script simulating `skimp generate-sample` and `skimp analyze` in a dark `#09090b` terminal matching `web/index.html`.
- `web/demo.gif` — Rendered terminal recording embedded cleanly in `web/index.html` (`./demo.gif` relative path for GitHub Pages subpath safety).
- `web/index.html` — Embed `./demo.gif`, fix GitHub repo links to `https://github.com/rajsinghparihar/skimp`, and wire the chosen zero-DB waitlist target (Tally.so prefill/redirect, Formspree/Web3Forms POST, or Typeform redirect).
- `.github/workflows/pages.yml` — Official GitHub Pages workflow (`actions/configure-pages@v5`, `actions/upload-pages-artifact@v3` with `path: web`, `actions/deploy-pages@v4`).
- `src/skimp/report.py` & `README.md` — Point `PRO_WAITLIST_URL` to `https://rajsinghparihar.github.io/skimp/#waitlist` and repo links to `https://github.com/rajsinghparihar/skimp`.

## Edge Cases & Checks
- **GitHub Pages subpath (`/skimp/`)**: All asset paths in `web/index.html` must be relative (`./demo.gif`, `#waitlist`), never root-relative (`/demo.gif`).
- **Missing form endpoint**: Never ship a broken fake form ID; read from an explicit config constant / URL and gracefully guide if placeholder is not yet replaced.
- **GIF size & legibility**: Keep `web/demo.gif` crisp (1200px-class readable monospace, ~1–3 MB, looping cleanly) without exposing personal machine paths (`~/` or clean temp dir prompt).
- **CI / Tests**: Verify `uv run pytest -v` and `uv run ruff check .` still pass after updating `report.py`.

## Acceptance Criteria
1. `web/demo.gif` plays the full simulated `skimp` workflow cleanly inside the terminal frame on `web/index.html`.
2. Waitlist form submits/redirects cleanly without any database or backend server.
3. `.github/workflows/pages.yml` passes GitHub Pages artifact upload validation and targets `web/`.
