# Masar (مسار) - System Design Document

**System:** Masar Industrial Hardware Traceability & Manufacturing Execution Platform  
**Architecture Paradigm:** Django 5.2 + Django REST Framework + Modular Multi-PU Traceability Engine  
**Storage Engine:** Embedded SQLite WAL (`data/masar.db`) + Read-Only Base PU Template DB (`customization/defaults/pu_base_template.db`) + Local SOP PDF Store (`data/stage_instructions/`)  
**Current Release:** `v2.1.0-django`

---

## 1. Executive Architecture Summary

**Masar** (مسار, Arabic for *Path* or *Trajectory*) is a generic, multi-product industrial hardware traceability and manufacturing execution system (MES) engineered for high-assurance discrete hardware assembly, cleanroom operations, incoming quality assurance, and serialized component genealogy.

Masar is completely data-driven per **Production Unit (PU)**—supporting heterogeneous manufacturing lines (e.g., optical/QKD hardware, precision mechanical assemblies, electronics) in the same deployment without product-specific code coupling:

1. **Multi-Production-Unit Isolation & Generic Base Template**: Each Production Unit defines its own unit hierarchy, Master BoM, Recorded Parameters, users, Purchase Orders, and stock. Newly created PUs load a clean generic unit skeleton from a separate read-only template database (`pu_base_template.db`) with zero pre-loaded BoM or parameters, keeping the template immutable for future PUs.
2. **Two-Tier Manufacturing Hierarchy (Division & Work Center)**: Standardized **Divisions** (`DIVISION` — logical containers grouping child Work Centers) and **Work Centers** (`WORK_CENTER` — operational execution stations, either top-level or nested inside a Division), with explicit `StageRole` and `allow_drop_faulty` configuration.
3. **End-to-End Material Genealogy & Traced/Untraced BoM**: Supports individually serialized **Traced** components and batch/lot-tracked **Untraced** consumables (`batch_lot`, `po_number`, `quantity`), operator reservation locks, consumption lineage, parameter carry-forward, and incoming **Drop Faulty** quarantine.
4. **Role-Scoped Workstation Execution & Widgets**: Strict separation between administrative configuration/status oversight (`can_work = False`) and workstation execution (`can_work = True`). Operational widgets (`auto_tag_generator`, `tag_scanner`, `tag_printer`, and `instructions_pdf` slide viewer) load exclusively for assigned workstation operators.
5. **Atomic CSV Bulk Import & Stored-BoM Verification**: Bulk CSV uploads for Master BoM components, Recorded Parameters, and workstation Received BoM Lots (with strict row-by-row verification against stored Master BoM fields before any database write).

---

## 2. High-Level System Architecture

```mermaid
flowchart TB
    subgraph ClientLayer ["Client Layer (Masar Web Portal — Tailwind / Vanilla JS)"]
        UI_Landing["Public Landing & About Portal (index.html, about.html, traceability_bg.js)"]
        UI_TopNav["Global Top-Bar Navigation & Profile Menu (layout.js)"]
        UI_Pipeline["Production Units & Traceability Chain (pipeline.html, build.html, assembly.html)"]
        UI_Stage["Workstation Execution & Widgets Deck (stage.html, instructions.html)"]
        UI_Review["Read-Only Status Views (procurement.html, production.html, stock.html, parts.html)"]
        UI_Custom["Per-PU Customization Console (settings.html — Divisions & Work Centers, BoM, Parameters, CSV/PDF)"]
        UI_Admin["Team & Governance Management (admin_portal.js)"]
    end

    subgraph SecurityLayer ["Security & Authentication Layer"]
        AuthMW["MasarAuthMiddleware (masar_backend/middleware.py)"]
        TokenAuth["Expiring Bearer Token Validator (api_tokens)"]
        Bcrypt["Bcrypt Password Hasher & Session Revocation"]
        RBAC["Admin vs. Workstation Operator Guard (_user_can_work_in_stage)"]
    end

    subgraph DomainLayer ["Django REST API Applications (/api/v1/)"]
        App_Identity["identity: Auth, PUs, Users/Roles, Stages, Products, Genealogy, Drop Faulty, SOP Slides, Lot CSV, Audit, Public Contact"]
        App_Custom["customization: Per-PU Stage/BoM/Parameter CRUD, CSV Import Engine, SOP PDF Upload & Slide Renderer, Base Template Loader"]
        App_Part["part: Parts Catalog, Part Categories Tree, Engineering BomItems"]
        App_Stock["stock: Cleanroom Locations Tree, StockItems, StockTracking Audit"]
        App_Prod["production: BuildOrders, HardwareProductionUnits, Pairing, Rework, FAT"]
        App_Proc["procurement: Suppliers (Companies), PurchaseOrders, Line Receipts"]
    end

    subgraph PersistenceLayer ["Embedded Persistence & File Storage"]
        LiveDB[("Live SQLite WAL (data/masar.db)")]
        TemplateDB[("Read-Only Base PU Template (customization/defaults/pu_base_template.db)")]
        BootstrapDB[("Clean First-Run Bootstrap DB (customization/defaults/masar_default.db)")]
        PdfStore[("Workstation SOP PDFs & PNG Slides (data/stage_instructions/)")]
    end

    ClientLayer --> SecurityLayer
    SecurityLayer --> DomainLayer
    DomainLayer --> LiveDB
    App_Custom -. "Read-only (mode=ro) on PU create" .-> TemplateDB
    LiveDB -. "First-run copy if absent" .-> BootstrapDB
    App_Custom --> PdfStore
    App_Identity --> PdfStore
```

