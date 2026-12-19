import uuid
from django.utils import timezone
from django.db import models, transaction
from django.http import JsonResponse
from rest_framework.views import APIView
from rest_framework import status
from backend.apps.procurement.models import Company, PurchaseOrder, PurchaseOrderStatus

def api_response(success=True, data=None, error=None, status_code=200):
    payload = {"success": success}
    if data is not None:
        payload["data"] = data
    if error is not None:
        payload["error"] = error
    return JsonResponse(payload, status=status_code)

def serialize_po(po):
    total_ordered = po.get_total_ordered_qty()
    total_received = po.get_total_received_qty()
    fulfillment_pct = po.get_fulfillment_percentage()
    return {
        "id": str(po.id),
        "production_unit_id": str(po.production_unit_id) if po.production_unit_id else None,
        "po_number": po.po_number,
        "supplier_name": po.supplier_name,
        "status": po.status,
        "total_amount": po.total_amount,
        "currency": po.currency,
        "issued_date": po.issued_date.isoformat(),
        "expected_delivery": po.expected_delivery.isoformat() if po.expected_delivery else None,
        "created_by": str(po.created_by),
        "items": po.items or [],
        "total_ordered_qty": total_ordered,
        "total_received_qty": total_received,
        "fulfillment_percentage": fulfillment_pct,
        "created_at": po.created_at.isoformat(),
        "updated_at": po.updated_at.isoformat(),
    }

def _parse_pu_uuid(raw_pu_id):
    if not raw_pu_id:
        return None, False
    try:
        return uuid.UUID(str(raw_pu_id)), True
    except (ValueError, TypeError):
        return None, True


class PurchaseOrderListView(APIView):
    def get(self, request):
        orders = PurchaseOrder.objects.all().order_by('-issued_date')
        pu_uuid, has_filter = _parse_pu_uuid(request.query_params.get('pu_id') or request.query_params.get('pu'))
        if has_filter:
            orders = orders.filter(production_unit_id=pu_uuid) if pu_uuid else orders.none()
        return api_response(data=[serialize_po(o) for o in orders])

    def post(self, request):
        d = request.data
        po_num = d.get('po_number', '').strip()
        if not po_num:
            po_num = f"PO-{timezone.now().year}-{uuid.uuid4().hex[:4].upper()}"
        elif PurchaseOrder.objects.filter(po_number=po_num).exists():
            return api_response(success=False, error=f"Purchase order '{po_num}' already exists. Please use a unique PO number.", status_code=status.HTTP_400_BAD_REQUEST)

        supp_name = d.get('supplier_name', '').strip()
        if not supp_name:
            supp_name = "External Cleanroom Supplier"

        supp, _ = Company.objects.get_or_create(name=supp_name, defaults={'is_supplier': True})
        
        raw_items = d.get('items', [])
        normalized_items = []
        total_amount = float(d.get('total_amount', 0.0) or 0.0)
        calc_amount = 0.0

        for it in raw_items:
            item_code = it.get('item_code') or it.get('component_id') or f"ITEM-{uuid.uuid4().hex[:6].upper()}"
            name = it.get('name') or it.get('component_name') or item_code
            qty = float(it.get('quantity', 1) or 1)
            received_qty = float(it.get('received_quantity', 0) or 0)
            unit = it.get('unit', 'pcs') or 'pcs'
            price = float(it.get('unit_price', 0.0) or 0.0)
            calc_amount += (qty * price)
            normalized_items.append({
                "item_code": item_code,
                "name": name,
                "quantity": qty,
                "received_quantity": received_qty,
                "unit": unit,
                "unit_price": price,
                "description": it.get('description', '')
            })

        if total_amount == 0.0 and calc_amount > 0:
            total_amount = calc_amount

        raw_status = d.get('status', '').strip()
        status_map = {
            'OPENED': PurchaseOrderStatus.OPENED,
            'OPEN': PurchaseOrderStatus.OPENED,
            'DRAFT': PurchaseOrderStatus.OPENED,
            'SUBMITTED': PurchaseOrderStatus.SUBMITTED,
            'ORDERED': PurchaseOrderStatus.SUBMITTED,
            'APPROVED': PurchaseOrderStatus.SUBMITTED,
            'PARTIALLY_RECEIVED': PurchaseOrderStatus.PARTIALLY_RECEIVED,
            'PARTIALLY RECEIVED': PurchaseOrderStatus.PARTIALLY_RECEIVED,
            'RECEIVED': PurchaseOrderStatus.RECEIVED,
            'FULFILLED': PurchaseOrderStatus.RECEIVED,
            'CLOSED': PurchaseOrderStatus.CLOSED,
            'CANCELLED': PurchaseOrderStatus.CLOSED,
        }
        initial_status = status_map.get(raw_status.upper(), PurchaseOrderStatus.OPENED) if raw_status else PurchaseOrderStatus.OPENED

        pu_uuid, _ = _parse_pu_uuid(d.get('production_unit_id') or d.get('pu_id'))
        po = PurchaseOrder.objects.create(
            production_unit_id=pu_uuid,
            po_number=po_num,
            supplier=supp,
            supplier_name=supp_name,
            status=initial_status,
            total_amount=total_amount,
            currency=d.get('currency', 'USD'),
            items=normalized_items
        )
        return api_response(data=serialize_po(po), status_code=status.HTTP_201_CREATED)

