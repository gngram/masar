"""CSV parsing and strict validation helpers for:
1. Master BoM Components import
2. Recorded Parameters (ComponentPropertyDefinition) import
3. Received BoM Lot import & update (with strict verification against stored Master BoM)
"""
import csv
import io
import re

MAX_CSV_BYTES = 5 * 1024 * 1024  # 5 MB limit

TRUE_VALUES = {'true', '1', 'yes', 'y', 'traced', 'traceable'}
FALSE_VALUES = {'false', '0', 'no', 'n', 'untraced', 'non-traceable', 'non_traceable'}
VALID_PARAM_TYPES = {'TEXT', 'NUMERIC', 'BOOLEAN', 'SELECT', 'RADIO', 'PDF'}


def parse_bool_strict(raw, default=None):
    """Parse a boolean string strictly. Returns (bool_val, error_msg)."""
    text = str(raw if raw is not None else '').strip()
    if text == '':
        if default is not None:
            return default, None
        return None, "Value is required (expected true/false or yes/no)."
    low = text.lower()
    if low in TRUE_VALUES:
        return True, None
    if low in FALSE_VALUES:
        return False, None
    return None, f"Invalid boolean value '{text}' (expected true/false, yes/no, or 1/0)."


def normalize_header(col_name: str) -> str:
    """Normalize CSV header column name to lowercase underscore key."""
    s = str(col_name or '').strip().lstrip('\ufeff').lower()
    s = re.sub(r'[\s\-/]+', '_', s)
    s = re.sub(r'[^a-z0-9_]', '', s)
    return s.strip('_')


def read_uploaded_csv(request):
    """Extract and parse a CSV file (multipart 'file') or raw 'csv_text' from DRF request.

    Returns: (headers_list, rows_list_of_(row_num, normalized_dict), error_message)
    """
    uploaded = request.FILES.get('file') if hasattr(request, 'FILES') else None
    raw_text = None

    if uploaded is not None:
        fname = (getattr(uploaded, 'name', '') or '').strip().lower()
        if fname and not fname.endswith('.csv'):
            return None, None, "Only CSV (.csv) files are allowed."
        raw_bytes = uploaded.read()
        if not raw_bytes:
            return None, None, "Uploaded CSV file is empty."
        if len(raw_bytes) > MAX_CSV_BYTES:
            return None, None, "CSV file exceeds the maximum allowed size of 5 MB."
        try:
            raw_text = raw_bytes.decode('utf-8-sig')
        except UnicodeDecodeError:
            try:
                raw_text = raw_bytes.decode('latin-1')
            except Exception:
                return None, None, "Unable to decode CSV file. Please save it as UTF-8 CSV."
    else:
        csv_text = request.data.get('csv_text') if hasattr(request, 'data') and isinstance(request.data, dict) else None
        if csv_text is None:
            return None, None, "A CSV file ('file') is required."
        raw_text = str(csv_text)
        if not raw_text.strip():
            return None, None, "CSV content is empty."
        if len(raw_text.encode('utf-8')) > MAX_CSV_BYTES:
            return None, None, "CSV content exceeds the maximum allowed size of 5 MB."

    # Strip NUL bytes check
    if '\x00' in raw_text:
        return None, None, "Invalid CSV file: binary content detected."

    reader = csv.reader(io.StringIO(raw_text, newline=''))
    try:
        raw_headers = next(reader)
    except StopIteration:
        return None, None, "CSV file has no header row."

    norm_headers = [normalize_header(h) for h in raw_headers]
    if not any(norm_headers):
        return None, None, "CSV header row is empty."

    rows = []
    for row_idx, raw_row in enumerate(reader, start=2):
        # Skip completely blank lines
        if not any(str(cell or '').strip() for cell in raw_row):
            continue
        row_dict = {}
        for col_idx, key in enumerate(norm_headers):
            if not key:
                continue
            val = raw_row[col_idx] if col_idx < len(raw_row) else ''
            row_dict[key] = str(val or '').strip()
        rows.append((row_idx, row_dict))

    if not rows:
        return norm_headers, [], "CSV file contains a header row but no data rows."

    return norm_headers, rows, None


