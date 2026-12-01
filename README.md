# Masar (مسار) - Production Traceability & Inventory Platform

**Masar** (مسار, Arabic for *Path* or *Trajectory*) is an industrial hardware traceability and manufacturing execution platform powered by **Python Django**. Designed for high-assurance hardware manufacturing, optical communication and industrial hardware, assembly verification, cleanroom facility governance, and customizable workspaces.

## Key Architecture & Features

- **Python Django Backend**: Powered by Django 5.2 and Django REST Framework with embedded SQLite storage (`data/masar.db`).
- **Masar Feature Set**:
  - **Parts & Categories**: Multi-level Parts catalog, hierarchical category trees, engineering parameters, and cryptographic BoM verification.
  - **Stock & Locations**: Hierarchical storage locations (Cleanroom bays, cabinets, ESD vaults), serialized inventory tracking, batch/lot tracking, and low-stock alerts.
  - **Build Orders & Manufacturing**: Build order runs, stock allocation, and component consumption.
  - **Suppliers & Procurement**: Companies catalog, vendor parts, purchase orders, and fulfillment tracking.
- **Hardware Traceability Register**: Unit-level lifecycle tracking for Sender (Alice) and Receiver (Bob) modules, product baselines, hardware/firmware revisions, Alice-Bob system pairing, rework actions, deviations, and optical test characterization.
- **Modern Vertical Tabbed Interface**:
  - Collapsible Left Navigation Workspace with expandable Production Units and direct stage access.
  - Modern Vertical Tabbed Interface across operational views.
  - Sleek dark slate styling consistent with industrial manufacturing standards.
- **Customization Engine (Save & Load)**:
  - Save custom operational workspace profiles and pin selected stages under Production Units.
  - Load and activate presets instantly.
  - Export and import customization profiles as JSON.
- **Role-Based Governance**: Server Super Admin, Production Unit Admins, Line Engineers, QA Inspectors, and Cleanroom Operators with JWT/Token auth and developer bypass mode (`X-Bypass-Token`).

## Quickstart

### With Ubuntu (Recommended):
See [SETUP_UBUNTU.md](SETUP_UBUNTU.md) for full instructions, or run:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
source scripts/dev_env.sh
migrate
run          # Starts Django on 0.0.0.0:8080
```

### With Nix Shell:
```bash
nix-shell
run          # Starts Django on 0.0.0.0:8080
```

### Direct Python:
```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 0.0.0.0:8080
```

Access the portal at `http://localhost:8080/`.

### Run Test Suite:
```bash
.venv/bin/python manage.py test
.venv/bin/python scripts/verify_system.py
```