class PurchaseOrderDetailView(APIView):
    def get(self, request, po_id):
        po = None
        try:
            po_uuid = uuid.UUID(str(po_id))
            po = PurchaseOrder.objects.filter(id=po_uuid).first()
        except (ValueError, TypeError):
            pass
        if not po:
            po = PurchaseOrder.objects.filter(po_number=str(po_id)).first()
        if not po:
            return api_response(success=False, error="Purchase order not found", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=serialize_po(po))

class PurchaseOrderReceiveView(APIView):
    """POST /api/v1/procurement/orders/<po_id>/receive: Record receipt against a Purchase Order."""
    def post(self, request, po_id):
        from backend.apps.identity.models import MasterBomComponent, ProductionUnit, StageFinishedProduct
        from backend.masar_core.domain.component import TrackedComponent
        from backend.masar_core.domain.production_unit import ProductionUnitDomain
        from backend.masar_core.managers.user_manager import UserManager

        # 1. Look up Purchase Order by UUID or PO number
        po = None
        try:
            val_uuid = uuid.UUID(str(po_id))
            po = PurchaseOrder.objects.filter(id=val_uuid).first()
        except (ValueError, TypeError):
            pass
        if not po:
            po = PurchaseOrder.objects.filter(po_number=str(po_id)).first()

        if not po:
            return api_response(success=False, error="Purchase order not found", status_code=status.HTTP_404_NOT_FOUND)

        data = request.data
        received_items = data.get('received_items', [])
        operator = data.get('operator') or 'Cleanroom Receiving Operator'
        pu_id = data.get('pu_id', '')

        # 2. Resolve Production Unit
        pu = None
        if pu_id:
            try:
                pu_uuid = uuid.UUID(str(pu_id))
                pu = ProductionUnit.objects.filter(id=pu_uuid).first()
            except (ValueError, TypeError):
                pass
            if not pu:
                pu = ProductionUnit.objects.filter(code=str(pu_id)).first()
        if not pu:
            pu = ProductionUnit.objects.first()

        if UserManager.is_authenticated_admin(request, pu.id if pu else None):
            return api_response(
                success=False,
                error="Administrators can configure the production unit and view status, but cannot perform workstation receiving operations.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        receiving_stage_key = (ProductionUnitDomain.get_first_work_center_key(pu) if pu else '') or 'RECEIVE'

        current_items = list(po.items or [])
        receipts_created = []

        with transaction.atomic():
            for rec in received_items:
                item_code = rec.get('item_code', '').strip()
                item_name = rec.get('name', '').strip() or item_code
                received_qty = float(rec.get('received_qty', 0) or 0)
                faulty_qty = float(rec.get('faulty_qty', 0) or 0)
                defect_reason = rec.get('defect_reason', '').strip()
                storage_location = rec.get('storage_location', '').strip() or 'Cleanroom Inbound Receiving'

                if received_qty <= 0:
                    continue

                # Update line item in PO
                matched = False
                for line_item in current_items:
                    if line_item.get('item_code') == item_code or line_item.get('name') == item_name:
                        curr_rec = float(line_item.get('received_quantity', 0) or 0)
                        line_item['received_quantity'] = curr_rec + received_qty
                        matched = True
                        break
                if not matched:
                    current_items.append({
                        "item_code": item_code,
                        "name": item_name,
                        "quantity": received_qty,
                        "received_quantity": received_qty,
                        "unit": rec.get('unit', 'pcs') or 'pcs',
                        "unit_price": 0.0
                    })

                conforming_qty = max(0.0, received_qty - faulty_qty)
                unit_str = rec.get('unit', 'pcs') or 'pcs'
                serial_numbers = rec.get('serial_numbers') or []
                faulty_serial_numbers = rec.get('faulty_serial_numbers') or []
                batch_lot = str(rec.get('batch_lot') or rec.get('batch_number') or '').strip()

                bom_comp = (
                    MasterBomComponent.objects.filter(
                        models.Q(production_unit=pu) | models.Q(production_unit__isnull=True),
                        component_id__iexact=item_code,
                    ).first()
                    if pu and item_code
                    else None
                )
                item_is_traceable = True if (bom_comp is None) else bool(bom_comp.is_traceable)

                # Non-traceable items: record a single batch row tracing only batch_lot, po_number, and quantity
                if pu and not item_is_traceable:
                    if conforming_qty > 0:
                        qty_val = str(int(conforming_qty) if conforming_qty.is_integer() else conforming_qty)
                        batch_sn = TrackedComponent.generate_batch_key(item_code, batch_lot)
                        nt_imm = {
                            "is_traceable": False,
                            "po_number": po.po_number,
                            "quantity": qty_val,
                            "Quantity": qty_val,
                        }
                        nt_params = {"po_number": po.po_number, "quantity": qty_val}
                        if batch_lot:
                            nt_imm["batch_lot"] = batch_lot
                            nt_params["batch_lot"] = batch_lot
                        StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=receiving_stage_key,
                            serial_number=batch_sn,
                            product_code=item_code,
                            product_name=item_name,
                            status='AVAILABLE',
                            inspection_status='PENDING',
                            component_origin='PROCURED',
                            immutable_fields=nt_imm,
                            parameter_values=nt_params,
                            created_by=operator,
                        )
                        receipts_created.append(batch_sn)

                    if faulty_qty > 0:
                        f_qty_val = str(int(faulty_qty) if faulty_qty.is_integer() else faulty_qty)
                        defect_desc = defect_reason or "Damaged upon receipt / non-conforming packaging"
                        faulty_batch_sn = TrackedComponent.generate_batch_key(f"FAULTY-{item_code}", batch_lot)
                        f_imm = {
                            "is_traceable": False,
                            "po_number": po.po_number,
                            "quantity": f_qty_val,
                            "Quantity": f_qty_val,
                        }
                        f_params = {"po_number": po.po_number, "quantity": f_qty_val}
                        if batch_lot:
                            f_imm["batch_lot"] = batch_lot
                            f_params["batch_lot"] = batch_lot
                        StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=receiving_stage_key,
                            serial_number=faulty_batch_sn,
                            product_code=item_code,
                            product_name=item_name,
                            status='FAULTY',
                            inspection_status='FAULTY',
                            defect_reason=defect_desc,
                            component_origin='PROCURED',
                            immutable_fields=f_imm,
                            parameter_values=f_params,
                            created_by=operator,
                        )
                        receipts_created.append(faulty_batch_sn)
                    continue

                # Create StageFinishedProduct for each conforming item unit (each traceable with unique ID)
                if pu and conforming_qty > 0:
                    conf_count = int(conforming_qty)
                    for idx in range(conf_count):
                        if idx < len(serial_numbers) and str(serial_numbers[idx]).strip():
                            unit_sn = str(serial_numbers[idx]).strip()
                        else:
                            unit_sn = f"SN-{item_code}-{uuid.uuid4().hex[:6].upper()}-{str(idx + 1).zfill(2)}"

                        while StageFinishedProduct.objects.filter(serial_number=unit_sn).exists():
                            unit_sn = f"SN-{item_code}-{uuid.uuid4().hex[:6].upper()}-{str(idx + 1).zfill(2)}"

                        StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=receiving_stage_key,
                            serial_number=unit_sn,
                            product_code=item_code,
                            product_name=item_name,
                            status='AVAILABLE',
                            inspection_status='PENDING',
                            component_origin='PROCURED',
                            immutable_fields={
                                "po_number": po.po_number,
                                "supplier": po.supplier_name,
                                "quantity": 1.0,
                                "Quantity": "1",
                                "unit": unit_str,
                                "received_date": timezone.now().isoformat(),
                                "storage_location": storage_location,
                                "is_traceable": True,
                                "unit_index": idx + 1,
                                "total_batch_qty": conf_count
                            },
                            created_by=operator
                        )
                        receipts_created.append(unit_sn)

                # Create StageFinishedProduct for each faulty / damaged item unit (each traceable with unique ID)
                if pu and faulty_qty > 0:
                    fault_count = int(faulty_qty)
                    defect_desc = defect_reason or "Damaged upon receipt / non-conforming packaging"
                    for f_idx in range(fault_count):
                        if f_idx < len(faulty_serial_numbers) and str(faulty_serial_numbers[f_idx]).strip():
                            faulty_sn = str(faulty_serial_numbers[f_idx]).strip()
                        else:
                            faulty_sn = f"FAULTY-{item_code}-{uuid.uuid4().hex[:6].upper()}-{str(f_idx + 1).zfill(2)}"

                        while StageFinishedProduct.objects.filter(serial_number=faulty_sn).exists():
                            faulty_sn = f"FAULTY-{item_code}-{uuid.uuid4().hex[:6].upper()}-{str(f_idx + 1).zfill(2)}"

                        StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=receiving_stage_key,
                            serial_number=faulty_sn,
                            product_code=item_code,
                            product_name=item_name,
                            status='FAULTY',
                            inspection_status='FAULTY',
                            defect_reason=defect_desc,
                            component_origin='PROCURED',
                            immutable_fields={
                                "po_number": po.po_number,
                                "supplier": po.supplier_name,
                                "quantity": 1.0,
                                "Quantity": "1",
                                "unit": unit_str,
                                "received_date": timezone.now().isoformat(),
                                "quarantine_location": storage_location,
                                "defect_reason": defect_desc,
                                "is_traceable": True,
                                "unit_index": f_idx + 1
                            },
                            created_by=operator
                        )
                        receipts_created.append(faulty_sn)

            po.items = current_items

            # Determine updated status
            total_ord = po.get_total_ordered_qty()
            total_rec = po.get_total_received_qty()
            if total_ord > 0 and total_rec >= total_ord:
                po.status = PurchaseOrderStatus.RECEIVED
            elif total_rec > 0:
                po.status = PurchaseOrderStatus.PARTIALLY_RECEIVED
            po.save()

        serialized = serialize_po(po)
        serialized["receipts_created"] = receipts_created
        return api_response(data=serialized)