def validate_bom_components_csv(headers, rows):
    """Validate CSV rows for Master BoM Components import.

    Required columns: component_id, component_name
    Optional columns: category, is_traceable, unit, supplier, description, is_active
    Returns: (validated_items, errors)
    """
    header_set = set(headers)
    required_cols = ['component_id', 'component_name']
    missing_cols = [c for c in required_cols if c not in header_set]
    if missing_cols:
        return [], [{
            "row": 1,
            "field": ", ".join(missing_cols),
            "error": f"Missing required CSV column(s): {', '.join(missing_cols)}. Required columns: component_id, component_name.",
        }]

    errors = []
    validated = []
    seen_ids = {}

    for row_num, row in rows:
        comp_id = row.get('component_id', '').strip()
        comp_name = row.get('component_name', '').strip()

        if not comp_id:
            errors.append({"row": row_num, "component_id": "", "field": "component_id", "error": "component_id is required."})
        elif len(comp_id) > 64:
            errors.append({"row": row_num, "component_id": comp_id, "field": "component_id", "error": "component_id cannot exceed 64 characters."})
        elif comp_id.upper() in seen_ids:
            errors.append({
                "row": row_num,
                "component_id": comp_id,
                "field": "component_id",
                "error": f"Duplicate component_id '{comp_id}' in CSV (first seen on row {seen_ids[comp_id.upper()]}).",
            })
        else:
            seen_ids[comp_id.upper()] = row_num

        if not comp_name:
            errors.append({"row": row_num, "component_id": comp_id, "field": "component_name", "error": "component_name is required."})
        elif len(comp_name) > 255:
            errors.append({"row": row_num, "component_id": comp_id, "field": "component_name", "error": "component_name cannot exceed 255 characters."})

        category = row.get('category', '').strip()
        if len(category) > 128:
            errors.append({"row": row_num, "component_id": comp_id, "field": "category", "error": "category cannot exceed 128 characters."})

        unit = row.get('unit', '').strip() or 'PCS'
        if len(unit) > 32:
            errors.append({"row": row_num, "component_id": comp_id, "field": "unit", "error": "unit cannot exceed 32 characters."})

        supplier = row.get('supplier', '').strip()
        if len(supplier) > 255:
            errors.append({"row": row_num, "component_id": comp_id, "field": "supplier", "error": "supplier cannot exceed 255 characters."})

        is_traceable, err_tr = parse_bool_strict(row.get('is_traceable', ''), default=True)
        if err_tr:
            errors.append({"row": row_num, "component_id": comp_id, "field": "is_traceable", "error": err_tr})

        is_active, err_act = parse_bool_strict(row.get('is_active', ''), default=True)
        if err_act:
            errors.append({"row": row_num, "component_id": comp_id, "field": "is_active", "error": err_act})

        validated.append({
            "component_id": comp_id,
            "component_name": comp_name,
            "category": category,
            "unit": unit,
            "supplier": supplier,
            "description": row.get('description', '').strip(),
            "is_traceable": bool(is_traceable) if is_traceable is not None else True,
            "is_active": bool(is_active) if is_active is not None else True,
        })

    return ([] if errors else validated), errors


