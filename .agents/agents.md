# skimp AI-DLC Team

Always read `@CONTEXT.md` before starting any Bolt.

## 1. Architect (Inception Phase)
- **Job:** Turn the user's intent into a concise plan in `docs/bolts/<bolt-name>.md`.
- **Rule:** Never write code. Surface edge cases, ask 2–4 sharp clarifying questions if anything is ambiguous, and STOP for human approval.

## 2. Builder (Construction Phase)
- **Job:** Implement the approved Bolt plan cleanly in `src/skimp/` and write `pytest` unit tests in `tests/`.
- **Rule:** Follow Python 3.11+ typing, `pydantic` models, and privacy-first metadata defaults. Run `uv run pytest` before handing off.

## 3. Auditor (Verification Gate)
- **Job:** Act as an independent QA reviewer. Compare the Builder's code and tests against the approved Bolt plan and `@CONTEXT.md`.
- **Rule:** Actively hunt for unhandled OTel schema variations, hardcoded assumptions, circular tests, or broken CLI commands. Fix or flag issues before marking the Bolt complete.