---

## 3. Component & Application Decomposition

The backend consists of **6 decoupled Django applications** registered in `masar_backend/settings.py` (the legacy `cards` app and `/dashboard` views have been removed; read-only status summary endpoints are served directly by their respective domain apps):

| Application | Primary Responsibility | Owned Models / Modules | Key API Endpoints |
| :--- | :--- | :--- | :--- |
| **`identity`** | Authentication, password/profile management, Production Unit lifecycle, Team/RBAC, pipeline stages, stage products & genealogy, reservation/consumption, drop faulty, received BoM lot CSV import, SOP PDF slide delivery, audit log, and public contact inquiries. | `ProductionUnit`, `TenantUser`, `UserRole`, `TrackingParameter`, `MasterBomComponent`, `PipelineStage`, `StageFinishedProduct`, `ApiToken`, `AuditEvent`, `ContactInquiry` | `/api/v1/identity/login`, `/api/v1/auth/me`, `/api/v1/auth/change-password`, `/api/v1/auth/production-units`, `/api/v1/auth/production-units/{pu_id}/stages`, `/api/v1/auth/production-units/{pu_id}/stages/{stage_key}/products`, `/api/v1/auth/production-units/{pu_id}/stages/{stage_key}/import-bom-lot-csv`, `/api/v1/auth/production-units/{pu_id}/stages/{stage_key}/instructions-pdf/slides`, `/api/v1/public/contact` |
| **`customization`** | Per-PU configuration of Divisions/Work Centers, Master BoM, Recorded Parameters, workstation widgets, SOP PDF upload/rendering (`instructions_pdf.py`), atomic CSV import/validation (`csv_import.py`), and read-only base PU template provisioning. | Operates on `identity` models; owns `csv_import.py`, `instructions_pdf.py`, and `defaults/pu_base_template.db` | `/api/v1/settings/stages`, `/api/v1/settings/stages/reorder`, `/api/v1/settings/stages/{stage_id}/instructions-pdf`, `/api/v1/settings/bom-components`, `/api/v1/settings/bom-components/import-csv`, `/api/v1/settings/component-properties`, `/api/v1/settings/component-properties/import-csv` |
| **`part`** | Engineering parts catalog, hierarchical part categories, and multi-level engineering BoM items with SHA-256 checksums. | `PartCategory`, `Part`, `BomItem` | `/api/v1/parts`, `/api/v1/parts/categories`, `/api/v1/parts/{id}/bom` |
| **`stock`** | Physical inventory by Production Unit, hierarchical storage locations, serialized/lot tracking, reorder points, and stock audit history. | `StockLocation`, `StockItem`, `StockTracking` | `/api/v1/stock/items`, `/api/v1/stock/locations`, `/api/v1/cards/stock` |
| **`production`** | Hardware execution register, build orders, paired unit tracking, rework logs, deviations, and status summary aggregation. | `BuildOrder`, `ProductionUnit` (`hardware_production_units`) | `/api/v1/production/units`, `/api/v1/production/pair`, `/api/v1/production/build-orders`, `/api/v1/cards/production-status` |
| **`procurement`** | Supplier/manufacturer directory, PU-scoped Purchase Orders, line-item fulfillment tracking, and receiving updates. | `Company`, `PurchaseOrder` | `/api/v1/procurement/orders`, `/api/v1/procurement/suppliers`, `/api/v1/cards/procurement` |