def validate_parameters_csv(headers, rows):
    """Validate CSV rows for Recorded Parameters (ComponentPropertyDefinition) import.

    Required columns: property_key (or param_key), property_name (or name)
    Optional columns: data_type, unit, options, default_value, is_required, is_critical, description
    Returns: (validated_items, errors)
    """
    header_set = set(headers)
    key_col = 'property_key' if 'property_key' in header_set else ('param_key' if 'param_key' in header_set else None)
    name_col = 'property_name' if 'property_name' in header_set else ('name' if 'name' in header_set else None)

    missing = []
    if not key_col:
        missing.append('property_key')
    if not name_col:
        missing.append('property_name')
    if missing:
        return [], [{
            "row": 1,
            "field": ", ".join(missing),
            "error": f"Missing required CSV column(s): {', '.join(missing)}. Required columns: property_key, property_name.",
        }]

    errors = []
    validated = []
    seen_keys = {}

    for row_num, row in rows:
        raw_key = row.get(key_col, '').strip()
        pkey = re.sub(r'\s+', '_', raw_key.lower())
        pname = row.get(name_col, '').strip()

        if not pkey:
            errors.append({"row": row_num, "property_key": "", "field": key_col, "error": "property_key is required."})
        elif len(pkey) > 64:
            errors.append({"row": row_num, "property_key": pkey, "field": key_col, "error": "property_key cannot exceed 64 characters."})
        elif not re.match(r'^[a-z0-9_]+$', pkey):
            errors.append({"row": row_num, "property_key": pkey, "field": key_col, "error": f"property_key '{raw_key}' must contain only letters, digits, and underscores."})
        elif pkey in seen_keys:
            errors.append({
                "row": row_num,
                "property_key": pkey,
                "field": key_col,
                "error": f"Duplicate property_key '{pkey}' in CSV (first seen on row {seen_keys[pkey]}).",
            })
        else:
            seen_keys[pkey] = row_num

        if not pname:
            errors.append({"row": row_num, "property_key": pkey, "field": name_col, "error": "property_name is required."})
        elif len(pname) > 128:
            errors.append({"row": row_num, "property_key": pkey, "field": name_col, "error": "property_name cannot exceed 128 characters."})

        raw_dtype = row.get('data_type', '').strip().upper() or 'TEXT'
        if raw_dtype not in VALID_PARAM_TYPES:
            errors.append({
                "row": row_num,
                "property_key": pkey,
                "field": "data_type",
                "error": f"Invalid data_type '{raw_dtype}'. Allowed values: TEXT, NUMERIC, BOOLEAN, SELECT, RADIO, PDF.",
            })

        unit = row.get('unit', '').strip()
        if len(unit) > 64:
            errors.append({"row": row_num, "property_key": pkey, "field": "unit", "error": "unit cannot exceed 64 characters."})

        raw_opts = row.get('options', '').strip()
        options_list = []
        if raw_opts:
            sep = '|' if '|' in raw_opts else (';' if ';' in raw_opts else ',')
            options_list = [o.strip() for o in raw_opts.split(sep) if o.strip()]

        if raw_dtype in ('SELECT', 'RADIO') and not options_list:
            errors.append({
                "row": row_num,
                "property_key": pkey,
                "field": "options",
                "error": f"{raw_dtype} parameters require at least one option (pipe-separated, e.g. analyzing|working|ready).",
            })

        default_val = row.get('default_value', '').strip()
        if len(default_val) > 255:
            errors.append({"row": row_num, "property_key": pkey, "field": "default_value", "error": "default_value cannot exceed 255 characters."})
        elif raw_dtype in ('SELECT', 'RADIO') and default_val and options_list and default_val not in options_list:
            errors.append({
                "row": row_num,
                "property_key": pkey,
                "field": "default_value",
                "error": f"default_value '{default_val}' must be one of options: {', '.join(options_list)}.",
            })

        is_req, err_req = parse_bool_strict(row.get('is_required', ''), default=False)
        if err_req:
            errors.append({"row": row_num, "property_key": pkey, "field": "is_required", "error": err_req})

        is_crit, err_crit = parse_bool_strict(row.get('is_critical', ''), default=False)
        if err_crit:
            errors.append({"row": row_num, "property_key": pkey, "field": "is_critical", "error": err_crit})

        validated.append({
            "param_key": pkey,
            "name": pname,
            "data_type": raw_dtype if raw_dtype in VALID_PARAM_TYPES else 'TEXT',
            "unit": '' if raw_dtype == 'PDF' else unit,
            "options": options_list if raw_dtype in ('SELECT', 'RADIO') else [],
            "default_value": '' if raw_dtype == 'PDF' else default_val,
            "is_required": bool(is_req) if is_req is not None else False,
            "is_critical": bool(is_crit) if is_crit is not None else False,
            "description": row.get('description', '').strip(),
        })

    return ([] if errors else validated), errors