class PurchaseOrderItemAddView(APIView):
    """POST /api/v1/procurement/orders/<po_id>/items: Add item to an Opened Purchase Order."""
    def post(self, request, po_id):
        po = None
        try:
            val_uuid = uuid.UUID(str(po_id))
            po = PurchaseOrder.objects.filter(id=val_uuid).first()
        except (ValueError, TypeError):
            pass
        if not po:
            po = PurchaseOrder.objects.filter(po_number=str(po_id)).first()

        if not po:
            return api_response(success=False, error="Purchase order not found", status_code=status.HTTP_404_NOT_FOUND)

        # Items can be added to an order only if an order is in open state
        if po.status not in (PurchaseOrderStatus.OPENED, 'OPENED', 'Opened', 'Open', 'OPEN'):
            return api_response(
                success=False,
                error=f"Items can only be added to a purchase order in 'Opened' state. Current order status is '{po.status}'.",
                status_code=status.HTTP_400_BAD_REQUEST
            )

        d = request.data
        item_code = d.get('item_code', '').strip()
        name = d.get('name', '').strip() or item_code
        try:
            quantity = float(d.get('quantity', 1) or 1)
        except (ValueError, TypeError):
            quantity = 1.0

        if not item_code:
            return api_response(success=False, error="Item code is required", status_code=status.HTTP_400_BAD_REQUEST)
        if quantity <= 0:
            return api_response(success=False, error="Quantity must be greater than zero", status_code=status.HTTP_400_BAD_REQUEST)

        unit = d.get('unit', 'pcs') or 'pcs'
        try:
            unit_price = float(d.get('unit_price', 0.0) or 0.0)
        except (ValueError, TypeError):
            unit_price = 0.0

        description = d.get('description', '').strip()

        current_items = list(po.items or [])
        matched = False
        for it in current_items:
            if it.get('item_code') == item_code:
                curr_q = float(it.get('quantity', 0) or 0)
                it['quantity'] = curr_q + quantity
                if unit_price > 0:
                    it['unit_price'] = unit_price
                matched = True
                break

        if not matched:
            current_items.append({
                "item_code": item_code,
                "name": name,
                "quantity": quantity,
                "received_quantity": 0.0,
                "unit": unit,
                "unit_price": unit_price,
                "description": description
            })

        po.items = current_items
        po.total_amount = sum(float(it.get('quantity', 0) or 0) * float(it.get('unit_price', 0) or 0) for it in current_items)
        po.save()

        return api_response(data=serialize_po(po), status_code=status.HTTP_200_OK)


