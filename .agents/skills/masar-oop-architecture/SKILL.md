---
name: masar-oop-architecture
description: Enforces Masar's strict 1:1 Backend (backend/masar_core/) <-> Frontend (frontend/js/) OOP High-Level Design, native browser ES6 modules, thin Django views, zero legacy aliases, and generic Production Unit design. Use when extending domain classes, Work Centers, Parameter Types, Widgets, Status classes, GUI components, pages, or fixing bugs in Masar.
---

# Masar OOP Architecture Guide

## Core Principles
1. **Strict 1:1 Backend ↔ Frontend Class Parity:** Every domain, enum, parameter type, widget, work center subtype, status, and manager class in `backend/masar_core/` has a matching ES6 exported class in `frontend/js/`.
2. **Native Browser ES6 Modules Only:** All HTML pages under `frontend/pages/` load a single `<script type="module" src="js/pages/<Page>.js"></script>`. Every relative `import`/`export` MUST end with `.js`. Zero bundlers, zero global scripts (`window.*`), zero inline event handlers (`onclick=`, `onsubmit=`, `onchange=`, `oninput=`, `onkeyup=`).
3. **100% Generic Across Production Units (PUs):** Never branch on PU codes, PU names, or hardcoded stage keys (`SRC_`, `RCV_`, `RECEIVE`, etc.). Store structure, roles, parameters, BoM, and widgets in the database.
4. **Standardized Terminology:**
   - **Division** (`WorkUnitCategory.DIVISION`) — parent composite container of Work Centers.
   - **Work Center** (`WorkUnitCategory.WORK_CENTER`) — standalone or child operational unit that executes work and holds a `StageRole`.
5. **No Legacy Aliases or Hardcodings:** Keep one canonical model, endpoint, enum, and method name per concept.
6. **Tests Exclusively in `tests/`:** Every test module lives in top-level `tests/test_<name>.py`. Verify every change with `PYTHONDONTWRITEBYTECODE=1 bash scripts/run_ci.sh`.
7. **Per-PU DB Isolation:** Each PU has its own SQLite DB and PDF directories under `data/pus/<PU_CODE>/` (`pu.db`, `stage_instructions/`, `parameter_pdfs/`), routed via `PuDbContext` and `PuDatabaseRouter`. Apply migrations with `manage.py migrate_all_pus`.

## Repository Tree

```text
backend/
├── config/                          # Django settings, root urls, wsgi/asgi, middleware, permissions
├── defaults/                        # Clean SQLite templates (masar_default.db, pu_base_template.db)
├── apps/                            # Thin Django ORM apps (app_label preserved)
│   ├── identity/
│   ├── customization/
│   ├── procurement/
│   ├── production/
│   └── stock/
└── masar_core/                      # Backend OOP Core
    ├── domain/
    │   ├── enums.py                 # Canonical enums
    │   ├── component.py             # Component (ABC), BomComponent, TrackedComponent
    │   ├── parameter.py             # ParameterType (ABC) + 7 types, ParameterTypeRegistry, Parameter
    │   ├── production_unit.py       # ProductionUnitDomain
    │   ├── status.py                # StockStatus, ProcurementStatus, ProductionStatus
    │   ├── widgets.py               # Widget (ABC) + 4 widgets, WidgetRegistry
    │   ├── work_unit.py             # WorkUnit (ABC), Division, WorkCenter
    │   └── work_centers/            # 8 WorkCenter subclasses + WorkCenterFactory
    ├── managers/
    │   ├── database_manager.py      # DatabaseManager
    │   ├── file_manager.py          # FileManager
    │   ├── pu_db_context.py         # PuDbContext
    │   └── user_manager.py          # UserManager
    ├── services/
    │   ├── component_flow_service.py # ComponentFlowService
    │   ├── reservation_service.py    # ReservationService
    │   ├── stage_config_service.py   # StageConfigService
    │   └── wip_service.py            # WipService
    └── server/
        ├── base.py                  # BaseServer (ABC)
        ├── http_server.py           # HttpServer
        └── https_server.py          # HttpsServer

frontend/
├── pages/                           # Thin semantic HTML shells (one per route)
├── assets/                          # Static media & logos
├── css/                             # Stylesheets
└── js/                              # Frontend Native ES6 Modules
    ├── core/                        # enums, FileManager, ServerClient, StateStore, UserManager
    ├── domain/                      # Component, Parameter, ProductionUnit, Status, Widgets, WorkCenters, WorkUnit
    ├── services/                    # ComponentFlowService, ReservationService, StageConfigService, WipService
    ├── gui/                         # GuiComponent, AdminPortalView, AppHeaderNav, BarcodeRenderer, BomCatalogView,
    │                                # BomTreeView, CameraScannerModal, CompleteProcessingModal, ComponentInspectorModal,
    │                                # CsvImportModal, DataTable, DivisionOverviewPanel, FaultyDispositionModals,
    │                                # FilterablePicker, FinishedRegistryPanel, ModalDialog, MultiSelectDropdown,
    │                                # OperatorWorkspaceView, ParameterCatalogView, ParameterFormView, PdfSlideViewer,
    │                                # ProcessingQueuePanel, RecordOutputModal, ReserveComponentsModal, StageTreePicker,
    │                                # TeamManagementView, ToastNotifier, TraceabilityBackdrop, WidgetConfigDeckView,
    │                                # WidgetDeckView, WipAssemblyModal, WorkUnitEditorView, WorkUnitHierarchyView
    └── pages/                       # AboutPage, BuildPage, IndexPage, InstructionsPage, PipelinePage,
                                     # ProcurementPage, ProductionPage, SettingsPage, StagePage, StockPage
```