def validate_bom_lot_received_csv(headers, rows, pu, stage, existing_products_by_sn=None):
    """Strictly validate a Received BoM Lot CSV against the Production Unit's stored Master BoM
    and Recorded Parameters before applying any creates/updates.

    Required CSV columns:
      - component_id       (must exist in active MasterBomComponent for this PU)
      - component_name     (must match stored MasterBomComponent.component_name)
      - is_traceable       (must match stored MasterBomComponent.is_traceable)
      - po_number          (non-empty Purchase Order reference)
      - batch_lot          (non-empty Batch / Lot number)
      - quantity           (positive number; positive integer for traced components)

    Additional BoM columns verified when present in CSV:
      - category           (must match stored MasterBomComponent.category)
      - unit               (must match stored MasterBomComponent.unit)
      - supplier           (must match stored MasterBomComponent.supplier)
      - description        (must match stored MasterBomComponent.description)

    Optional receiving & parameter columns:
      - serial_number      (for traced components; single SN or '|'-separated SNs matching quantity)
      - physical_condition (OK or Damaged; Damaged sets inspection_status=FAULTY)
      - defect_reason      (optional defect note when Damaged/FAULTY)
      - manufacturer       (optional manufacturer override / record)
      - coc_received       (YES / NO / NA)
      - Any additional TrackingParameter columns defined for this PU (validated by data_type/options)
    """
    from identity.models import MasterBomComponent, TrackingParameter, StageFinishedProduct

    header_set = set(headers)
    required_cols = ['component_id', 'component_name', 'is_traceable', 'po_number', 'batch_lot', 'quantity']
    missing_cols = [c for c in required_cols if c not in header_set]
    if missing_cols:
        return [], [{
            "row": 1,
            "field": ", ".join(missing_cols),
            "error": (
                f"Missing required CSV column(s): {', '.join(missing_cols)}. "
                f"Required columns: {', '.join(required_cols)}."
            ),
        }]

    bom_qs = MasterBomComponent.objects.filter(production_unit=pu, is_active=True)
    bom_map = {c.component_id.strip().upper(): c for c in bom_qs}

    param_qs = TrackingParameter.objects.filter(production_unit=pu)
    param_map = {p.param_key: p for p in param_qs}

    bom_verify_cols = {'component_id', 'component_name', 'is_traceable', 'category', 'unit', 'supplier', 'description'}
    lot_core_cols = {'po_number', 'batch_lot', 'quantity', 'serial_number', 'physical_condition', 'defect_reason', 'manufacturer', 'coc_received', 'internal_component_id'}

    errors = []
    validated = []
    seen_serials_in_csv = {}

    for row_num, row in rows:
        comp_id = row.get('component_id', '').strip()
        comp_name = row.get('component_name', '').strip()

        if not comp_id:
            errors.append({"row": row_num, "component_id": "", "field": "component_id", "error": "component_id is required."})
            continue

        bom_comp = bom_map.get(comp_id.upper())
        if not bom_comp:
            errors.append({
                "row": row_num,
                "component_id": comp_id,
                "field": "component_id",
                "error": f"Component '{comp_id}' was not found in the stored Master BoM for Production Unit '{pu.code}'.",
            })
            continue

        # 1. Verify component_name against stored Master BoM
        if not comp_name:
            errors.append({
                "row": row_num,
                "component_id": comp_id,
                "field": "component_name",
                "error": f"component_name is required and must match stored BoM ('{bom_comp.component_name}').",
            })
        elif comp_name.lower() != (bom_comp.component_name or '').strip().lower():
            errors.append({
                "row": row_num,
                "component_id": comp_id,
                "field": "component_name",
                "error": f"component_name mismatch for '{bom_comp.component_id}': CSV has '{comp_name}', stored BoM has '{bom_comp.component_name}'.",
            })

        # 2. Verify is_traceable against stored Master BoM
        csv_traceable, err_tr = parse_bool_strict(row.get('is_traceable', ''), default=None)
        if err_tr:
            errors.append({"row": row_num, "component_id": comp_id, "field": "is_traceable", "error": err_tr})
        elif csv_traceable != bool(bom_comp.is_traceable):
            errors.append({
                "row": row_num,
                "component_id": comp_id,
                "field": "is_traceable",
                "error": f"is_traceable mismatch for '{bom_comp.component_id}': CSV has '{csv_traceable}', stored BoM has '{bool(bom_comp.is_traceable)}'.",
            })

        # 3. Verify optional BoM fields if present in CSV header
        if 'category' in header_set:
            csv_cat = row.get('category', '').strip()
            stored_cat = (bom_comp.category or '').strip()
            if csv_cat and stored_cat and csv_cat.lower() != stored_cat.lower():
                errors.append({
                    "row": row_num,
                    "component_id": comp_id,
                    "field": "category",
                    "error": f"category mismatch for '{bom_comp.component_id}': CSV has '{csv_cat}', stored BoM has '{stored_cat}'.",
                })
            elif csv_cat and not stored_cat:
                errors.append({
                    "row": row_num,
                    "component_id": comp_id,
                    "field": "category",
                    "error": f"category mismatch for '{bom_comp.component_id}': CSV has '{csv_cat}', stored BoM has no category set.",
                })

        if 'unit' in header_set:
            csv_unit = row.get('unit', '').strip()
            stored_unit = (bom_comp.unit or 'PCS').strip()
            if csv_unit and csv_unit.lower() != stored_unit.lower():
                errors.append({
                    "row": row_num,
                    "component_id": comp_id,
                    "field": "unit",
                    "error": f"unit mismatch for '{bom_comp.component_id}': CSV has '{csv_unit}', stored BoM has '{stored_unit}'.",
                })

        if 'supplier' in header_set:
            csv_sup = row.get('supplier', '').strip()
            stored_sup = (bom_comp.supplier or '').strip()
            if csv_sup and stored_sup and csv_sup.lower() != stored_sup.lower():
                errors.append({
                    "row": row_num,
                    "component_id": comp_id,
                    "field": "supplier",
                    "error": f"supplier mismatch for '{bom_comp.component_id}': CSV has '{csv_sup}', stored BoM has '{stored_sup}'.",
                })
            elif csv_sup and not stored_sup:
                errors.append({
                    "row": row_num,
                    "component_id": comp_id,
                    "field": "supplier",
                    "error": f"supplier mismatch for '{bom_comp.component_id}': CSV has '{csv_sup}', stored BoM has no supplier set.",
                })

        if 'description' in header_set:
            csv_desc = row.get('description', '').strip()
            stored_desc = (bom_comp.description or '').strip()
            if csv_desc and stored_desc and csv_desc.lower() != stored_desc.lower():
                errors.append({
                    "row": row_num,
                    "component_id": comp_id,
                    "field": "description",
                    "error": f"description mismatch for '{bom_comp.component_id}': CSV value does not match stored BoM description.",
                })

        # 4. Validate required lot receiving fields: po_number, batch_lot, quantity
        po_number = row.get('po_number', '').strip()
        batch_lot = row.get('batch_lot', '').strip()
        qty_raw = row.get('quantity', '').strip()

        if not po_number:
            errors.append({"row": row_num, "component_id": comp_id, "field": "po_number", "error": "po_number is required."})
        if not batch_lot:
            errors.append({"row": row_num, "component_id": comp_id, "field": "batch_lot", "error": "batch_lot is required."})

        qty_num = None
        if not qty_raw:
            errors.append({"row": row_num, "component_id": comp_id, "field": "quantity", "error": "quantity is required."})
        else:
            try:
                qty_num = float(qty_raw)
                if qty_num <= 0:
                    errors.append({"row": row_num, "component_id": comp_id, "field": "quantity", "error": f"quantity must be greater than 0 (got '{qty_raw}')."})
                elif bom_comp.is_traceable and not qty_num.is_integer():
                    errors.append({"row": row_num, "component_id": comp_id, "field": "quantity", "error": f"quantity for traced component '{bom_comp.component_id}' must be a whole integer (got '{qty_raw}')."})
            except ValueError:
                errors.append({"row": row_num, "component_id": comp_id, "field": "quantity", "error": f"Invalid numeric quantity '{qty_raw}'."})

        # 5. Validate serial_number rules
        raw_sn_field = row.get('serial_number', '').strip()
        serials_list = []
        if bom_comp.is_traceable:
            if raw_sn_field:
                sep = '|' if '|' in raw_sn_field else (';' if ';' in raw_sn_field else None)
                serials_list = [s.strip() for s in raw_sn_field.split(sep)] if sep else [raw_sn_field]
                serials_list = [s for s in serials_list if s]
                if qty_num is not None and qty_num.is_integer() and len(serials_list) != int(qty_num):
                    errors.append({
                        "row": row_num,
                        "component_id": comp_id,
                        "field": "serial_number",
                        "error": f"serial_number count ({len(serials_list)}) must match quantity ({int(qty_num)}) for traced component '{bom_comp.component_id}' (separate multiple serials with '|').",
                    })
                for sn_item in serials_list:
                    sn_upper = sn_item.upper()
                    if sn_upper in seen_serials_in_csv:
                        errors.append({
                            "row": row_num,
                            "component_id": comp_id,
                            "field": "serial_number",
                            "error": f"Duplicate serial_number '{sn_item}' in CSV (first seen on row {seen_serials_in_csv[sn_upper]}).",
                        })
                    else:
                        seen_serials_in_csv[sn_upper] = row_num
                    # Check existing serial conflicts with another PU, stage, or different component_id
                    existing_prod = StageFinishedProduct.objects.filter(serial_number=sn_item).first()
                    if existing_prod:
                        if str(existing_prod.production_unit_id) != str(pu.id) or existing_prod.stage_key != stage.stage_key:
                            errors.append({
                                "row": row_num,
                                "component_id": comp_id,
                                "field": "serial_number",
                                "error": f"serial_number '{sn_item}' already exists in another stage/production unit ({existing_prod.stage_key}).",
                            })
                        elif (existing_prod.product_code or '').strip().upper() != bom_comp.component_id.strip().upper():
                            errors.append({
                                "row": row_num,
                                "component_id": comp_id,
                                "field": "serial_number",
                                "error": f"serial_number '{sn_item}' is already assigned to a different BoM component ('{existing_prod.product_code}').",
                            })
        else:
            if raw_sn_field:
                errors.append({
                    "row": row_num,
                    "component_id": comp_id,
                    "field": "serial_number",
                    "error": f"Untraced component '{bom_comp.component_id}' must not have an individual serial_number (leave blank; tracked by batch_lot, po_number, and quantity only).",
                })

        # 6. Validate physical_condition & inspection_status
        phys_cond = row.get('physical_condition', '').strip() or 'OK'
        phys_norm = 'OK' if phys_cond.lower() == 'ok' else ('Damaged' if phys_cond.lower() in ('damaged', 'faulty', 'rejected') else None)
        if phys_norm is None:
            errors.append({
                "row": row_num,
                "component_id": comp_id,
                "field": "physical_condition",
                "error": f"Invalid physical_condition '{phys_cond}'. Allowed values: OK, Damaged.",
            })
            phys_norm = 'OK'

        inspection_status = 'FAULTY' if phys_norm == 'Damaged' else 'OK'
        defect_reason = row.get('defect_reason', '').strip()

        # 7. Validate any additional parameter columns against PU TrackingParameter definitions
        extra_params = {}
        for col_key in headers:
            if col_key in bom_verify_cols or col_key in lot_core_cols or not col_key:
                continue
            val = row.get(col_key, '').strip()
            if val == '':
                continue
            pdef = param_map.get(col_key)
            if pdef:
                dtype = (pdef.data_type or 'TEXT').upper()
                if dtype == 'NUMERIC':
                    try:
                        float(val)
                    except ValueError:
                        errors.append({
                            "row": row_num,
                            "component_id": comp_id,
                            "field": col_key,
                            "error": f"Parameter '{col_key}' expects a NUMERIC value (got '{val}').",
                        })
                elif dtype == 'BOOLEAN':
                    bval, berr = parse_bool_strict(val, default=None)
                    if berr:
                        errors.append({"row": row_num, "component_id": comp_id, "field": col_key, "error": berr})
                    else:
                        val = 'true' if bval else 'false'
                elif dtype in ('SELECT', 'RADIO') and pdef.options:
                    opt_map = {str(o).strip().lower(): str(o).strip() for o in pdef.options}
                    if val.lower() not in opt_map:
                        errors.append({
                            "row": row_num,
                            "component_id": comp_id,
                            "field": col_key,
                            "error": f"Invalid value '{val}' for parameter '{col_key}'. Allowed options: {', '.join(str(o) for o in pdef.options)}.",
                        })
                    else:
                        val = opt_map[val.lower()]
                extra_params[col_key] = val

        # Validate coc_received if present
        coc_val = row.get('coc_received', '').strip()
        if coc_val:
            coc_def = param_map.get('coc_received')
            allowed_coc = [str(o).strip().upper() for o in (coc_def.options if (coc_def and coc_def.options) else ['YES', 'NO', 'NA'])]
            if coc_val.upper() not in allowed_coc:
                errors.append({
                    "row": row_num,
                    "component_id": comp_id,
                    "field": "coc_received",
                    "error": f"Invalid coc_received '{coc_val}'. Allowed values: {', '.join(allowed_coc)}.",
                })
            else:
                coc_val = coc_val.upper()

        validated.append({
            "row": row_num,
            "bom_component": bom_comp,
            "po_number": po_number,
            "batch_lot": batch_lot,
            "quantity": qty_num if qty_num is not None else 1.0,
            "serials": serials_list,
            "physical_condition": phys_norm,
            "inspection_status": inspection_status,
            "defect_reason": defect_reason,
            "manufacturer": row.get('manufacturer', '').strip() or (bom_comp.supplier or ''),
            "coc_received": coc_val,
            "internal_component_id": row.get('internal_component_id', '').strip(),
            "extra_params": extra_params,
        })

    return ([] if errors else validated), errors
