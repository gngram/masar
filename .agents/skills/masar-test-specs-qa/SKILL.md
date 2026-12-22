---
name: masar-test-specs-qa
description: Identifies test coverage gaps in Masar, updates standardized .docx/.xlsx test specs under test-specs/, executes automated tests and CI checks, and delivers a concise pass/fail report summary. Use when planning QA coverage, updating test specifications/reports, or running automated test suites.
---

# Masar Test Gap Analysis, Spec Updates & Automated QA

## Workflow
1. **Identify Coverage Gaps:** Compare current code paths (`backend/masar_core/`, `backend/apps/*/views/`, `frontend/js/`) against `tests/test_*.py` and `test-specs/`. Flag missing coverage for:
   - Positive, negative, boundary, and persistence/reload flows
   - RBAC & cross-PU isolation (`401` / `403`)
   - Parameter validation (`NUMERIC`, `TEXT`, `BOOLEAN`, `SELECT`, `RADIO`, `CHECKBOX`, `PDF`) and semantic `PASS` interlocks
   - Material conservation, rejected-lot blocking, wrong-part blocking, serial-reuse blocking, in-place attachment, and chronological rework history
   - Modal/dialog accessibility (`role="dialog"`, focus trap, `Escape`, focus return) and `<label for="...">` parity
2. **Update Automated Tests:** Add minimal, focused tests in top-level `tests/test_<name>.py` only. Reuse existing fixtures; avoid verbose scaffolding or redundant assertions.
3. **Update `test-specs/` Documents:**
   - Keep `.docx` specs aligned with the `UTP-TII-EQKD-001` atomic test-card template (Title/Metadata table, Document Control, `TOC1`/`TOC2`/`TOC3` listing every Test ID, hyperlinked Master Index, 7-row vertical test cards, Re-Test Matrix, Appendix A Results Summary, Appendix B Open Items).
   - Keep companion `.xlsx` reports 1:1 with the `.docx` Test IDs (`Summary` formula dashboard, `Test Report` with `Status` dropdown & conditional formatting, `Defect Log`).
   - Update `test-specs/README.md` if files or counts change.
4. **Run Automated Verification:**
   ```bash
   PYTHONDONTWRITEBYTECODE=1 bash scripts/run_ci.sh
   ```
   For fast iteration on a single module:
   ```bash
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python manage.py test tests.test_<name>
   ```

## Report Summary Format
Always report exact executed results (never claim unrun checks passed):
- **Suite Results:** Django system/migration/deploy checks, Ruff, ES6/HTML check, unit/integration count (`passed / total`), E2E count (`passed / total`).
- **Failures / Gaps Found:** Table with `ID | Severity | File/Area | Summary | Next Action`.
- **Skipped Checks:** Explicitly list anything unavailable in the environment (e.g., `node` or live browser).
