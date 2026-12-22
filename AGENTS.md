# Masar Repository Agent Guidelines

## Code Style & Minimalism (Mandatory)
- **Minimal, pragmatic code:** Solve the exact problem with the smallest clean change. Avoid boilerplate, speculative abstractions, unused helpers, and unrelated refactors.
- **Comments:** Add concise docstrings/JSDoc on functions and exported classes. Avoid excessive comments; inline comments must be **one-liners** and used **only** where intent is non-obvious.
- **Zero legacy aliases:** One canonical model, enum, endpoint, and method per concept (no `ServerAdmin`, `UnitCategory`, `ProcuredComponent`, `ComponentPropertyDefinition`, `is_subassembly`, or fallback guessing).
- **No bytecode clutter:** Prefix Python commands with `PYTHONDONTWRITEBYTECODE=1` (also exported in `scripts/dev_env.sh`).

## Architecture & Domain Conventions (Mandatory)
- **Strict 1:1 OOP Parity:** Keep matching domain classes, enums, parameter types, widgets, work center subtypes, status classes, services, and managers across `backend/masar_core/` and `frontend/js/`.
- **Thin Django Views:** Delegate business logic, validation, state transitions, file handling, and status aggregation to `backend/masar_core/`.
- **Native Browser ES6 Modules Only:** Use `<script type="module">` with explicit `.js` extensions on all relative `import`/`export`. No bundlers, Node build steps, `window.*` globals, or inline HTML event handlers (`onclick=`, `onchange=`, `onsubmit=`, etc.).
- **100% Generic Across PUs:** Never branch on PU codes, PU names, or hardcoded stage keys. Structure, Divisions, Work Centers, BoM, parameters, and widgets live in the database.
- **Standardized Terminology:** **Division** (`WorkUnitCategory.DIVISION`) and **Work Center** (`WorkUnitCategory.WORK_CENTER`).
- **Per-PU Isolation:** Each PU stores its own SQLite DB and PDFs under `data/pus/<PU_CODE>/` (`pu.db`, `stage_instructions/`, `parameter_pdfs/`). Run `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python manage.py migrate_all_pus` whenever migrations change.
- **Canonical BoM Lot CSV:** Required columns are strictly `component_id, component_name, is_traceable, quantity`; optional columns are PU-configured `TrackingParameter.param_key` values (auto-generated UIDs for traceable rows; imported lots land in **Processing**).
- **Workflow & UI Invariants:** Enforce mandatory parameters + semantic `PASS` interlocks (`BOOLEAN`/`RADIO`/`SELECT`/`CHECKBOX`), block faulty/rejected lots & global serial reuse, preserve chronological `faulty_resolution_history`, keep `ModalDialog` accessible (ARIA dialog, focus trap, capture-phase `Escape`, focus return), and pair form inputs with native `<label for="...">`.
- **Server Orchestration:** Use `backend.masar_core.server` (`python -m backend.masar_core.server --protocol http|https`).

## Testing Organization (Mandatory)
- Place **all** test files in top-level `tests/test_<name>.py` — never inside `backend/apps/*/` or `backend/masar_core/`.
- Verify code changes with `PYTHONDONTWRITEBYTECODE=1 bash scripts/run_ci.sh`.

## Workspace Skills (Load on Demand)
| Skill | Path | Use When |
| :--- | :--- | :--- |
| `masar-oop-architecture` | `.agents/skills/masar-oop-architecture/SKILL.md` | Extending domain classes, Work Centers, Parameter Types, Widgets, Status, GUI, or pages. |
| `masar-design-audit` | `.agents/skills/masar-design-audit/SKILL.md` | Analyzing code/architecture, identifying shortcomings/risks, and updating `docs/`. |
| `masar-test-specs-qa` | `.agents/skills/masar-test-specs-qa/SKILL.md` | Finding test gaps, updating `test-specs/` (`.docx`/`.xlsx`), running automated tests, and reporting summaries. |
| `masar-feature-and-bugfix` | `.agents/skills/masar-feature-and-bugfix/SKILL.md` | Implementing new features, enhancements, or bug fixes cleanly and minimally. |

## Directory Structure
- `backend/config/` — Django settings, root URLs, DB router (`db_router.py`), WSGI/ASGI, middleware, permissions.
- `backend/masar_core/` — OOP domain, managers (`DatabaseManager`, `PuDbContext`, `UserManager`, `FileManager`), services, and HTTP/HTTPS server.
- `backend/apps/` — Thin Django ORM apps (`identity`, `customization`, `stock`, `procurement`, `production`).
- `backend/defaults/` — Clean baseline SQLite templates (`masar_default.db`, `pu_base_template.db`).
- `frontend/pages/`, `frontend/js/`, `frontend/css/`, `frontend/assets/` — HTML shells, ES6 modules, styles, media.
- `tests/`, `test-specs/`, `docs/`, `deploy/`, `scripts/`, `data/` — Tests, QA specs/reports, design docs, deploy configs, scripts, runtime data.
