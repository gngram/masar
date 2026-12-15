"""Secure PDF parameter attachment storage, validation, and reference helpers."""
import hashlib
import os
import re
import uuid
from pathlib import Path

from django.conf import settings

MAX_PARAMETER_PDF_BYTES = 25 * 1024 * 1024  # 25 MB limit
PDF_MAGIC_HEADER = b'%PDF-'
PDF_REF_PATTERN = re.compile(
    r'^pdf:([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}):(.+)$'
)


def get_component_pdfs_root() -> Path:
    root = Path(settings.DATA_DIR) / 'component_pdfs'
    root.mkdir(parents=True, exist_ok=True)
    return root


def sanitize_pdf_filename(raw_name: str) -> str:
    base = os.path.basename(str(raw_name or 'attachment.pdf')).strip()
    base = re.sub(r'[^A-Za-z0-9._ -]+', '_', base).strip(' .')
    if not base:
        base = 'attachment.pdf'
    if not base.lower().endswith('.pdf'):
        base += '.pdf'
    return base[:200]


def format_pdf_param_ref(attachment) -> str:
    """Return canonical token stored in product parameter_values / immutable_fields."""
    return f"pdf:{attachment.id}:{attachment.filename}"


def parse_pdf_param_ref(value) -> tuple[str, str] | None:
    """Parse canonical `pdf:<uuid>:<filename>` token; returns (uuid_str, filename) or None."""
    if isinstance(value, dict) and 'value' in value:
        value = value.get('value')
    text = str(value or '').strip()
    if not text:
        return None
    m = PDF_REF_PATTERN.match(text)
    if not m:
        return None
    return m.group(1), m.group(2)


def extract_pdf_refs_from_dicts(*value_dicts) -> list[dict]:
    """Return deduplicated list of `{param_key, id, filename, ref}` found across parameter dicts."""
    found = []
    seen_ids = set()
    for d in value_dicts:
        if not isinstance(d, dict):
            continue
        for key, raw_val in d.items():
            parsed = parse_pdf_param_ref(raw_val)
            if not parsed:
                continue
            att_id, fname = parsed
            if att_id in seen_ids:
                continue
            seen_ids.add(att_id)
            found.append({
                "param_key": str(key),
                "id": att_id,
                "filename": fname,
                "ref": f"pdf:{att_id}:{fname}",
            })
    return found


def resolve_component_pdf_abspath(attachment) -> Path | None:
    rel = (getattr(attachment, 'storage_path', '') or '').strip()
    if not rel:
        return None
    root = get_component_pdfs_root().resolve()
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def save_component_parameter_pdf(
    pu,
    stage_key: str,
    param_key: str,
    uploaded_file,
    actor: str = 'Operator',
    product=None,
):
    """Validate and atomically store a PDF file attached to a component parameter."""
    from identity.models import ComponentPdfAttachment

    if uploaded_file is None:
        raise ValueError("A PDF file is required.")

    clean_param_key = re.sub(r'\s+', '_', str(param_key or '').strip().lower())
    if not clean_param_key or len(clean_param_key) > 64:
        raise ValueError("A valid parameter key is required.")

    orig_name = getattr(uploaded_file, 'name', '') or ''
    if not orig_name.lower().endswith('.pdf'):
        raise ValueError("Only PDF (.pdf) files are allowed.")

    raw_bytes = uploaded_file.read()
    if not raw_bytes:
        raise ValueError("Uploaded PDF file is empty.")
    if len(raw_bytes) > MAX_PARAMETER_PDF_BYTES:
        raise ValueError("PDF file exceeds the maximum allowed size of 25 MB.")
    if not raw_bytes[:1024].lstrip().startswith(PDF_MAGIC_HEADER):
        raise ValueError("Invalid PDF file signature. Please upload a valid PDF document.")

    safe_name = sanitize_pdf_filename(orig_name)
    digest = hashlib.sha256(raw_bytes).hexdigest()
    attachment_id = uuid.uuid4()

    root = get_component_pdfs_root().resolve()
    pu_dir = root / str(pu.id)
    pu_dir.mkdir(parents=True, exist_ok=True)

    rel_path = f"{pu.id}/{attachment_id}.pdf"
    dest_path = (root / rel_path).resolve()
    tmp_path = (pu_dir / f".{attachment_id}.pdf.tmp").resolve()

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


def serialize_component_pdf_attachment(attachment) -> dict:
    return {
        "id": str(attachment.id),
        "production_unit_id": str(attachment.production_unit_id),
        "product_id": str(attachment.product_id) if attachment.product_id else None,
        "stage_key": attachment.stage_key,
        "param_key": attachment.param_key,
        "filename": attachment.filename,
        "size_bytes": int(attachment.size_bytes or 0),
        "sha256": attachment.sha256,
        "uploaded_by": attachment.uploaded_by,
        "created_at": attachment.created_at.isoformat() if attachment.created_at else None,
        "ref": format_pdf_param_ref(attachment),
        "download_url": f"/api/v1/auth/production-units/{attachment.production_unit_id}/parameter-pdfs/{attachment.id}",
    }


def link_pdf_attachments_to_product(pu, product, *value_dicts) -> int:
    """Link any `pdf:<uuid>:<filename>` attachments referenced by product values to `product`."""
    from identity.models import ComponentPdfAttachment

    if not pu or not product:
        return 0

    attachment_ids = set()
    for d in value_dicts:
        if not isinstance(d, dict):
            continue
        for val in d.values():
            parsed = parse_pdf_param_ref(val)
            if parsed:
                attachment_ids.add(parsed[0])

    if not attachment_ids:
        return 0

    return ComponentPdfAttachment.objects.filter(
        production_unit=pu,
        id__in=list(attachment_ids),
        product__isnull=True,
    ).update(product=product)
