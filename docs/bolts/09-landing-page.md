# Bolt 09: Dark-Mode Developer Landing Page (`web/`)

## Goal
Build a fast, zero-framework dark-mode developer landing page for `skimp` in `web/index.html`, ready for direct static deployment on Cloudflare Pages or Vercel.

## Sections Included
1. **Hero** — Headline, subheadline, copyable `pip install skimp && skimp analyze trace.json` command block, and `"View on GitHub"` + `"Join Pro Waitlist"` CTAs.
2. **Demo Section** — Terminal-frame container with a clean placeholder for `demo.gif` (45-second recording of `skimp analyze` + HTML report).
3. **What It Catches** — 4 compact cards (Context Snowballing, Retry & Tool Thrashing, Model Overkill, Broken Prompt Caching) and the `"100% Privacy-First: runs locally on OTel span metadata—no prompt content required."` highlight.
4. **Pricing Table** — 3 columns (`Open-Source CLI $0`, `Pro $79/mo — Waitlist`, `Team $299/mo — Waitlist`).
5. **Waitlist Form Section (`#waitlist`)** — Embeddable form container (ready for Tally.so / Formspree / Resend) with Work Email, Agent/Tracing Stack, and Approximate Monthly LLM Spend (`<$1k`, `$1k–$5k`, `$5k–$20k`, `$20k+`).

## Acceptance Criteria
1. `web/index.html` contains all 5 sections with exact copy and form fields from `bolts.md`.
2. Zero heavy frameworks or external build step required; deploys cleanly as a static `web/` directory.