## 1:1 Class Mapping Table

| Layer | Backend (`backend/masar_core/`) | Frontend (`frontend/js/`) |
|---|---|---|
| Enums | `WorkUnitCategory`, `StageRole`, `ComponentStatus`, `InspectionStatus`, `PurchaseOrderStatus`, `ParameterDataType`, `AuditAction` | Same exact class names in `core/enums.js` |
| Production Unit | `ProductionUnitDomain` | `ProductionUnit` (`domain/ProductionUnit.js`) |
| Work Units | `WorkUnit`, `Division`, `WorkCenter` | `WorkUnit`, `Division`, `WorkCenter` (`domain/WorkUnit.js`) |
| Work Center Subtypes | `GeneralWorkCenter`, `IntakeWorkCenter`, `IncomingInspectionWorkCenter`, `StoreWorkCenter`, `BuildWorkCenter`, `TestWorkCenter`, `PackageWorkCenter`, `ReleaseWorkCenter`, `WorkCenterFactory` | Same exact class names in `domain/WorkCenters.js` |
| Components | `Component`, `BomComponent`, `TrackedComponent` | Same exact class names in `domain/Component.js` |
| Parameters | `ParameterType`, `NumericParameterType`, `TextParameterType`, `BooleanParameterType`, `SelectParameterType`, `RadioParameterType`, `CheckboxParameterType`, `PdfParameterType`, `ParameterTypeRegistry`, `Parameter` | Same exact class names in `domain/Parameter.js` |
| Widgets | `Widget`, `AutoTagGeneratorWidget`, `TagScannerWidget`, `TagPrinterWidget`, `InstructionsPdfWidget`, `WidgetRegistry` | Same exact class names in `domain/Widgets.js` |
| Status | `StockStatus`, `ProcurementStatus`, `ProductionStatus` | Same exact class names in `domain/Status.js` |
| Managers | `DatabaseManager`, `PuDbContext`, `UserManager`, `FileManager` | `StateStore`, `UserManager`, `FileManager` (`core/`) |
| Services | `ComponentFlowService`, `ReservationService`, `WipService`, `StageConfigService` | Same exact class names in `services/` |
| Server | `BaseServer`, `HttpServer`, `HttpsServer` | `ServerClient` (`core/ServerClient.js`) |

## Responsibility Boundaries
- **Django ORM apps (`backend/apps/*/models.py`):** Database schema, constraints, and lightweight model properties only.
- **`backend/masar_core/domain/`:** Pure domain OOP classes, validation, state transitions, registries, and factories.
- **`backend/masar_core/managers/`:** Cross-cutting persistence (`DatabaseManager`), auth/RBAC/audit (`UserManager`), and PDF/CSV I/O (`FileManager`).
- **`backend/masar_core/services/`:** Domain orchestration services (`ComponentFlowService`, `WipService`, `StageConfigService`) keeping Django views thin.
- **`backend/masar_core/server/`:** HTTP and HTTPS WSGI server wrappers (`python -m backend.masar_core.server --protocol http|https`).
- **Django views (`backend/apps/identity/views/`, `backend/apps/*/views.py`):** Thin HTTP request parsing, auth checks via `UserManager`, delegation to `backend.masar_core`, and JSON responses.
- **Frontend `frontend/js/`:** Strictly mirror domain classes and types; keep reusable DOM logic inside `gui/`; keep page wiring inside `pages/`.

## Extension Checklists

### Adding a New Work Center Subtype
1. Add the enum value to `StageRole` in `backend/masar_core/domain/enums.py` AND `frontend/js/core/enums.js`.
2. Create `backend/masar_core/domain/work_centers/<role>.py` subclassing `WorkCenter`, register it in `WorkCenterFactory` (`backend/masar_core/domain/work_centers/__init__.py`), and re-export in `backend/masar_core/domain/__init__.py`.
3. Add the identically named class in `frontend/js/domain/WorkCenters.js` and register it in `WorkCenterFactory`.
4. Add unit tests in `tests/test_oop_architecture.py`.

### Adding a New Parameter Data Type
1. Add the enum value to `ParameterDataType` in both `enums.py` and `enums.js`.
2. Subclass `ParameterType` in `backend/masar_core/domain/parameter.py` and register in `ParameterTypeRegistry`.
3. Add the matching class in `frontend/js/domain/Parameter.js` and register in `ParameterTypeRegistry`.
4. Add input rendering/collection handling in `frontend/js/gui/ParameterFormView.js` and tests in `tests/test_oop_architecture.py`.

### Adding a New Widget
1. Subclass `Widget` in `backend/masar_core/domain/widgets.py` and register in `WidgetRegistry`.
2. Add the matching class in `frontend/js/domain/Widgets.js` and register in `WidgetRegistry`.
3. Render it inside `frontend/js/gui/WidgetDeckView.js` and verify in `tests/test_oop_architecture.py`.

### Adding a New Status Class or GUI Component / Page
1. Status classes: mirror in `backend/masar_core/domain/status.py` and `frontend/js/domain/Status.js`, expose via a `summary` key on the corresponding API response.
2. GUI components: subclass `GuiComponent` under `frontend/js/gui/<Name>.js` with explicit `.js` imports and zero global state.
3. Pages: create clean semantic `frontend/pages/<page>.html` (no inline handlers) with `<script type="module" src="js/pages/<Page>.js"></script>`, instantiate `AppHeaderNav` in `init()`, and run `bash scripts/run_ci.sh`.
