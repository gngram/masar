"""Thin DRF file, PDF slide, parameter PDF, CSV lot import, and contact inquiry views."""
import uuid

from django.http import FileResponse, JsonResponse
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from backend.apps.identity.models import (
    ComponentPdfAttachment,
    ContactInquiry,
    PipelineStage,
    ProductionUnit,
    StageFinishedProduct,
)
from backend.masar_core.domain.component import format_qty
from backend.masar_core.domain.enums import AuditAction, ComponentStatus
from backend.masar_core.domain.production_unit import ProductionUnitDomain
from backend.masar_core.domain.work_centers import WorkCenterFactory
from backend.masar_core.managers.database_manager import DatabaseManager
from backend.masar_core.managers.file_manager import FileManager
from backend.masar_core.managers.user_manager import UserManager


def _authorize_instructions(request, pu_id, stage_key):
    pu = ProductionUnit.objects.filter(id=pu_id).first()
    if not pu:
        return None, None, JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
    stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
    if not stage:
        return None, None, JsonResponse({'error': 'Work Center not found'}, status=status.HTTP_404_NOT_FOUND)
    if stage.is_division:
        return None, None, JsonResponse({'error': 'Divisions do not have work instructions PDFs.'}, status=status.HTTP_400_BAD_REQUEST)
    if not UserManager.can_view_pu(request, pu_id):
        return None, None, JsonResponse({'error': 'Access denied to this production unit.'}, status=status.HTTP_403_FORBIDDEN)
    if not UserManager.is_admin(request, pu_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return None, None, JsonResponse({'error': f"You are not assigned to Work Center '{stage_key}'."}, status=status.HTTP_403_FORBIDDEN)
        instr_cfg = ((stage.enabled_widgets if isinstance(stage.enabled_widgets, dict) else {}) or {}).get('instructions_pdf') or {}
        if not instr_cfg.get('enabled'):
            return None, None, JsonResponse({'error': 'Instructions PDF widget is disabled for this Work Center.'}, status=status.HTTP_403_FORBIDDEN)
    return pu, stage, None


class StageInstructionsPdfByKeyView(APIView):
    def get(self, request, pu_id, stage_key):
        _, stage, err = _authorize_instructions(request, pu_id, stage_key)
        if err:
            return err
        pdf_path = FileManager.resolve_stage_pdf_abspath(stage)
        if not pdf_path or not pdf_path.is_file():
            return JsonResponse({'error': 'No instructions PDF uploaded for this Work Center.'}, status=status.HTTP_404_NOT_FOUND)
        resp = FileResponse(open(pdf_path, 'rb'), content_type='application/pdf')
        resp['Content-Disposition'] = f'inline; filename="{stage.instructions_pdf_name or "instructions.pdf"}"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-store'
        return resp


class StageInstructionsSlidesMetaView(APIView):
    def get(self, request, pu_id, stage_key):
        pu, stage, err = _authorize_instructions(request, pu_id, stage_key)
        if err:
            return err
        if not FileManager.has_stage_instructions_pdf(stage):
            return JsonResponse({'error': 'No instructions PDF uploaded for this Work Center.'}, status=status.HTTP_404_NOT_FOUND)
        slides = FileManager.ensure_stage_pdf_slides(stage)
        meta = FileManager.build_instructions_pdf_meta(stage)
        base_url = f'/api/v1/auth/production-units/{pu.id}/stages/{stage.stage_key}/instructions-pdf'
        slide_urls = [f'{base_url}/slides/{idx + 1}' for idx in range(len(slides))]
        payload = {
            'pu_id': str(pu.id),
            'pu_name': pu.name,
            'pu_code': pu.code,
            'stage_id': str(stage.id),
            'stage_key': stage.stage_key,
            'stage_name': stage.name,
            'title': meta.get('title', 'Workstation Instructions'),
            'filename': meta.get('filename', ''),
            'size_bytes': int(stage.instructions_pdf_size or 0),
            'uploaded_at': stage.instructions_pdf_updated_at.isoformat() if stage.instructions_pdf_updated_at else None,
            'uploaded_by': stage.instructions_pdf_uploaded_by or '',
            'slide_count': len(slides),
            'slide_urls': slide_urls,
            'slides': [
                {'slide_num': idx + 1, 'url': url}
                for idx, url in enumerate(slide_urls)
            ],
            'pdf_url': base_url,
        }
        return JsonResponse({**payload, 'success': True, 'data': payload})


class StageInstructionsSlideImageView(APIView):
    def get(self, request, pu_id, stage_key, slide_num):
        _, stage, err = _authorize_instructions(request, pu_id, stage_key)
        if err:
            return err
        slides = FileManager.ensure_stage_pdf_slides(stage)
        idx = int(slide_num) - 1
        if idx < 0 or idx >= len(slides):
            return JsonResponse({'error': f'Slide {slide_num} not found.'}, status=status.HTTP_404_NOT_FOUND)
        return FileResponse(open(slides[idx], 'rb'), content_type='image/png')


class StageParameterPdfUploadView(APIView):
    def post(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return JsonResponse(
                {'error': f"You are not assigned to work in Work Center '{stage_key}'."},
                status=status.HTTP_403_FORBIDDEN,
            )
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        param_key = str(request.data.get('param_key') or '').strip()
        uploaded = request.FILES.get('file') or request.FILES.get('pdf')
        product = None
        product_id = str(request.data.get('product_id') or '').strip()
        if product_id:
            try:
                product = StageFinishedProduct.objects.filter(production_unit=pu, id=uuid.UUID(product_id)).first()
            except ValueError:
                return JsonResponse({'error': 'Invalid product_id'}, status=status.HTTP_400_BAD_REQUEST)
        _, actor_name = UserManager.get_actor(request)
        try:
            att = FileManager.save_component_parameter_pdf(
                pu=pu, stage_key=stage_key, param_key=param_key,
                uploaded_file=uploaded, actor=actor_name, product=product,
            )
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        UserManager.log_audit(actor_name, 'COMPONENT_PARAMETER_PDF_UPLOADED', 'ComponentPdfAttachment', str(att.id), pu.id, {'param_key': att.param_key, 'filename': att.filename})
        ser = FileManager.serialize_component_pdf_attachment(att)
        return JsonResponse({'success': True, 'attachment': ser, 'data': ser, **ser}, status=status.HTTP_201_CREATED)


class ComponentParameterPdfDownloadView(APIView):
    def get(self, request, pu_id, attachment_id):
        if not UserManager.can_view_pu(request, pu_id):
            return JsonResponse({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)
        att = ComponentPdfAttachment.objects.filter(production_unit_id=pu_id, id=attachment_id).first()
        if not att:
            return JsonResponse({'error': 'PDF attachment not found.'}, status=status.HTTP_404_NOT_FOUND)
        pdf_path = FileManager.resolve_component_pdf_abspath(att)
        if not pdf_path or not pdf_path.is_file():
            return JsonResponse({'error': 'Stored PDF file is missing.'}, status=status.HTTP_404_NOT_FOUND)
        disposition = 'attachment' if str(request.query_params.get('download', '')).lower() in ('1', 'true', 'yes') else 'inline'
        resp = FileResponse(open(pdf_path, 'rb'), content_type='application/pdf')
        resp['Content-Disposition'] = f'{disposition}; filename="{att.filename}"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-store'
        return resp


class StageBomLotCsvImportView(APIView):
    def post(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return JsonResponse(
                {'error': f"You are not assigned to work in Work Center '{stage_key}'."},
                status=status.HTTP_403_FORBIDDEN,
            )
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return JsonResponse({'error': 'Production unit or Work Center not found.'}, status=status.HTTP_404_NOT_FOUND)
        from backend.masar_core.domain.enums import StageRole
        first_key = ProductionUnitDomain.get_first_work_center_key(pu)
        if stage.stage_key != first_key and stage.resolve_stage_role() != StageRole.INTAKE:
            return JsonResponse(
                {'error': 'BoM Lot CSV import is only allowed on the first or intake Work Center in the Production Unit.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        headers, rows, parse_err = FileManager.read_uploaded_csv(request)
        if parse_err:
            return JsonResponse({'error': parse_err, 'errors': [{'row': 1, 'error': parse_err}]}, status=status.HTTP_400_BAD_REQUEST)

        validated, errors = FileManager.validate_bom_lot_received_csv(headers, rows, pu, stage)
        if errors:
            return JsonResponse(
                {'error': f'CSV validation failed with {len(errors)} error(s).', 'errors': errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        wc = WorkCenterFactory.from_model(stage, is_first_work_center=True)
        actor_id, actor_name = UserManager.get_actor(request)
        from django.utils import timezone as dj_tz
        now_ts = dj_tz.now()
        created_count = 0
        updated_count = 0
        imported_products = []

        with DatabaseManager.atomic():
            for item in validated:
                bom_comp = item['bom_component']
                qty_str = format_qty(item['quantity'])
                row_status = ComponentStatus.WIP
                row_insp = 'PENDING'
                if bom_comp.is_traceable:
                    count = int(item['quantity'])
                    for _ in range(count):
                        sn = f"{wc.get_autotag_prefix()}{uuid.uuid4().hex[:8].upper()}"
                        imm = {
                            'is_traceable': True,
                            'intake_wip': True,
                            'Quantity': '1',
                            'quantity': '1',
                            **item['extra_params'],
                        }
                        pvals_tr = {**item['extra_params']}
                        created_p = StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=stage_key,
                            serial_number=sn,
                            product_code=bom_comp.component_id,
                            product_name=bom_comp.component_name,
                            status=row_status,
                            inspection_status=row_insp,
                            component_origin='PROCURED',
                            immutable_fields=imm,
                            parameter_values=pvals_tr,
                            reserved_by=actor_id,
                            reserved_by_name=actor_name,
                            reserved_for_stage=stage_key,
                            reserved_at=now_ts,
                            created_by=actor_name,
                        )
                        created_count += 1
                        imported_products.append({'id': str(created_p.id), 'serial_number': created_p.serial_number, 'product_code': created_p.product_code})
                else:
                    imm = {
                        'is_traceable': False,
                        'intake_wip': True,
                        'Quantity': qty_str,
                        'quantity': qty_str,
                        'initial_quantity': qty_str,
                        **item['extra_params'],
                    }
                    pvals_lot = {'quantity': qty_str, **item['extra_params']}
                    batch_sn = f"BATCH-{bom_comp.component_id}-{uuid.uuid4().hex[:6].upper()}"
                    created_lot = StageFinishedProduct.objects.create(
                        production_unit=pu,
                        stage_key=stage_key,
                        serial_number=batch_sn,
                        product_code=bom_comp.component_id,
                        product_name=bom_comp.component_name,
                        status=row_status,
                        inspection_status=row_insp,
                        component_origin='PROCURED',
                        immutable_fields=imm,
                        parameter_values=pvals_lot,
                        reserved_by=actor_id,
                        reserved_by_name=actor_name,
                        reserved_for_stage=stage_key,
                        reserved_at=now_ts,
                        created_by=actor_name,
                    )
                    created_count += 1
                    imported_products.append({'id': str(created_lot.id), 'serial_number': created_lot.serial_number, 'product_code': created_lot.product_code})

        UserManager.log_audit(actor_id, AuditAction.IMPORT_CSV, 'StageFinishedProduct', stage_key, pu.id, {'created': created_count, 'updated': updated_count})
        return JsonResponse({
            'success': True,
            'message': f'Imported {created_count} created, {updated_count} updated.',
            'created_count': created_count,
            'updated_count': updated_count,
            'total_rows': len(validated),
            'products': imported_products,
        }, status=status.HTTP_201_CREATED if created_count > 0 else status.HTTP_200_OK)


class PublicContactInquiryView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        full_name = str(request.data.get('full_name', '')).strip()
        email = str(request.data.get('email', '')).strip()
        organization = str(request.data.get('organization', '')).strip()
        message = str(request.data.get('message', '')).strip()
        if not full_name or not email or not organization or not message:
            return JsonResponse({'error': 'Full name, email, organization, and message are required.'}, status=status.HTTP_400_BAD_REQUEST)
        inq = ContactInquiry.objects.create(
            full_name=full_name[:160],
            email=email[:255],
            organization=organization[:200],
            phone=str(request.data.get('phone', '')).strip()[:64],
            interest=str(request.data.get('interest', 'Product Overview')).strip()[:120] or 'Product Overview',
            message=message,
        )
        UserManager.log_audit(email[:255], 'CONTACT_INQUIRY_SUBMITTED', 'ContactInquiry', str(inq.id))
        return JsonResponse({'success': True, 'id': str(inq.id), 'message': 'Inquiry submitted successfully.'}, status=status.HTTP_201_CREATED)
