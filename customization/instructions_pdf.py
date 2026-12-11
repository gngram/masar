"""Secure PDF work-instructions storage, validation, and slide-rendering helpers."""
import os
import re
import shutil
import subprocess
from pathlib import Path
from django.conf import settings
from django.utils import timezone

MAX_INSTRUCTIONS_PDF_BYTES = 25 * 1024 * 1024  # 25 MB limit
PDF_MAGIC_HEADER = b'%PDF-'


def get_instructions_root() -> Path:
    root = Path(settings.DATA_DIR) / 'stage_instructions'
    root.mkdir(parents=True, exist_ok=True)
    return root


def sanitize_pdf_filename(raw_name: str) -> str:
    base = os.path.basename(str(raw_name or 'instructions.pdf')).strip()
    base = re.sub(r'[^A-Za-z0-9._ -]+', '_', base).strip(' .')
    if not base:
        base = 'instructions.pdf'
    if not base.lower().endswith('.pdf'):
        base += '.pdf'
    return base[:200]


def resolve_stage_pdf_abspath(stage) -> Path | None:
    rel = (getattr(stage, 'instructions_pdf_path', '') or '').strip()
    if not rel:
        return None
    root = get_instructions_root().resolve()
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def resolve_stage_slides_dir(stage) -> Path:
    root = get_instructions_root().resolve()
    pu_dir = root / str(stage.production_unit_id)
    return (pu_dir / f'{stage.id}_slides').resolve()


def has_stage_instructions_pdf(stage) -> bool:
    p = resolve_stage_pdf_abspath(stage)
    return bool(p and p.is_file() and p.stat().st_size > 0)


def is_instructions_pdf_widget_enabled(stage) -> bool:
    if not stage or stage.is_composite_unit:
        return False
    widgets = stage.enabled_widgets if isinstance(stage.enabled_widgets, dict) else {}
    cfg = widgets.get('instructions_pdf')
    if not isinstance(cfg, dict):
        return False
    return bool(cfg.get('enabled') is True)


def build_instructions_pdf_widget_meta(stage, existing_cfg=None) -> dict:
    """Return canonical widget configuration merged with live PDF file metadata."""
    if stage and stage.is_composite_unit:
        return {}
    if existing_cfg is None:
        widgets = (stage.enabled_widgets if stage and isinstance(stage.enabled_widgets, dict) else {}) or {}
        existing_cfg = widgets.get('instructions_pdf') if isinstance(widgets.get('instructions_pdf'), dict) else {}
    enabled = bool(existing_cfg.get('enabled') is True)
    title = str(existing_cfg.get('title') or 'Workstation Instructions').strip()[:120] or 'Workstation Instructions'
    pdf_exists = has_stage_instructions_pdf(stage) if stage else False
    return {
        'enabled': enabled,
        'title': title,
        'has_pdf': pdf_exists,
        'filename': (stage.instructions_pdf_name or '') if pdf_exists else '',
        'size_bytes': int(stage.instructions_pdf_size or 0) if pdf_exists else 0,
        'uploaded_at': stage.instructions_pdf_updated_at.isoformat() if (pdf_exists and stage.instructions_pdf_updated_at) else '',
        'uploaded_by': (stage.instructions_pdf_uploaded_by or '') if pdf_exists else '',
    }


def merge_widgets_with_instructions_meta(stage, incoming_widgets: dict) -> dict:
    """Preserve uploaded PDF file metadata when stage widgets JSON is updated."""
    merged = dict(incoming_widgets or {})
    if stage.is_composite_unit:
        return {}
    raw_pdf_cfg = merged.get('instructions_pdf')
    if not isinstance(raw_pdf_cfg, dict):
        prev_widgets = stage.enabled_widgets if isinstance(stage.enabled_widgets, dict) else {}
        raw_pdf_cfg = prev_widgets.get('instructions_pdf') if isinstance(prev_widgets.get('instructions_pdf'), dict) else {}
    merged['instructions_pdf'] = build_instructions_pdf_widget_meta(stage, raw_pdf_cfg)
    return merged