class PurchaseOrderStatusUpdateView(APIView):
    """POST /api/v1/procurement/orders/<po_id>/status: Update status of a Purchase Order."""
    def post(self, request, po_id):
        po = None
        try:
            val_uuid = uuid.UUID(str(po_id))
            po = PurchaseOrder.objects.filter(id=val_uuid).first()
        except (ValueError, TypeError):
            pass
        if not po:
            po = PurchaseOrder.objects.filter(po_number=str(po_id)).first()

        if not po:
            return api_response(success=False, error="Purchase order not found", status_code=status.HTTP_404_NOT_FOUND)

        req_status = request.data.get('status', '').strip()
        status_map = {
            'OPENED': PurchaseOrderStatus.OPENED,
            'OPEN': PurchaseOrderStatus.OPENED,
            'SUBMITTED': PurchaseOrderStatus.SUBMITTED,
            'PARTIALLY_RECEIVED': PurchaseOrderStatus.PARTIALLY_RECEIVED,
            'PARTIALLY RECEIVED': PurchaseOrderStatus.PARTIALLY_RECEIVED,
            'RECEIVED': PurchaseOrderStatus.RECEIVED,
            'CLOSED': PurchaseOrderStatus.CLOSED,
        }
        normalized = status_map.get(req_status.upper())
        if not normalized:
            return api_response(
                success=False,
                error=f"Invalid status '{req_status}'. Allowed statuses: Opened, Submitted, Partially Received, Received, Closed",
                status_code=status.HTTP_400_BAD_REQUEST
            )

        if normalized == PurchaseOrderStatus.SUBMITTED:
            if not po.items or len(po.items) == 0:
                return api_response(
                    success=False,
                    error="Cannot submit an empty purchase order. Please add at least one item first.",
                    status_code=status.HTTP_400_BAD_REQUEST
                )

        po.status = normalized
        po.save()
        return api_response(data=serialize_po(po), status_code=status.HTTP_200_OK)


