---
description: Run a lean AI-DLC Bolt (Plan -> Approve -> Build -> Audit)
---

# Workflow: Lean AI-DLC Bolt

Execute this exact 4-step sequence using `.agents/agents.md` and `@CONTEXT.md`:

## Phase 1: Inception (Architect)
1. Analyze the requested feature/intent against `@CONTEXT.md` and the current codebase.
2. Draft a brief plan (files to touch, data structures, edge cases, and acceptance criteria) in `docs/bolts/`.
3. If anything is unclear, ask concise, numbered questions.
4. **APPROVAL GATE:** Stop and wait for the user to reply "Approved" (or request changes) before writing any application code.

## Phase 2: Construction (Builder)
1. Once approved, implement the code step-by-step.
2. Write unit tests covering both happy paths and malformed/missing OTel span fields.
3. Run `uv run pytest` and verify the CLI command works end-to-end.

## Phase 3: Verification (Auditor)
1. Switch to the **Auditor** persona.
2. Review the diff against the Bolt plan for logic bugs, circular tests, or privacy leaks (ensuring detectors work on metadata alone).
3. Fix any issues found and re-run `uv run pytest`.

## Phase 4: Closeout
1. Summarize what was built, test results, and suggest a clean git commit message.
