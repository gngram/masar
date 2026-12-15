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

---

## CSV Upload Specifications

Masar supports atomic CSV bulk uploads (UTF-8 `.csv`, up to 5 MB) for configuring Master BoM components, defining Recorded Parameters, and recording/updating received BoM lots at incoming receiving workstations. If any row fails validation, **no partial changes are saved** and detailed row-by-row errors are returned.

---

### 1. Master BoM Components CSV
**UI Location:** `Customization → Bill of Materials → Upload CSV`  
**API Endpoint:** `POST /api/v1/settings/bom-components/import-csv` (`multipart/form-data`: `file`, `pu_id`)

| Column | Required | Type / Allowed Values | Default | Description |
| :--- | :---: | :--- | :--- | :--- |
| `component_id` | **Yes** | Text (max 64 chars, unique in CSV & PU) | — | Unique component code/part number. Existing IDs in the PU are updated. |
| `component_name` | **Yes** | Text (max 255 chars) | — | Human-readable component name. |
| `category` | No | Text (max 128 chars) | `""` | Component category (e.g., `Mechanical`, `Electronics`, `Consumable`). |
| `is_traceable` | No | `true`/`false`, `yes`/`no`, `1`/`0`, `traced`/`untraced` | `true` | `true` for individually serialized parts; `false` for batch/lot consumables. |
| `unit` | No | Text (max 32 chars) | `PCS` | Unit of measure (e.g., `PCS`, `ML`, `G`, `M`). |
| `supplier` | No | Text (max 255 chars) | `""` | Preferred OEM or vendor name. |
| `description` | No | Text | `""` | Technical specification or notes. |
| `is_active` | No | `true`/`false`, `yes`/`no`, `1`/`0` | `true` | Marks component active in Master BoM. |

**Example (`master_bom.csv`):**
```csv
component_id,component_name,category,is_traceable,unit,supplier,description,is_active
PEN-RAW-NIB,Tungsten-Carbide Nib Tip (0.7mm),Precision Tip,true,PCS,SwissTip Precision AG,0.7mm tungsten-carbide ball socket nib tip,true
PEN-CON-INK,Archival Blue Ballpoint Ink (Bulk),Consumable,false,ML,KromaChem Inks GmbH,ISO 12757-2 oil-based archival blue ink,true
```

---

### 2. Recorded Parameters CSV
**UI Location:** `Customization → Recorded Parameters → Upload CSV`  
**API Endpoint:** `POST /api/v1/settings/component-properties/import-csv` (`multipart/form-data`: `file`, `pu_id`)

| Column | Required | Type / Allowed Values | Default | Description |
| :--- | :---: | :--- | :--- | :--- |
| `property_key` *(alias: `param_key`)* | **Yes** | Lowercase `a-z`, `0-9`, `_` (max 64 chars, unique in CSV) | — | Unique machine key for the parameter within the Production Unit. |
| `property_name` *(alias: `name`)* | **Yes** | Text (max 128 chars) | — | Display label shown in workstations and reports. |
| `data_type` | No | `TEXT`, `NUMERIC`, `BOOLEAN`, `SELECT`, `RADIO`, `PDF` | `TEXT` | Data validation type enforced during parameter entry (`RADIO` renders tickable single-choice options; `PDF` allows attaching a `.pdf` document up to 25 MB to components). |
| `unit` | No | Text (max 64 chars) | `""` | Engineering unit (e.g., `mg`, `mm`, `N`, `dB`). |
| `options` | Conditional | Pipe-separated `\|` list (e.g., `analyzing\|working\|ready`) | `""` | **Required when `data_type` is `SELECT` or `RADIO`** (at least 1 option). |
| `default_value` | No | Text (max 255 chars) | `""` | Default value; if `SELECT`/`RADIO` and non-empty, must be one of `options`. |
| `is_required` | No | `true`/`false`, `yes`/`no`, `1`/`0` | `false` | Whether operators must record this parameter. |
| `is_critical` | No | `true`/`false`, `yes`/`no`, `1`/`0` | `false` | Flags parameter as quality-critical. |
| `description` | No | Text | `""` | Measurement guidance or acceptance criteria. |