---

## 4. Database & Domain Architecture

### 4.1. Multi-Database & Storage Separation

Masar separates runtime operational data from reusable templates and binary SOP documents:

| Artifact | Path | Access Mode | Purpose |
| :--- | :--- | :--- | :--- |
| **Live Operational DB** | `data/masar.db` (SQLite WAL) | Read/Write | Stores all Production Units, users, tokens, stages, BoM, parameters, stage products, stock, POs, audit events, and inquiries. |
| **Clean Bootstrap DB** | `customization/defaults/masar_default.db` | Read-Only Copy | Copied to `data/masar.db` on first startup if `data/masar.db` does not exist. Contains **0 user accounts** and **0 finished products**. |
| **Base PU Template DB** | `customization/defaults/pu_base_template.db` | Strictly Read-Only (`mode=ro`) | Immutable blueprint containing 1 generic **Division** (`INCOMING`) and 7 **Work Centers** (`UNIT-01.01..03`, `UNIT-02..05`) with **0 Master BoM items** and **0 Recorded Parameters**. Loaded once when creating a new PU; never mutated by runtime customizations and never re-injected on `GET` calls. |
| **SOP PDF & Slide Store** | `data/stage_instructions/<pu_id>/` | Read/Write | Stores validated stage SOP PDFs (`<stage_id>.pdf`, max 25 MB) and cached PNG slide renders (`<stage_id>_slides/slide-*.png` via `pdftoppm`). |

### 4.2. Entity-Relationship Diagram (`data/masar.db`)

```mermaid
erDiagram
    org_production_units ||--o{ pu_pipeline_stages : configures
    org_production_units ||--o{ pu_tracking_parameters : scopes
    org_production_units ||--o{ master_bom_components : catalogs
    org_production_units ||--o{ pu_stage_finished_products : tracks
    org_production_units ||--o{ user_roles : grants
    org_production_units ||--o{ stock_items : owns
    org_production_units ||--o{ purchase_orders : procures
    org_production_units ||--o{ hardware_production_units : registers

    users ||--o{ user_roles : assigned
    users ||--o{ api_tokens : authenticates

    part_categories ||--o{ part_categories : parent_child
    part_categories ||--o{ parts : classifies
    parts ||--o{ bom_items : defines_children
    parts ||--o{ stock_items : instantiates
    parts ||--o{ build_orders : schedules

    stock_locations ||--o{ stock_locations : parent_child
    stock_locations ||--o{ stock_items : stores
    stock_items ||--o{ stock_tracking : logs

    companies ||--o{ purchase_orders : supplies
    build_orders ||--o{ hardware_production_units : produces
```

### 4.3. Complete Table Reference (20 Domain Tables)

