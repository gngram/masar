---
name: masar-feature-and-bugfix
description: Guides minimal, pragmatic feature enhancements and bug fixes in Masar while enforcing OOP parity, per-PU DB migrations, targeted tests, and CI verification. Use when implementing new features, enhancements, refactors, or fixing bugs.
---

# Masar Feature Enhancement & Bug Fix Workflow

## Workflow
1. **Locate & Plan:** Read only the relevant backend/frontend files and `masar-oop-architecture/SKILL.md` when touching domain/GUI layers. State the minimal plan (files, parity changes, migration impact, tests).
2. **Implement Minimally:**
   - Write clean, minimal, pragmatic code — no boilerplate, speculative helpers, legacy aliases, or unrelated edits.
   - Maintain 1:1 class/enum/method parity between `backend/masar_core/` and `frontend/js/`.
   - Keep Django views thin; put logic in `backend/masar_core/`.
   - Keep logic 100% generic across PUs (no PU-specific branches).
   - **Comments:** Concise docstrings/JSDoc on functions and exported classes; inline comments strictly one-line and only where non-obvious.
3. **Migrations (If Schema or Choices Change):**
   ```bash
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python manage.py makemigrations
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python manage.py migrate_all_pus
   ```
4. **Add / Update Regression Tests:** Place tests in top-level `tests/test_<name>.py` covering the fix or feature plus key negative/edge cases.
5. **Update Docs & Test Specs (When Behavior Changes):** Update `docs/` or `test-specs/` if API contracts, CSV schemas, parameter types, or UI workflows changed.
6. **Verify:** Run `PYTHONDONTWRITEBYTECODE=1 bash scripts/run_ci.sh` and fix any failure before completing.

## Completion Summary
Keep the final response concise with clickable `file://` links:
- **What changed & why**
- **Files touched**
- **Exact verification results** (`tests`, `E2E`, `Ruff`, migrations)
