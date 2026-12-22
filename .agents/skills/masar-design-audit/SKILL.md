---
name: masar-design-audit
description: Analyzes Masar's backend/frontend code, architecture, security, RBAC, and DB isolation; reports prioritized shortcomings/risks; and updates design documentation under docs/. Use when reviewing code quality, auditing design parity, checking risks, or updating system_design.md and related docs.
---

# Masar Code Analysis & Design Documentation

## Audit Checklist
1. **OOP & Parity:** Verify 1:1 class/enum/service parity between `backend/masar_core/` and `frontend/js/`. Flag orphaned classes, dead code, legacy aliases, or inline HTML handlers.
2. **Layer Boundaries:** Confirm Django views remain thin and no PU-specific branching exists in application code.
3. **Data & Workflow Integrity:** Check per-PU DB routing (`PuDbContext`, `PuDatabaseRouter`, `data/pus/<CODE>/`), quantity conservation, semantic `PASS` interlocks, rejected-lot & serial-reuse blocking, in-place sub-component attachment, and chronological `faulty_resolution_history`.
4. **Security & Accessibility:** Check RBAC enforcement on every endpoint, cross-PU isolation (`403`), double-prefixed API URLs, dirty-form warnings, `<label for="...">` associations, and `ModalDialog` ARIA/focus/`Escape` behavior.
5. **Contract Parity:** Verify UI hints/sample CSVs match backend validators exactly.

## Findings Table Format
Report shortcomings concisely using:

| ID | Priority | Area / File:Line | Issue | Root Cause | Fix & Closure Check |
| :--- | :--- | :--- | :--- | :--- | :--- |

Use prefixes `BUG-`, `RISK-`, `GAP-`, `IMP-`, `UX-` and priorities `P0`–`P3`. Ground every finding in code actually read; do not speculate.

## Updating Design Docs
Keep docs minimal, accurate, and synchronized with code — never document planned behavior as implemented:
- `docs/system_design.md` — OOP parity map, per-PU DB/storage layout, API contracts, parameter types & interlocks, state lifecycle (`AVAILABLE`, `RESERVED`, `WIP`, `FAULTY`, `REWORK`, `CONSUMED`, `DROPPED`), and key architectural decisions.
- `docs/admin_customization_guide.md` — Admin UI flows (PU creation, BoM/Parameters/Work Centers, CSV schemas, Team RBAC).
- `docs/roadmap.md` — Move completed items out of open gaps; record newly identified `RISK`/`GAP` items cleanly.

## Rules
- Wait for user confirmation before modifying application code during an audit-only request.
- Do not add boilerplate sections or repeat code line-by-line in docs — summarize contracts, invariants, and boundaries.