class SupplierListView(APIView):
    def get(self, request):
        suppliers = (
            Company.objects.filter(is_supplier=True)
            .annotate(orders_count=models.Count('orders'))
            .order_by('name')
        )
        res = []
        for s in suppliers:
            res.append({
                "id": str(s.id),
                "name": s.name,
                "description": s.description,
                "website": s.website,
                "orders_count": s.orders_count,
            })
        return api_response(data=res)

class ProcurementCardView(APIView):
    def get(self, request):
        qs = PurchaseOrder.objects.all().order_by('-issued_date')
        pu_uuid, has_filter = _parse_pu_uuid(request.query_params.get('pu_id') or request.query_params.get('pu'))
        if has_filter:
            qs = qs.filter(production_unit_id=pu_uuid) if pu_uuid else qs.none()
        orders = list(qs)
        open_statuses = {
            PurchaseOrderStatus.OPENED, PurchaseOrderStatus.SUBMITTED, PurchaseOrderStatus.PARTIALLY_RECEIVED,
            'DRAFT', 'SUBMITTED', 'APPROVED', 'OPENED', 'ORDERED', 'PARTIALLY_RECEIVED',
        }
        pending_statuses = {
            PurchaseOrderStatus.SUBMITTED, PurchaseOrderStatus.PARTIALLY_RECEIVED,
            'SUBMITTED', 'APPROVED', 'ORDERED', 'PARTIALLY_RECEIVED',
        }
        spend_statuses = {
            PurchaseOrderStatus.SUBMITTED, PurchaseOrderStatus.PARTIALLY_RECEIVED,
            PurchaseOrderStatus.RECEIVED, PurchaseOrderStatus.CLOSED,
            'SUBMITTED', 'APPROVED', 'FULFILLED', 'RECEIVED', 'CLOSED',
        }
        open_orders = sum(1 for o in orders if o.status in open_statuses)
        pending_delivery = sum(1 for o in orders if o.status in pending_statuses)
        monthly_spend = sum(float(o.total_amount or 0.0) for o in orders if o.status in spend_statuses)

        from backend.masar_core.domain.status import ProcurementStatus
        summary = ProcurementStatus(production_unit_id=str(pu_uuid) if pu_uuid else None).to_dict()

        return api_response(data={
            "production_unit_id": str(pu_uuid) if pu_uuid else None,
            "summary": summary,
            "open_orders_count": open_orders,
            "pending_delivery_count": pending_delivery,
            "pending_coc_inspections": pending_delivery,
            "monthly_spend_usd": monthly_spend,
            "orders": [serialize_po(o) for o in orders]
        })