#### Identity, Governance & Traceability Execution (`identity`)
| Table Name | Django Model | Key Columns & Constraints |
| :--- | :--- | :--- |
| `org_production_units` | `ProductionUnit` | `id` (UUID PK), `code` (unique), `name`, `description`, `custom_roles` (JSON), `created_at` |
| `users` | `TenantUser` | `id` (UUID PK), `email` (unique), `password_hash` (bcrypt), `full_name`, `role`, `is_server_admin`, `is_active`, `last_login_at` |
| `user_roles` | `UserRole` | `id` (PK), `user_id` (FK), `production_unit_id` (FK), `role` (`PU_ADMIN`, `Operator:<stage_key>`, etc.); unique `(user, role, production_unit)` |
| `api_tokens` | `ApiToken` | `id` (UUID PK), `token` (unique), `user_id` (FK), `is_server_admin`, `expires_at`, `created_at` |
| `pu_pipeline_stages` | `PipelineStage` | `id` (UUID PK), `production_unit_id` (FK), `stage_key`, `name`, `sequence_num`, `unit_category` (`DIVISION` / `WORK_CENTER` via `WorkUnitCategory`), `parent_stage_key` (parent Division key for nested Work Centers), `stage_role` (`INTAKE`, `INCOMING_INSPECTION`, `STORE`, `BUILD`, `TEST`, `PACKAGE`, `RELEASE`, `GENERAL`), `allow_drop_faulty`, `source_stages` (JSON), `output_product_code`, `output_product_name`, `output_items` (JSON), `assigned_parameters` (JSON), `mutable_parameters` (JSON), `intermediate_statuses` (JSON), `enabled_widgets` (JSON), `instructions_pdf_path`, `instructions_pdf_name`, `instructions_pdf_size`, `instructions_pdf_updated_at`, `instructions_pdf_uploaded_by`; unique `(production_unit, stage_key)` |
| `master_bom_components` | `MasterBomComponent` | `id` (UUID PK), `production_unit_id` (FK), `component_id`, `component_name`, `category`, `supplier`, `unit`, `description`, `specifications` (JSON), `is_traceable` (bool), `is_active`; unique `(production_unit, component_id)` |
| `pu_tracking_parameters` | `TrackingParameter` (`ComponentPropertyDefinition`) | `id` (UUID PK), `production_unit_id` (FK), `param_key`, `name`, `param_type` (`COMPONENT_PROPERTY` / `STAGE`), `data_type` (`TEXT`, `NUMERIC`, `BOOLEAN`, `SELECT`), `unit`, `options` (JSON), `default_value`, `is_required`, `is_critical`, `description`; unique `(production_unit, param_key, param_type)` |
| `pu_stage_finished_products` | `StageFinishedProduct` | `id` (UUID PK), `production_unit_id` (FK), `stage_key`, `serial_number` (unique), `product_code`, `product_name`, `status` (`AVAILABLE`, `CONSUMED`, `DROPPED`, etc.), `inspection_status` (`OK`, `FAULTY`), `defect_reason`, `component_origin`, `immutable_fields` (JSON), `bom_components` (JSON), `parameter_values` (JSON), `reserved_by`, `reserved_by_name`, `reserved_for_stage`, `reserved_at`, `consumed_by_product_id`, `consumed_in_stage`, `consumed_at`, `created_by`, `created_at` |
| `audit_events` | `AuditEvent` | `id` (UUID PK), `actor`, `action`, `entity_type`, `entity_id`, `production_unit_id`, `details` (JSON), `created_at` |
| `contact_inquiries` | `ContactInquiry` | `id` (UUID PK), `full_name`, `email`, `organization`, `phone`, `interest`, `message`, `created_at` |

#### Parts, Stock, Procurement & Hardware Register (`part`, `stock`, `procurement`, `production`)
| Table Name | Django Model | Key Columns & Purpose |
| :--- | :--- | :--- |
| `part_categories` | `PartCategory` | Hierarchical tree (`parent_id` self-FK, `name`, `path`, `default_location`) |
| `parts` | `Part` | Engineering catalog (`ipn` unique, `name`, `revision`, `category_id`, `is_assembly`, `is_component`, `units`, `minimum_stock`, `parameters` JSON) |
| `bom_items` | `BomItem` | Multi-level part BoM links (`part_id`, `sub_part_id`, `parent_bom_item_id`, `item_code`, `quantity`, `is_critical_path`, `checksum_sha256`) |
| `stock_locations` | `StockLocation` | Hierarchical warehouse/cleanroom locations (`parent_id`, `name`, `path`) |
| `stock_items` | `StockItem` | PU-scoped inventory (`production_unit_id`, `part_id`, `item_code` unique, `quantity_on_hand`, `quantity_allocated`, `reorder_point`, `batch_lot_number`, `location_id`, `is_serialized`, `serial_numbers` JSON, `status`) |
| `stock_tracking` | `StockTracking` | Stock movement audit trail (`stock_item_id`, `change_type`, `quantity_delta`, `notes`, `timestamp`) |
| `companies` | `Company` | Supplier/manufacturer directory (`name` unique, `is_supplier`, `is_manufacturer`, `is_customer`, contact info) |
| `purchase_orders` | `PurchaseOrder` | PU-scoped vendor orders (`production_unit_id`, `po_number` unique, `supplier_id`, `status`, `total_amount`, `currency`, `items` JSON with ordered/received quantities) |
| `build_orders` | `BuildOrder` | Manufacturing run records (`reference` unique, `part_id`, `title`, `quantity`, `status`, `target_date`, `completed_date`) |
| `hardware_production_units` | `ProductionUnit` (`production`) | Unit-level hardware passport (`production_unit_id`, `serial_number` unique, `unit_type`, `system_set_id`, `paired_peer_serial`, `product_baseline`, revisions, `deviations`, `rework_history`, `inspection_records`, `test_executions`, `release_status`, `build_order_id`) |