def save_stage_instructions_pdf(stage, uploaded_file, actor: str = 'Admin', title=None, enable=None):
    """Validate and atomically store a PDF instructions file for a standalone unit or subunit."""
    if stage.is_composite_unit:
        raise ValueError("Composite units cannot hold widgets or instructions PDFs. Configure on a standalone unit or subunit.")
    if uploaded_file is None:
        raise ValueError("A PDF file is required.")

    orig_name = getattr(uploaded_file, 'name', '') or ''
    if not orig_name.lower().endswith('.pdf'):
        raise ValueError("Only PDF (.pdf) files are allowed for workstation instructions.")

    raw_bytes = uploaded_file.read()
    if not raw_bytes:
        raise ValueError("Uploaded PDF file is empty.")
    if len(raw_bytes) > MAX_INSTRUCTIONS_PDF_BYTES:
        raise ValueError("PDF file exceeds the maximum allowed size of 25 MB.")
    if not raw_bytes[:1024].lstrip().startswith(PDF_MAGIC_HEADER):
        raise ValueError("Invalid PDF file signature. Please upload a valid PDF document.")

    safe_name = sanitize_pdf_filename(orig_name)
    root = get_instructions_root().resolve()
    pu_dir = root / str(stage.production_unit_id)
    pu_dir.mkdir(parents=True, exist_ok=True)

    rel_path = f"{stage.production_unit_id}/{stage.id}.pdf"
    dest_path = (root / rel_path).resolve()
    tmp_path = (pu_dir / f".{stage.id}.pdf.tmp").resolve()

    with open(tmp_path, 'wb') as f:
        f.write(raw_bytes)
    os.replace(tmp_path, dest_path)

    # Clear cached slide PNGs so next viewer request re-renders fresh slides
    slides_dir = resolve_stage_slides_dir(stage)
    if slides_dir.exists():
        shutil.rmtree(slides_dir, ignore_errors=True)

    now = timezone.now()
    stage.instructions_pdf_path = rel_path
    stage.instructions_pdf_name = safe_name
    stage.instructions_pdf_size = len(raw_bytes)
    stage.instructions_pdf_updated_at = now
    stage.instructions_pdf_uploaded_by = str(actor or 'Admin')[:255]

    widgets = dict(stage.enabled_widgets) if isinstance(stage.enabled_widgets, dict) else {}
    pdf_cfg = dict(widgets.get('instructions_pdf')) if isinstance(widgets.get('instructions_pdf'), dict) else {}
    if title is not None and str(title).strip():
        pdf_cfg['title'] = str(title).strip()[:120]
    if enable is not None:
        pdf_cfg['enabled'] = bool(enable)
    elif 'enabled' not in pdf_cfg:
        pdf_cfg['enabled'] = True
    widgets['instructions_pdf'] = build_instructions_pdf_widget_meta(stage, pdf_cfg)
    stage.enabled_widgets = widgets
    stage.save()
    return stage


def delete_stage_instructions_pdf(stage, save_model: bool = True):
    """Remove stored PDF instructions file and cached slides for a stage."""
    pdf_path = resolve_stage_pdf_abspath(stage)
    if pdf_path and pdf_path.exists():
        try:
            pdf_path.unlink()
        except OSError:
            pass
    slides_dir = resolve_stage_slides_dir(stage)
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
        widgets['instructions_pdf'] = build_instructions_pdf_widget_meta(stage, pdf_cfg)
        stage.enabled_widgets = widgets

    if save_model:
        stage.save()


def _sort_slide_files(files: list[Path]) -> list[Path]:
    def key_fn(p: Path):
        m = re.search(r'(\d+)$', p.stem)
        return (int(m.group(1)) if m else 0, p.name)
    return sorted(files, key=key_fn)


def ensure_stage_pdf_slides(stage) -> list[Path]:
    """Render and cache PNG slide images for each PDF page using pdftoppm."""
    pdf_path = resolve_stage_pdf_abspath(stage)
    if not pdf_path or not pdf_path.is_file():
        return []

    slides_dir = resolve_stage_slides_dir(stage)
    pdf_mtime = pdf_path.stat().st_mtime

    if slides_dir.is_dir():
        existing = _sort_slide_files(list(slides_dir.glob('slide-*.png')))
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

    return _sort_slide_files(list(slides_dir.glob('slide-*.png')))
