"""FileManager — unified safe storage and validation for PDFs, slides, and CSV imports.

Replaces procedural customization/instructions_pdf.py, identity/parameter_pdf.py,
and customization/csv_import.py. Mirrored 1:1 by web/js/core/FileManager.js.
"""
import csv
import hashlib
import io
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from backend.masar_core.domain.enums import ParameterDataType
from backend.masar_core.domain.parameter import PDF_REF_PATTERN, ParameterTypeRegistry


class FileManager:
    """Handles validated file storage, PDF slide rendering, PDF attachments, and CSV imports."""

    MAX_PDF_BYTES = 25 * 1024 * 1024  # 25 MB
    MAX_CSV_BYTES = 5 * 1024 * 1024   # 5 MB
    PDF_MAGIC_HEADER = b'%PDF-'

    TRUE_VALUES = {'true', '1', 'yes', 'y', 'traced', 'traceable'}
    FALSE_VALUES = {'false', '0', 'no', 'n', 'untraced', 'non-traceable', 'non_traceable'}

    # ------------------------------------------------------------------
    # Shared path & PDF helpers
    # ------------------------------------------------------------------
    @classmethod
    def sanitize_pdf_filename(cls, raw_name: str, default: str = 'document.pdf') -> str:
        base = os.path.basename(str(raw_name or default)).strip()
        base = re.sub(r'[^A-Za-z0-9._ -]+', '_', base).strip(' .')
        if not base:
            base = default
        if not base.lower().endswith('.pdf'):
            base += '.pdf'
        return base[:200]

    @classmethod
    def _validate_pdf_upload(cls, uploaded_file) -> tuple[bytes, str]:
        if uploaded_file is None:
            raise ValueError('A PDF file is required.')
        orig_name = getattr(uploaded_file, 'name', '') or ''
        if not orig_name.lower().endswith('.pdf'):
            raise ValueError('Only PDF (.pdf) files are allowed.')
        raw_bytes = uploaded_file.read()
        if not raw_bytes:
            raise ValueError('Uploaded PDF file is empty.')
        if len(raw_bytes) > cls.MAX_PDF_BYTES:
            raise ValueError('PDF file exceeds the maximum allowed size of 25 MB.')
        if not raw_bytes[:1024].lstrip().startswith(cls.PDF_MAGIC_HEADER):
            raise ValueError('Invalid PDF file signature. Please upload a valid PDF document.')
        return raw_bytes, cls.sanitize_pdf_filename(orig_name)

    @classmethod
    def _resolve_under_root(cls, root: Path, rel_path: str) -> Path | None:
        rel = str(rel_path or '').strip()
        if not rel:
            return None
        root_resolved = root.resolve()
        candidate = (root_resolved / rel).resolve()
        try:
            candidate.relative_to(root_resolved)
        except ValueError:
            return None
        return candidate

    # ------------------------------------------------------------------
    # Work Center instructions PDF & slide rendering
    # ------------------------------------------------------------------
    @classmethod
    def _get_pu_subdir_for_id(cls, pu_id, subdir: str, legacy_root: Path) -> Path:
        from backend.masar_core.managers.database_manager import DatabaseManager
        pu_code = DatabaseManager.resolve_pu_code_by_id(pu_id)
        if pu_code:
            pu_dir = DatabaseManager.get_pu_dir(pu_code, create=True) / subdir
            pu_dir.mkdir(parents=True, exist_ok=True)
            return pu_dir
        legacy_root.mkdir(parents=True, exist_ok=True)
        return legacy_root

    @classmethod
    def get_instructions_root(cls) -> Path:
        root = Path(settings.DATA_DIR) / 'stage_instructions'
        root.mkdir(parents=True, exist_ok=True)
        return root

    @classmethod
    def resolve_stage_pdf_abspath(cls, stage) -> Path | None:
        rel = getattr(stage, 'instructions_pdf_path', '')
        if not rel:
            return None
        from backend.masar_core.managers.database_manager import DatabaseManager
        pu_code = DatabaseManager.resolve_pu_code_by_id(getattr(stage, 'production_unit_id', None))
        if pu_code:
            pu_inst = DatabaseManager.get_pu_dir(pu_code, create=False) / 'stage_instructions'
            p = cls._resolve_under_root(pu_inst, rel)
            if p and p.is_file():
                return p
            p_flat = cls._resolve_under_root(pu_inst, Path(rel).name)
            if p_flat and p_flat.is_file():
                return p_flat
        return cls._resolve_under_root(cls.get_instructions_root(), rel)

    @classmethod
    def resolve_stage_slides_dir(cls, stage) -> Path:
        from backend.masar_core.managers.database_manager import DatabaseManager
        pu_code = DatabaseManager.resolve_pu_code_by_id(getattr(stage, 'production_unit_id', None))
        if pu_code:
            pu_inst = (DatabaseManager.get_pu_dir(pu_code, create=False) / 'stage_instructions').resolve()
            return (pu_inst / f'{stage.id}_slides').resolve()
        root = cls.get_instructions_root().resolve()
        return (root / str(stage.production_unit_id) / f'{stage.id}_slides').resolve()

    @classmethod
    def has_stage_instructions_pdf(cls, stage) -> bool:
        p = cls.resolve_stage_pdf_abspath(stage)
        return bool(p and p.is_file() and p.stat().st_size > 0)

    @classmethod
    def is_instructions_pdf_enabled(cls, stage) -> bool:
        if not stage or stage.is_division:
            return False
        widgets = stage.enabled_widgets if isinstance(stage.enabled_widgets, dict) else {}
        cfg = widgets.get('instructions_pdf')
        return bool(isinstance(cfg, dict) and cfg.get('enabled') is True)

    @classmethod
    def build_instructions_pdf_meta(cls, stage, existing_cfg=None) -> dict:
        if stage and stage.is_division:
            return {}
        if existing_cfg is None:
            widgets = (stage.enabled_widgets if stage and isinstance(stage.enabled_widgets, dict) else {}) or {}
            existing_cfg = widgets.get('instructions_pdf') if isinstance(widgets.get('instructions_pdf'), dict) else {}
        enabled = bool(existing_cfg.get('enabled') is True)
        title = str(existing_cfg.get('title') or 'Workstation Instructions').strip()[:120] or 'Workstation Instructions'
        pdf_exists = cls.has_stage_instructions_pdf(stage) if stage else False
        return {
            'enabled': enabled,
            'title': title,
            'has_pdf': pdf_exists,
            'filename': (stage.instructions_pdf_name or '') if pdf_exists else '',
            'size_bytes': int(stage.instructions_pdf_size or 0) if pdf_exists else 0,
            'uploaded_at': (
                stage.instructions_pdf_updated_at.isoformat()
                if (pdf_exists and stage.instructions_pdf_updated_at)
                else ''
            ),
            'uploaded_by': (stage.instructions_pdf_uploaded_by or '') if pdf_exists else '',
        }

    @classmethod
    def merge_widgets_with_instructions_meta(cls, stage, incoming_widgets: dict) -> dict:
        if stage.is_division:
            return {}
        merged = dict(incoming_widgets or {})
        raw_pdf_cfg = merged.get('instructions_pdf')
        if not isinstance(raw_pdf_cfg, dict):
            prev_widgets = stage.enabled_widgets if isinstance(stage.enabled_widgets, dict) else {}
            raw_pdf_cfg = prev_widgets.get('instructions_pdf') if isinstance(prev_widgets.get('instructions_pdf'), dict) else {}
        merged['instructions_pdf'] = cls.build_instructions_pdf_meta(stage, raw_pdf_cfg)
        return merged

    @classmethod
    def save_stage_instructions_pdf(cls, stage, uploaded_file, actor: str = 'Admin', title=None, enable=None):
        if stage.is_division:
            raise ValueError('Divisions cannot hold widgets or instructions PDFs. Configure on a Work Center.')
        raw_bytes, safe_name = cls._validate_pdf_upload(uploaded_file)

        pu_inst_dir = cls._get_pu_subdir_for_id(
            stage.production_unit_id, 'stage_instructions', cls.get_instructions_root()
        ).resolve()
        if pu_inst_dir.parent.parent == (Path(settings.DATA_DIR) / 'pus').resolve():
            rel_path = f'{stage.id}.pdf'
            dest_path = (pu_inst_dir / rel_path).resolve()
            tmp_path = (pu_inst_dir / f'.{stage.id}.pdf.tmp').resolve()
        else:
            pu_dir = pu_inst_dir / str(stage.production_unit_id)
            pu_dir.mkdir(parents=True, exist_ok=True)
            rel_path = f'{stage.production_unit_id}/{stage.id}.pdf'
            dest_path = (pu_inst_dir / rel_path).resolve()
            tmp_path = (pu_dir / f'.{stage.id}.pdf.tmp').resolve()

        with open(tmp_path, 'wb') as f:
            f.write(raw_bytes)
        os.replace(tmp_path, dest_path)

        slides_dir = cls.resolve_stage_slides_dir(stage)
        if slides_dir.exists():
            shutil.rmtree(slides_dir, ignore_errors=True)

        stage.instructions_pdf_path = rel_path
        stage.instructions_pdf_name = safe_name
        stage.instructions_pdf_size = len(raw_bytes)
        stage.instructions_pdf_updated_at = timezone.now()
        stage.instructions_pdf_uploaded_by = str(actor or 'Admin')[:255]

        widgets = dict(stage.enabled_widgets) if isinstance(stage.enabled_widgets, dict) else {}
        pdf_cfg = dict(widgets.get('instructions_pdf')) if isinstance(widgets.get('instructions_pdf'), dict) else {}
        if title is not None and str(title).strip():
            pdf_cfg['title'] = str(title).strip()[:120]
        if enable is not None:
            pdf_cfg['enabled'] = bool(enable)
        elif 'enabled' not in pdf_cfg:
            pdf_cfg['enabled'] = True
        widgets['instructions_pdf'] = cls.build_instructions_pdf_meta(stage, pdf_cfg)
        stage.enabled_widgets = widgets
        stage.save()
        return stage

    @classmethod
    def delete_stage_instructions_pdf(cls, stage, save_model: bool = True) -> None:
        pdf_path = cls.resolve_stage_pdf_abspath(stage)
        if pdf_path and pdf_path.exists():
            try:
                pdf_path.unlink()
            except OSError:
                pass
        slides_dir = cls.resolve_stage_slides_dir(stage)
        if slides_dir.exists():
            shutil.rmtree(slides_dir, ignore_errors=True)

        stage.instructions_pdf_path = ''
        stage.instructions_pdf_name = ''
        stage.instructions_pdf_size = 0
        stage.instructions_pdf_updated_at = None
        stage.instructions_pdf_uploaded_by = ''

        if isinstance(stage.enabled_widgets, dict) and 'instructions_pdf' in stage.enabled_widgets:
            widgets = dict(stage.enabled_widgets)
            pdf_cfg = dict(widgets.get('instructions_pdf') or {})
            widgets['instructions_pdf'] = cls.build_instructions_pdf_meta(stage, pdf_cfg)
            stage.enabled_widgets = widgets
        if save_model:
            stage.save()

    @classmethod
    def _sort_slide_files(cls, files: list[Path]) -> list[Path]:
        def key_fn(p: Path):
            m = re.search(r'(\d+)$', p.stem)
            return (int(m.group(1)) if m else 0, p.name)
        return sorted(files, key=key_fn)

    @classmethod
    def ensure_stage_pdf_slides(cls, stage) -> list[Path]:
        pdf_path = cls.resolve_stage_pdf_abspath(stage)
        if not pdf_path or not pdf_path.is_file():
            return []
        slides_dir = cls.resolve_stage_slides_dir(stage)
        pdf_mtime = pdf_path.stat().st_mtime
        if slides_dir.is_dir():
            existing = cls._sort_slide_files(list(slides_dir.glob('slide-*.png')))
            if existing and existing[0].stat().st_mtime >= pdf_mtime:
                return existing
            shutil.rmtree(slides_dir, ignore_errors=True)

        pdftoppm_bin = shutil.which('pdftoppm')
        if not pdftoppm_bin:
            return []
        slides_dir.mkdir(parents=True, exist_ok=True)
        prefix = str(slides_dir / 'slide')
        try:
            subprocess.run(
                [pdftoppm_bin, '-png', '-r', '150', str(pdf_path), prefix],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=45,
            )
        except (subprocess.SubprocessError, OSError):
            shutil.rmtree(slides_dir, ignore_errors=True)
            return []
        return cls._sort_slide_files(list(slides_dir.glob('slide-*.png')))

    # ------------------------------------------------------------------
    # Component PDF parameter attachments
    # ------------------------------------------------------------------
    @classmethod
    def get_component_pdfs_root(cls) -> Path:
        root = Path(settings.DATA_DIR) / 'component_pdfs'
        root.mkdir(parents=True, exist_ok=True)
        return root

    @classmethod
    def format_pdf_param_ref(cls, attachment) -> str:
        return f'pdf:{attachment.id}:{attachment.filename}'

    @classmethod
    def parse_pdf_param_ref(cls, value) -> tuple[str, str] | None:
        if isinstance(value, dict) and 'value' in value:
            value = value.get('value')
        text = str(value or '').strip()
        if not text:
            return None
        m = PDF_REF_PATTERN.match(text)
        return (m.group(1), m.group(2)) if m else None

    @classmethod
    def extract_pdf_refs_from_dicts(cls, *value_dicts) -> list[dict]:
        found = []
        seen_ids = set()
        for d in value_dicts:
            if not isinstance(d, dict):
                continue
            for key, raw_val in d.items():
                parsed = cls.parse_pdf_param_ref(raw_val)
                if not parsed:
                    continue
                att_id, fname = parsed
                if att_id in seen_ids:
                    continue
                seen_ids.add(att_id)
                found.append({
                    'param_key': str(key),
                    'id': att_id,
                    'filename': fname,
                    'ref': f'pdf:{att_id}:{fname}',
                })
        return found

    @classmethod
    def resolve_component_pdf_abspath(cls, attachment) -> Path | None:
        rel = getattr(attachment, 'storage_path', '')
        if not rel:
            return None
        from backend.masar_core.managers.database_manager import DatabaseManager
        pu_code = DatabaseManager.resolve_pu_code_by_id(getattr(attachment, 'production_unit_id', None))
        if pu_code:
            pu_pdf_dir = DatabaseManager.get_pu_dir(pu_code, create=False) / 'parameter_pdfs'
            p = cls._resolve_under_root(pu_pdf_dir, rel)
            if p and p.is_file():
                return p
            p_flat = cls._resolve_under_root(pu_pdf_dir, Path(rel).name)
            if p_flat and p_flat.is_file():
                return p_flat
        return cls._resolve_under_root(cls.get_component_pdfs_root(), rel)

    @classmethod
    def save_component_parameter_pdf(
        cls,
        pu,
        stage_key: str,
        param_key: str,
        uploaded_file,
        actor: str = 'Operator',
        product=None,
    ):
        from backend.apps.identity.models import ComponentPdfAttachment

        clean_param_key = re.sub(r'\s+', '_', str(param_key or '').strip().lower())
        if not clean_param_key or len(clean_param_key) > 64:
            raise ValueError('A valid parameter key is required.')

        raw_bytes, safe_name = cls._validate_pdf_upload(uploaded_file)
        digest = hashlib.sha256(raw_bytes).hexdigest()
        attachment_id = uuid.uuid4()

        from backend.masar_core.managers.database_manager import DatabaseManager
        pu_pdf_dir = (DatabaseManager.get_pu_dir(pu, create=True) / 'parameter_pdfs').resolve()
        rel_path = f'{attachment_id}.pdf'
        dest_path = (pu_pdf_dir / rel_path).resolve()
        tmp_path = (pu_pdf_dir / f'.{attachment_id}.pdf.tmp').resolve()

        with open(tmp_path, 'wb') as f:
            f.write(raw_bytes)
        os.replace(tmp_path, dest_path)

        return ComponentPdfAttachment.objects.create(
            id=attachment_id,
            production_unit=pu,
            product=product,
            stage_key=str(stage_key or '')[:64],
            param_key=clean_param_key,
            filename=safe_name,
            storage_path=rel_path,
            size_bytes=len(raw_bytes),
            sha256=digest,
            uploaded_by=str(actor or 'Operator')[:255],
        )

    @classmethod
    def serialize_component_pdf_attachment(cls, attachment) -> dict:
        return {
            'id': str(attachment.id),
            'production_unit_id': str(attachment.production_unit_id),
            'product_id': str(attachment.product_id) if attachment.product_id else None,
            'stage_key': attachment.stage_key,
            'param_key': attachment.param_key,
            'filename': attachment.filename,
            'size_bytes': int(attachment.size_bytes or 0),
            'sha256': attachment.sha256,
            'uploaded_by': attachment.uploaded_by,
            'created_at': attachment.created_at.isoformat() if attachment.created_at else None,
            'ref': cls.format_pdf_param_ref(attachment),
            'download_url': f'/api/v1/auth/production-units/{attachment.production_unit_id}/parameter-pdfs/{attachment.id}',
        }

    @classmethod
    def link_pdf_attachments_to_product(cls, pu, product, *value_dicts) -> int:
        from backend.apps.identity.models import ComponentPdfAttachment
        if not pu or not product:
            return 0
        ids = set()
        for d in value_dicts:
            if not isinstance(d, dict):
                continue
            for val in d.values():
                parsed = cls.parse_pdf_param_ref(val)
                if parsed:
                    ids.add(parsed[0])
        if not ids:
            return 0
        return ComponentPdfAttachment.objects.filter(
            production_unit=pu,
            id__in=list(ids),
            product__isnull=True,
        ).update(product=product)

    # ------------------------------------------------------------------
    # CSV reading and strict validation
    # ------------------------------------------------------------------
    @classmethod
    def parse_bool_strict(cls, raw, default=None):
        text = str(raw if raw is not None else '').strip()
        if text == '':
            if default is not None:
                return default, None
            return None, 'Value is required (expected true/false or yes/no).'
        low = text.lower()
        if low in cls.TRUE_VALUES:
            return True, None
        if low in cls.FALSE_VALUES:
            return False, None
        return None, f"Invalid boolean value '{text}' (expected true/false, yes/no, or 1/0)."

    @classmethod
    def normalize_header(cls, col_name: str) -> str:
        s = str(col_name or '').strip().lstrip('\ufeff').lower()
        s = re.sub(r'[\s\-/]+', '_', s)
        s = re.sub(r'[^a-z0-9_]', '', s)
        return s.strip('_')

    @classmethod
    def read_uploaded_csv(cls, request):
        uploaded = request.FILES.get('file') if hasattr(request, 'FILES') else None
        raw_text = None

        if uploaded is not None:
            fname = (getattr(uploaded, 'name', '') or '').strip().lower()
            if fname and not fname.endswith('.csv'):
                return None, None, 'Only CSV (.csv) files are allowed.'
            raw_bytes = uploaded.read()
            if not raw_bytes:
                return None, None, 'Uploaded CSV file is empty.'
            if len(raw_bytes) > cls.MAX_CSV_BYTES:
                return None, None, 'CSV file exceeds the maximum allowed size of 5 MB.'
            try:
                raw_text = raw_bytes.decode('utf-8-sig')
            except UnicodeDecodeError:
                try:
                    raw_text = raw_bytes.decode('latin-1')
                except Exception:
                    return None, None, 'Unable to decode CSV file. Please save it as UTF-8 CSV.'
        else:
            csv_text = request.data.get('csv_text') if hasattr(request, 'data') and isinstance(request.data, dict) else None
            if csv_text is None:
                return None, None, "A CSV file ('file') is required."
            raw_text = str(csv_text)
            if not raw_text.strip():
                return None, None, 'CSV content is empty.'
            if len(raw_text.encode('utf-8')) > cls.MAX_CSV_BYTES:
                return None, None, 'CSV content exceeds the maximum allowed size of 5 MB.'

        if '\x00' in raw_text:
            return None, None, 'Invalid CSV file: binary content detected.'

        reader = csv.reader(io.StringIO(raw_text, newline=''))
        try:
            raw_headers = next(reader)
        except StopIteration:
            return None, None, 'CSV file has no header row.'

        norm_headers = [cls.normalize_header(h) for h in raw_headers]
        if not any(norm_headers):
            return None, None, 'CSV header row is empty.'

        rows = []
        for row_idx, raw_row in enumerate(reader, start=2):
            if not any(str(cell or '').strip() for cell in raw_row):
                continue
            row_dict = {}
            for col_idx, key in enumerate(norm_headers):
                if not key:
                    continue
                row_dict[key] = str((raw_row[col_idx] if col_idx < len(raw_row) else '') or '').strip()
            rows.append((row_idx, row_dict))

        if not rows:
            return norm_headers, [], 'CSV file contains a header row but no data rows.'
        return norm_headers, rows, None

    @classmethod
    def validate_bom_components_csv(cls, headers, rows):
        header_set = set(headers)
        allowed_cols = {'component_id', 'component_name', 'category', 'is_traceable', 'description'}
        extra_cols = [c for c in headers if c and c not in allowed_cols]
        if extra_cols:
            return [], [{
                'row': 1,
                'field': ', '.join(extra_cols),
                'error': (
                    f"Unsupported CSV column(s): {', '.join(extra_cols)}. "
                    'Allowed columns: component_id, component_name, category, is_traceable, description.'
                ),
            }]
        missing_cols = [c for c in ('component_id', 'component_name') if c not in header_set]
        if missing_cols:
            return [], [{
                'row': 1,
                'field': ', '.join(missing_cols),
                'error': f"Missing required CSV column(s): {', '.join(missing_cols)}. Required columns: component_id, component_name.",
            }]

        errors = []
        validated = []
        seen_ids = {}
        for row_num, row in rows:
            comp_id = row.get('component_id', '').strip()
            comp_name = row.get('component_name', '').strip()
            if not comp_id:
                errors.append({'row': row_num, 'component_id': '', 'field': 'component_id', 'error': 'component_id is required.'})
            elif len(comp_id) > 64:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'component_id', 'error': 'component_id cannot exceed 64 characters.'})
            elif comp_id.upper() in seen_ids:
                errors.append({
                    'row': row_num, 'component_id': comp_id, 'field': 'component_id',
                    'error': f"Duplicate component_id '{comp_id}' in CSV (first seen on row {seen_ids[comp_id.upper()]}).",
                })
            else:
                seen_ids[comp_id.upper()] = row_num

            if not comp_name:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'component_name', 'error': 'component_name is required.'})
            elif len(comp_name) > 255:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'component_name', 'error': 'component_name cannot exceed 255 characters.'})

            category = row.get('category', '').strip()
            if len(category) > 128:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'category', 'error': 'category cannot exceed 128 characters.'})

            is_traceable, err_tr = cls.parse_bool_strict(row.get('is_traceable', ''), default=True)
            if err_tr:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'is_traceable', 'error': err_tr})

            validated.append({
                'component_id': comp_id,
                'component_name': comp_name,
                'category': category,
                'is_traceable': bool(is_traceable) if is_traceable is not None else True,
                'description': row.get('description', '').strip(),
            })
        return ([] if errors else validated), errors

    @classmethod
    def validate_parameters_csv(cls, headers, rows):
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
                'row': 1,
                'field': ', '.join(missing),
                'error': f"Missing required CSV column(s): {', '.join(missing)}. Required columns: property_key, property_name.",
            }]

        valid_types = ParameterTypeRegistry.valid_keys()
        errors = []
        validated = []
        seen_keys = {}
        for row_num, row in rows:
            raw_key = row.get(key_col, '').strip()
            pkey = re.sub(r'\s+', '_', raw_key.lower())
            pname = row.get(name_col, '').strip()
            if not pkey:
                errors.append({'row': row_num, 'property_key': '', 'field': key_col, 'error': 'property_key is required.'})
            elif len(pkey) > 64:
                errors.append({'row': row_num, 'property_key': pkey, 'field': key_col, 'error': 'property_key cannot exceed 64 characters.'})
            elif not re.match(r'^[a-z0-9_]+$', pkey):
                errors.append({'row': row_num, 'property_key': pkey, 'field': key_col, 'error': f"property_key '{raw_key}' must contain only letters, digits, and underscores."})
            elif pkey in seen_keys:
                errors.append({
                    'row': row_num, 'property_key': pkey, 'field': key_col,
                    'error': f"Duplicate property_key '{pkey}' in CSV (first seen on row {seen_keys[pkey]}).",
                })
            else:
                seen_keys[pkey] = row_num

            if not pname:
                errors.append({'row': row_num, 'property_key': pkey, 'field': name_col, 'error': 'property_name is required.'})
            elif len(pname) > 128:
                errors.append({'row': row_num, 'property_key': pkey, 'field': name_col, 'error': 'property_name cannot exceed 128 characters.'})

            raw_dtype = row.get('data_type', '').strip().upper() or ParameterDataType.TEXT
            if raw_dtype not in valid_types:
                errors.append({
                    'row': row_num, 'property_key': pkey, 'field': 'data_type',
                    'error': f"Invalid data_type '{raw_dtype}'. Allowed values: {', '.join(sorted(valid_types))}.",
                })
            unit = row.get('unit', '').strip()
            if len(unit) > 64:
                errors.append({'row': row_num, 'property_key': pkey, 'field': 'unit', 'error': 'unit cannot exceed 64 characters.'})

            raw_opts = row.get('options', '').strip()
            options_list = []
            if raw_opts:
                sep = '|' if '|' in raw_opts else (';' if ';' in raw_opts else ',')
                options_list = [o.strip() for o in raw_opts.split(sep) if o.strip()]

            if ParameterTypeRegistry.get(raw_dtype).requires_options and not options_list:
                errors.append({
                    'row': row_num, 'property_key': pkey, 'field': 'options',
                    'error': f'{raw_dtype} parameters require at least one option (pipe-separated).',
                })

            default_val = row.get('default_value', '').strip()
            if len(default_val) > 255:
                errors.append({'row': row_num, 'property_key': pkey, 'field': 'default_value', 'error': 'default_value cannot exceed 255 characters.'})
            elif ParameterTypeRegistry.get(raw_dtype).requires_options and default_val and options_list and default_val not in options_list:
                errors.append({
                    'row': row_num, 'property_key': pkey, 'field': 'default_value',
                    'error': f"default_value '{default_val}' must be one of options: {', '.join(options_list)}.",
                })

            is_req, err_req = cls.parse_bool_strict(row.get('is_required', ''), default=False)
            if err_req:
                errors.append({'row': row_num, 'property_key': pkey, 'field': 'is_required', 'error': err_req})
            is_crit, err_crit = cls.parse_bool_strict(row.get('is_critical', ''), default=False)
            if err_crit:
                errors.append({'row': row_num, 'property_key': pkey, 'field': 'is_critical', 'error': err_crit})

            is_pdf = raw_dtype == ParameterDataType.PDF
            validated.append({
                'param_key': pkey,
                'name': pname,
                'data_type': raw_dtype if raw_dtype in valid_types else ParameterDataType.TEXT,
                'unit': '' if is_pdf else unit,
                'options': options_list if ParameterTypeRegistry.get(raw_dtype).requires_options else [],
                'default_value': '' if is_pdf else default_val,
                'is_required': bool(is_req) if is_req is not None else False,
                'is_critical': bool(is_crit) if is_crit is not None else False,
                'description': row.get('description', '').strip(),
            })
        return ([] if errors else validated), errors

    @classmethod
    def validate_bom_lot_received_csv(cls, headers, rows, pu, stage):
        from backend.apps.identity.models import MasterBomComponent, StageFinishedProduct, TrackingParameter

        header_set = set(headers)
        required_cols = ['component_id', 'component_name', 'is_traceable', 'po_number', 'batch_lot', 'quantity']
        missing_cols = [c for c in required_cols if c not in header_set]
        if missing_cols:
            return [], [{
                'row': 1,
                'field': ', '.join(missing_cols),
                'error': f"Missing required CSV column(s): {', '.join(missing_cols)}. Required columns: {', '.join(required_cols)}.",
            }]

        bom_map = {
            c.component_id.strip().upper(): c
            for c in MasterBomComponent.objects.filter(production_unit=pu, is_active=True)
        }
        param_map = {p.param_key: p for p in TrackingParameter.objects.filter(production_unit=pu)}

        bom_verify_cols = {'component_id', 'component_name', 'is_traceable', 'category', 'unit', 'supplier', 'description'}
        lot_core_cols = {'po_number', 'batch_lot', 'quantity', 'serial_number', 'physical_condition', 'defect_reason', 'manufacturer', 'coc_received', 'internal_component_id'}

        errors = []
        validated = []
        seen_serials = {}

        for row_num, row in rows:
            comp_id = row.get('component_id', '').strip()
            comp_name = row.get('component_name', '').strip()
            if not comp_id:
                errors.append({'row': row_num, 'component_id': '', 'field': 'component_id', 'error': 'component_id is required.'})
                continue
            bom_comp = bom_map.get(comp_id.upper())
            if not bom_comp:
                errors.append({
                    'row': row_num, 'component_id': comp_id, 'field': 'component_id',
                    'error': f"Component '{comp_id}' was not found in the stored Master BoM for Production Unit '{pu.code}'.",
                })
                continue
            if not comp_name or comp_name.lower() != (bom_comp.component_name or '').strip().lower():
                errors.append({
                    'row': row_num, 'component_id': comp_id, 'field': 'component_name',
                    'error': f"component_name mismatch for '{bom_comp.component_id}': expected '{bom_comp.component_name}'.",
                })
            csv_traceable, err_tr = cls.parse_bool_strict(row.get('is_traceable', ''), default=None)
            if err_tr:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'is_traceable', 'error': err_tr})
            elif csv_traceable != bool(bom_comp.is_traceable):
                errors.append({
                    'row': row_num, 'component_id': comp_id, 'field': 'is_traceable',
                    'error': f"is_traceable mismatch for '{bom_comp.component_id}': expected '{bool(bom_comp.is_traceable)}'.",
                })

            for field_name, stored_val in (
                ('category', (bom_comp.category or '').strip()),
                ('unit', (bom_comp.unit or 'PCS').strip()),
                ('supplier', (bom_comp.supplier or '').strip()),
                ('description', (bom_comp.description or '').strip()),
            ):
                if field_name in header_set:
                    csv_val = row.get(field_name, '').strip()
                    if csv_val and csv_val.lower() != stored_val.lower():
                        errors.append({
                            'row': row_num, 'component_id': comp_id, 'field': field_name,
                            'error': f"{field_name} mismatch for '{bom_comp.component_id}': CSV has '{csv_val}', stored BoM has '{stored_val}'.",
                        })

            po_number = row.get('po_number', '').strip()
            batch_lot = row.get('batch_lot', '').strip()
            qty_raw = row.get('quantity', '').strip()
            if not po_number:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'po_number', 'error': 'po_number is required.'})
            if not batch_lot:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'batch_lot', 'error': 'batch_lot is required.'})

            qty_num = None
            if not qty_raw:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'quantity', 'error': 'quantity is required.'})
            else:
                try:
                    qty_num = float(qty_raw)
                    if qty_num <= 0:
                        errors.append({'row': row_num, 'component_id': comp_id, 'field': 'quantity', 'error': f"quantity must be > 0 (got '{qty_raw}')."})
                    elif bom_comp.is_traceable and not qty_num.is_integer():
                        errors.append({'row': row_num, 'component_id': comp_id, 'field': 'quantity', 'error': f"quantity for traced component '{bom_comp.component_id}' must be a whole integer."})
                except ValueError:
                    errors.append({'row': row_num, 'component_id': comp_id, 'field': 'quantity', 'error': f"Invalid numeric quantity '{qty_raw}'."})

            raw_sn = row.get('serial_number', '').strip()
            serials_list = []
            if bom_comp.is_traceable:
                if raw_sn:
                    sep = '|' if '|' in raw_sn else (';' if ';' in raw_sn else None)
                    serials_list = [s.strip() for s in (raw_sn.split(sep) if sep else [raw_sn]) if s.strip()]
                    if qty_num is not None and qty_num.is_integer() and len(serials_list) != int(qty_num):
                        errors.append({
                            'row': row_num, 'component_id': comp_id, 'field': 'serial_number',
                            'error': f'serial_number count ({len(serials_list)}) must match quantity ({int(qty_num)}).',
                        })
                    for sn_item in serials_list:
                        sn_u = sn_item.upper()
                        if sn_u in seen_serials:
                            errors.append({
                                'row': row_num, 'component_id': comp_id, 'field': 'serial_number',
                                'error': f"Duplicate serial_number '{sn_item}' in CSV (first seen on row {seen_serials[sn_u]}).",
                            })
                        else:
                            seen_serials[sn_u] = row_num
                        existing = StageFinishedProduct.objects.filter(
                            production_unit=pu, stage_key=stage.stage_key, serial_number=sn_item
                        ).first()
                        if existing and (existing.product_code or '').strip().upper() != bom_comp.component_id.strip().upper():
                            errors.append({
                                'row': row_num, 'component_id': comp_id, 'field': 'serial_number',
                                'error': f"serial_number '{sn_item}' is already assigned to '{existing.product_code}'.",
                            })
            elif raw_sn:
                errors.append({
                    'row': row_num, 'component_id': comp_id, 'field': 'serial_number',
                    'error': f"Untraced component '{bom_comp.component_id}' must not have a serial_number.",
                })

            phys_cond = row.get('physical_condition', '').strip() or 'OK'
            phys_norm = 'OK' if phys_cond.lower() == 'ok' else ('Damaged' if phys_cond.lower() in ('damaged', 'faulty', 'rejected') else None)
            if phys_norm is None:
                errors.append({'row': row_num, 'component_id': comp_id, 'field': 'physical_condition', 'error': f"Invalid physical_condition '{phys_cond}'."})
                phys_norm = 'OK'

            extra_params = {}
            for col_key in headers:
                if col_key in bom_verify_cols or col_key in lot_core_cols or not col_key:
                    continue
                val = row.get(col_key, '').strip()
                if val == '':
                    continue
                pdef = param_map.get(col_key)
                if pdef:
                    ptype = ParameterTypeRegistry.get(pdef.data_type)
                    ok, err = ptype.validate(val, options=pdef.options or [])
                    if not ok:
                        errors.append({'row': row_num, 'component_id': comp_id, 'field': col_key, 'error': err})
                    else:
                        val = ptype.normalize(val)
                extra_params[col_key] = val

            coc_val = row.get('coc_received', '').strip()
            if coc_val:
                coc_def = param_map.get('coc_received')
                allowed_coc = [str(o).strip().upper() for o in (coc_def.options if (coc_def and coc_def.options) else ['YES', 'NO', 'NA'])]
                if coc_val.upper() not in allowed_coc:
                    errors.append({'row': row_num, 'component_id': comp_id, 'field': 'coc_received', 'error': f"Invalid coc_received '{coc_val}'."})
                else:
                    coc_val = coc_val.upper()

            validated.append({
                'row': row_num,
                'bom_component': bom_comp,
                'po_number': po_number,
                'batch_lot': batch_lot,
                'quantity': qty_num if qty_num is not None else 1.0,
                'serials': serials_list,
                'physical_condition': phys_norm,
                'inspection_status': 'FAULTY' if phys_norm == 'Damaged' else 'OK',
                'defect_reason': row.get('defect_reason', '').strip(),
                'manufacturer': row.get('manufacturer', '').strip() or (bom_comp.supplier or ''),
                'coc_received': coc_val,
                'internal_component_id': row.get('internal_component_id', '').strip(),
                'extra_params': extra_params,
            })
        return ([] if errors else validated), errors
