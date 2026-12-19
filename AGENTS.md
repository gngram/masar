# Masar Repository Agent Guidelines

## Testing Organization (Mandatory)
- **All test files MUST be placed in the top-level `tests/` directory** (for example: `tests/test_identity.py`, `tests/test_customization.py`, `tests/test_oop_architecture.py`, `tests/test_<feature>.py`).
- **Do NOT create `tests.py` or `test_*.py` files inside individual Django app directories** (`backend/apps/identity/`, `backend/apps/customization/`, `backend/apps/stock/`, `backend/apps/procurement/`, `backend/apps/production/`, `backend/masar_core/`).
- Name every new test module `tests/test_<name>.py` so Django's default test runner (`python manage.py test`) discovers and runs it automatically.
- Run the full verification suite (`bash scripts/run_ci.sh`) after code changes to confirm Django checks, deploy checks, Ruff checks, recursive ES6 module & HTML cleanliness checks, all unit/integration tests under `tests/`, and E2E checks pass.

## OOP High-Level Design (Mandatory)
- Read `.agents/skills/masar-oop-architecture/SKILL.md` before adding features or fixing bugs affecting domain classes, managers, servers, views, or frontend modules.
- Maintain **strict 1:1 OOP class parity** between backend (`backend/masar_core/`) and frontend (`frontend/js/`). Every domain entity, enum, parameter type, widget, work center subtype, status aggregator, and manager has matching class names on both sides.
- Use **native browser ES6 modules** (`<script type="module">`) with explicit `.js` extensions on every relative `import`/`export`. Do NOT introduce bundlers, Node build steps, global scripts (`window.*`), or inline HTML event handlers (`onclick=`, `onsubmit=`, `onchange=`, etc.).
- Keep Django views (`backend/apps/identity/views/`, `backend/apps/customization/views.py`, `backend/apps/stock/views.py`, `backend/apps/procurement/views.py`, `backend/apps/production/views.py`) thin and delegate business logic, state transitions, validation, file handling, and status aggregation to `backend/masar_core/`.
- Use `backend.masar_core.server` (`BaseServer`, `HttpServer`, `HttpsServer`) for HTTP/HTTPS server orchestration (`python -m backend.masar_core.server --protocol http|https`).

## Directory Structure
- `backend/config/` — Django settings, root URL routing, WSGI/ASGI, middleware, permissions.
- `backend/masar_core/` — OOP domain, managers (`DatabaseManager`, `UserManager`, `FileManager`), and HTTP/HTTPS server.
- `backend/apps/` — Thin Django ORM apps (`identity`, `customization`, `stock`, `procurement`, `production`).
- `backend/defaults/` — Clean baseline SQLite templates (`masar_default.db`, `pu_base_template.db`).
- `frontend/pages/` — Thin semantic HTML shells (one per route).
- `frontend/js/` — Native ES6 modules (`core/`, `domain/`, `gui/`, `pages/`).
- `frontend/css/`, `frontend/assets/` — Stylesheets and static media.
- `tests/`, `docs/`, `deploy/`, `scripts/`, `data/` — Tests, documentation, deployment configs, helper scripts, and runtime data.

## Architecture & Domain Conventions
- Keep all backend and frontend logic **100% generic across Production Units (PUs)** — never add PU-specific conditional branching in application code; manage PU structure, Divisions, Work Centers, BoM components, parameters, and widgets in the database.
- Use standardized terminology across UI and code: **Division** (parent composite unit, `WorkUnitCategory.DIVISION`) and **Work Center** (standalone or child operational unit, `WorkUnitCategory.WORK_CENTER`).
- Do **not** add legacy aliases, duplicate boolean flags, deprecated routes, or fallback heuristics (e.g., no `ServerAdmin` model, `UnitCategory`, `ProcuredComponent`, `ComponentPropertyDefinition`, `is_subassembly`, or key/name-guessing). Keep one canonical OOP path per concept.
