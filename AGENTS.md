# Masar Repository Agent Guidelines

## Testing Organization (Mandatory)
- **All test files MUST be placed in the top-level `tests/` directory** (for example: `tests/test_identity.py`, `tests/test_customization.py`, `tests/test_<feature>.py`).
- **Do NOT create `tests.py` or `test_*.py` files inside individual Django app directories** (`identity/`, `customization/`, `part/`, `stock/`, `procurement/`, `production/`).
- Name every new test module `tests/test_<name>.py` so Django's default test runner (`python manage.py test`) discovers and runs it automatically.
- Run the full verification suite (`bash scripts/run_ci.sh`) after code changes to confirm Django checks, Ruff checks, JS syntax checks, all unit/integration tests under `tests/`, and E2E checks pass.

## Architecture & Domain Conventions
- Keep all backend and frontend logic **100% generic across Production Units (PUs)** — never add PU-specific conditional branching in application code; manage PU structure, Divisions, Work Centers, BoM components, parameters, and widgets in the database.
- Use standardized terminology across UI and code: **Division** (parent composite unit) and **Work Center** (standalone or child operational unit).