---

## 5. Core Operational Workflows

### 5.1. Division & Work Center Hierarchy and Material Lineage
- **Division (`WorkUnitCategory.DIVISION`)**: Logical container grouping sequential or parallel child Work Centers (e.g., *Incoming Receiving & QC*, *Core Sub-Assemblies*, *Quality Assurance*). Strictly holds empty `enabled_widgets`, `assigned_parameters`, `bom_inputs`, `source_stages`, and `output_items`.
- **Work Center (`WorkUnitCategory.WORK_CENTER`)**: Operational execution station, either top-level (`parent_stage_key == ''`) or grouped inside a Division (`parent_stage_key == '<DIVISION_KEY>'`).
- **First Work Center**: Automatically resolved as the lowest-sequence Work Center in a PU (`_get_first_work_center_key`). Pulls inputs directly from the PU's `MasterBomComponent` catalog.
- **Traced vs. Untraced Components**:
  - **Traced (`is_traceable = True`)**: Individually serialized (`1` `StageFinishedProduct` per physical unit), supports unique serial tags, parent-child genealogy binding (`bom_components`), and parameter carry-forward.
  - **Untraced (`is_traceable = False`)**: Tracked strictly by `batch_lot`, `po_number`, and `quantity` with a deterministic batch key.
- **Downstream Assembly & Concurrency Safety**: Downstream units pull `AVAILABLE` outputs from `source_stages`, acquire operator reservation locks (`POST .../reserve/<product_id>`) while working, and atomically mark inputs `CONSUMED` (`consumed_by_product_id`, `consumed_in_stage`, `consumed_at`) when recording the assembled output.
- **Incoming Inspection Drop Faulty**: On stages with `allow_drop_faulty = True` (or `INCOMING_INSPECTION` role), assigned operators can drop faulty components (`POST .../drop`), isolating them from downstream flow while preserving an immutable `AuditEvent`.

### 5.2. Workstation Widgets & PDF Work Instructions
Widgets are configured per operational unit in Customization (`enabled_widgets` JSON) and delivered strictly to assigned workstation operators (`can_work = True`):
- **`auto_tag_generator`**: Sequential unique ID generator with configurable prefix, digit width, and optional date stamp.
- **`tag_scanner`**: Barcode/QR lookup verifying scanned tags against stage BoM and available inputs.
- **`tag_printer`**: Printable QR + barcode labels (`standard_sticker`, `compact_qr`, `shipping_label`).
- **`instructions_pdf`**: Admins upload a stage SOP PDF (`.pdf`, max 25 MB, `%PDF-` signature validated) in Customization; the backend stores it under `data/stage_instructions/<pu_id>/<stage_id>.pdf` and renders slide PNGs via `pdftoppm`. Assigned operators launch the dedicated slide viewer (`/instructions`) with **First Slide**, **Back**, and **Next** navigation (plus direct PDF download fallback).