**Example (`recorded_parameters.csv`):**
```csv
property_key,property_name,data_type,unit,options,default_value,is_required,is_critical,description
ink_fill_weight_mg,Ink Fill Weight,NUMERIC,mg,,,true,true,Target net ink weight 650-700 mg
physical_condition,Physical Condition,SELECT,,OK|Damaged,OK,true,true,Visual condition at incoming inspection
work_status,Work Status,RADIO,,analyzing|working|ready,analyzing,true,false,Tick current unit processing status
mill_cert_pdf,Mill Certificate (PDF),PDF,,,,false,true,Attach supplier mill certificate or CoC PDF
grease_seal_ok,Silicone Grease Seal Verified,BOOLEAN,,,,true,true,Confirm bubble-free anti-backflow grease plug
```

---

### 3. Received BoM Lot CSV (Work Center Intake & Strict BoM Verification)
**UI Location:** `Incoming / Receiving Work Center (First Work Center) → Upload BoM Lot CSV`  
**API Endpoint:** `POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/import-bom-lot-csv` (`multipart/form-data`: `file`)  
**Access Control:** Only operators assigned to the receiving/intake Work Center can upload (admins are read-only on workstations).

Every row is **strictly verified against the Production Unit's stored Master BoM** before any record is created or updated. If any component does not exist in Master BoM or any BoM field disagrees with the stored BoM definition, the entire upload is rejected with exact row, component, and field error details.

| Column | Required | BoM Verification / Validation Rule | Description |
| :--- | :---: | :--- | :--- |
| `component_id` | **Yes** | Must exist as an active component in the PU's stored Master BoM. | Master BoM Component ID. |
| `component_name` | **Yes** | Must match stored `MasterBomComponent.component_name` (case-insensitive). | Verified component name. |
| `is_traceable` | **Yes** | Must be valid boolean and match stored `MasterBomComponent.is_traceable`. | Verified traceability flag (`true`/`false`). |
| `po_number` | **Yes** | Non-empty string. | Supplier Purchase Order reference. |
| `batch_lot` | **Yes** | Non-empty string. | Manufacturer batch or lot number. |
| `quantity` | **Yes** | Positive number (`> 0`); must be a whole integer (`>= 1`) for traced components. | Quantity received in this lot. |
| `category` | No | If included & non-empty, must match stored `MasterBomComponent.category`. | Optional BoM cross-check column. |
| `unit` | No | If included & non-empty, must match stored `MasterBomComponent.unit`. | Optional BoM cross-check column. |
| `supplier` | No | If included & non-empty, must match stored `MasterBomComponent.supplier`. | Optional BoM cross-check column. |
| `description` | No | If included & non-empty, must match stored `MasterBomComponent.description`. | Optional BoM cross-check column. |
| `serial_number` | No | **Traced:** Optional (auto-generated if blank); if supplied, count must equal `quantity` (pipe-separated `\|` for multiple) and must not conflict with another stage/PU/component. **Untraced:** Must be blank. | Unique serial number(s) for traced items; matching existing SN in the same stage updates that record. |
| `physical_condition` | No | `OK` or `Damaged` (default `OK`). | `Damaged` automatically flags `inspection_status = FAULTY`. |
| `defect_reason` | No | Text. | Defect description when `physical_condition` is `Damaged`. |
| `manufacturer` | No | Text (defaults to stored BoM `supplier`). | OEM / manufacturer recorded on the received lot. |
| `coc_received` | No | `YES`, `NO`, or `NA`. | Certificate of Compliance received flag. |
| *Additional PU Parameter columns* | No | Validated against the PU's `TrackingParameter` `data_type` and `options`. | Any extra recorded parameter key defined for the PU. |

**Update vs. Create Behavior:**
- **Untraced components (`is_traceable = false`)**: If a received lot already exists in this stage with the same `component_id`, `batch_lot`, and `po_number`, its `quantity` and inspection status are updated; otherwise a new lot record is created.
- **Traced components (`is_traceable = true`)**: If a supplied `serial_number` already exists in this stage for the same `component_id`, its lot metadata and parameters are updated; otherwise new serialized records are created (1 per unit of `quantity`).

**Example (`received_bom_lot.csv`):**
```csv
component_id,component_name,is_traceable,category,unit,po_number,batch_lot,quantity,serial_number,physical_condition,coc_received
PEN-RAW-NIB,Tungsten-Carbide Nib Tip (0.7mm),true,Precision Tip,PCS,PO-PEN-2026-001,LOT-NIB-01,2,NIB-SN-001|NIB-SN-002,OK,YES
PEN-CON-INK,Archival Blue Ballpoint Ink (Bulk),false,Consumable,ML,PO-PEN-2026-001,LOT-INK-01,500,,OK,YES
```