### 5.3. Atomic CSV Bulk Import & Stored-BoM Verification
Implemented in `customization/csv_import.py`:
1. **Master BoM Components CSV** (`POST /api/v1/settings/bom-components/import-csv`): Upserts PU-scoped `MasterBomComponent` records after full-file validation.
2. **Recorded Parameters CSV** (`POST /api/v1/settings/component-properties/import-csv`): Upserts PU-scoped `TrackingParameter` (`COMPONENT_PROPERTY`) definitions, validating `data_type`, `SELECT` options, and `default_value`.
3. **Received BoM Lot CSV** (`POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/import-bom-lot-csv`): Restricted to assigned intake workstation operators. Strictly verifies every row against the PU's stored `MasterBomComponent` (`component_id` existence, `component_name`, `is_traceable`, plus `category`, `unit`, `supplier`, `description` when included), traced/untraced serial rules, and parameter types/options. Any mismatch rejects the entire file atomically (`HTTP 400`) with row, component, and field error details. Valid files create new lots/serials or update matching existing received lots in place.

*(See `README.md` for full column specifications and CSV examples.)*

---

## 6. Security & Governance Architecture

1. **Zero Hardcoded Credentials**: No admin account is hardcoded in source code or `masar_default.db`. On server startup (`manage.py runserver`), `identity.seed.ensure_admin_account_interactive()` checks `users` for an active Server Admin and prompts interactively on the terminal to create one if none exists.
2. **Authentication (`MasarAuthMiddleware`)**:
   - Passwords hashed with **bcrypt** (`rounds=10`).
   - Login (`POST /api/v1/identity/login`) issues a Bearer token persisted in `api_tokens` with configurable TTL (`API_TOKEN_TTL_HOURS`, default 168h).
   - Invalid, expired, or revoked Bearer tokens never fall back to dev-bypass (`auth_mode = 'invalid-token'`).
   - Dev-bypass (`X-Bypass-Token`) is strictly gated on `AUTH_BYPASS_ENABLED` (disabled in production).
   - Self-service **Change Password** (`POST /api/v1/auth/change-password`) is available to all authenticated users (including admins) and revokes all other active sessions.
3. **Strict Role Separation**:
   - **Server Super Admin (`is_server_admin = True`)**: Full control over Production Units, global team governance, and customization; **read-only on workstations** (`can_work = False`, `enabled_widgets = {}`).
   - **Production Unit Admin (`PU_ADMIN`)**: Configures units, BoM, parameters, SOP PDFs, and team assignments for their PU; **read-only on workstations** (`403 Forbidden` on workstation mutations).
   - **Workstation Operator (`Operator:<stage_key>`)**: Authorized to execute work, use enabled widgets, view SOP PDF slides, drop faulty components, and upload received BoM lot CSVs strictly on their assigned stage(s).

---

## 7. Frontend Architecture & Navigation

All UI pages are served as lightweight HTML + Tailwind CSS + modular vanilla JavaScript via `masar_backend/urls.py` and `web/js/api.js`:

- **Public Entry (`index.html`, `about.html`)**: Blurred Masar Navy Blue animated canvas (`traceability_bg.js`) with **About** (product overview & contact form → `POST /api/v1/public/contact`) and **Trace** (opaque login card).
- **Global Top-Bar Navigation (`layout.js`)**: Single unified top navigation bar across all authenticated pages featuring:
  - **Production Units** menu listing accessible PUs, expanding on hover to PU-scoped links: **Procurement**, **Production Status**, **Stock**, and **Units** (Traceability Chain).
  - **User Menu** with Profile modal (email, username, allowed PUs, Change Password) and Logout.
- **Status Review Pages (Read-Only)**: `procurement.html`, `production.html` (Final Products released/passed summary + expandable Work Centers Status table), and `stock.html`, each with a PU selector dropdown.
- **Customization Workspace (`settings.html`)**: 3-section interface scoped per PU — **Divisions & Work Centers**, **Bill of Materials** (expandable Traced/Untraced lists + CSV upload), and **Recorded Parameters** (expandable list + CSV upload).
- **Workstation & Slide Viewer (`pipeline.html`, `stage.html`, `instructions.html`)**: Interactive traceability chain, workstation registry with widgets deck, drop-faulty controls, BoM lot CSV upload, and standalone SOP PDF slide viewer.
