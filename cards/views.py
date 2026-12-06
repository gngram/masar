from django.utils import timezone
from django.db import models
from django.http import JsonResponse
from rest_framework.views import APIView
from production.models import ProductionUnit
from stock.models import StockItem
from procurement.models import PurchaseOrder
from identity.models import (
    PipelineStage, StageFinishedProduct, UserRole
)

def api_response(success=True, data=None, error=None, status_code=200):
    payload = {"success": success}
    if data is not None:
        payload["data"] = data
    if error is not None:
        payload["error"] = error
    return JsonResponse(payload, status=status_code)

class DashboardCardView(APIView):
    def get(self, request):
        pu_id = request.query_params.get('pu_id') or request.query_params.get('pu')

        # Base filter queries
        prod_filter = models.Q()
        stage_filter = models.Q()
        if pu_id:
            prod_filter &= models.Q(production_unit_id=pu_id)
            stage_filter &= models.Q(production_unit_id=pu_id)

        all_products = StageFinishedProduct.objects.filter(prod_filter)
        all_stages = PipelineStage.objects.filter(stage_filter).order_by('sequence_num')

        # 1. STAGES STATUS ACCUMULATOR (across all users)
        stages_status = []
        for st in all_stages:
            st_prods = all_products.filter(stage_key=st.stage_key)
            if st.stage_key in ['VERIFY', 'INSPECT', 'VERIFY_STORE', 'ITP-02']:
                # Include pending intakes from receive
                intakes = all_products.filter(stage_key__in=['RECEIVE', 'ITP-01'], status__in=['PENDING_INSPECTION', 'AVAILABLE'])
                wip_count = st_prods.filter(status__in=['AVAILABLE', 'PENDING_INSPECTION']).count() + intakes.count()
            else:
                wip_count = st_prods.exclude(status__in=['DONE', 'COMPLETED', 'RELEASED', 'INSPECTED']).count()

            completed_count = st_prods.filter(status__in=['DONE', 'COMPLETED', 'RELEASED', 'INSPECTED']).count()
            faulty_count = st_prods.filter(models.Q(inspection_status='FAULTY') | models.Q(status='REJECTED')).count()

            # Active personnel assigned to this stage
            roles_count = UserRole.objects.filter(role__contains=f":{st.stage_key}").count()
            if roles_count == 0:
                roles_count = UserRole.objects.filter(role__in=['LINE_ENGINEER', 'AssemblyOperator', 'QAInspector']).count()

            health = "NOMINAL"
            if faulty_count > 0:
                health = "QUARANTINE_ALERT"
            elif wip_count >= 5:
                health = "HIGH_WIP"
            elif wip_count > 0:
                health = "ACTIVE"

            cat = st.resolve_unit_category()
            stages_status.append({
                "stage_key": st.stage_key,
                "name": st.name,
                "sequence_num": st.sequence_num,
                "parent_stage_key": st.parent_stage_key or "",
                "unit_category": cat,
                "is_composite_unit": st.is_composite_unit,
                "is_standalone_unit": st.is_standalone_unit,
                "is_subunit": st.is_subunit,
                "is_subassembly": st.is_subunit,
                "wip_units_count": wip_count,
                "completed_units_count": completed_count,
                "faulty_count": faulty_count,
                "total_units": st_prods.count(),
                "health_status": health,
                "active_operators_count": roles_count
            })

        # 2. INVENTORY METRICS (Available units in Store / Scan)
        store_prods = all_products.filter(
            stage_key__in=['SCAN', 'VERIFY_STORE', 'STORE', 'STORE_KIT', 'ITP-03'],
            status='AVAILABLE',
            inspection_status='OK'
        ).order_by('-created_at')

        stock_items_count = int(StockItem.objects.aggregate(total=models.Sum('quantity_on_hand'))['total'] or 0)
        inventory_available_units = store_prods.count() + stock_items_count
        critical_stock = StockItem.objects.filter(quantity_on_hand__lte=models.F('reorder_point')).count()

        store_items_summary = [
            {
                "serial_number": p.serial_number,
                "product_name": p.product_name,
                "product_code": p.product_code,
                "quantity": (p.immutable_fields or {}).get('quantity', '1'),
                "storage_location": (p.immutable_fields or {}).get('storage', 'Cleanroom Store Bay'),
                "created_at": p.created_at.isoformat()
            }
            for p in store_prods[:6]
        ]

        # 3. FAULTY ITEMS METRICS (Quarantined items)
        faulty_prods = all_products.filter(
            models.Q(inspection_status='FAULTY') | models.Q(status='REJECTED')
        ).order_by('-created_at')
        total_faulty_items = faulty_prods.count()

        faulty_items_summary = [
            {
                "serial_number": p.serial_number,
                "product_name": p.product_name,
                "product_code": p.product_code,
                "stage_key": p.stage_key,
                "defect_reason": p.defect_reason or "Non-conforming specification",
                "inspected_by": p.created_by or "QA Inspector",
                "created_at": p.created_at.isoformat()
            }
            for p in faulty_prods[:8]
        ]

        # 4. PURCHASE ORDER STATUS
        open_pos = PurchaseOrder.objects.filter(status__in=['Opened', 'Submitted', 'Partially Received']).count()
        completed_pos = PurchaseOrder.objects.filter(status__in=['Received', 'Closed']).count()
        pending_intakes_count = all_products.filter(stage_key__in=['RECEIVE', 'ITP-01'], status__in=['PENDING_INSPECTION', 'AVAILABLE']).count()

        recent_pos = [
            {
                "po_number": po.po_number,
                "supplier_name": po.supplier_name,
                "status": po.status,
                "total_amount": float(po.total_amount or 0.0),
                "order_date": po.issued_date.isoformat() if po.issued_date else None
            }
            for po in PurchaseOrder.objects.all().order_by('-issued_date')[:5]
        ]

        # 5. BUILD STATUS - UNITS IN PRODUCTION FOR EACH CATEGORY
        top_build = all_stages.filter(parent_stage_key='', is_subassembly=False).filter(
            models.Q(assembly_type='BUILD_UNIT') | models.Q(stage_key='BUILD') | models.Q(stage_key__icontains='BUILD') | models.Q(name__icontains='Build') | models.Q(stage_key__in=['SUBASSEMBLY', 'MAIN_ASSEMBLY']) | models.Q(name__icontains='Assembly')
        ).first()
        build_key = top_build.stage_key if top_build else 'SUBASSEMBLY'
        build_stages = all_stages.filter(
            models.Q(parent_stage_key=build_key) | models.Q(parent_stage_key__in=['SUBASSEMBLY', 'MAIN_ASSEMBLY', 'BUILD']) | models.Q(is_subassembly=True) | models.Q(stage_key__startswith='BUILD_') | models.Q(stage_key__in=['ITP-05', 'ITP-06'])
        )
        build_categories = []
        for bs in build_stages:
            bs_prods = all_products.filter(stage_key=bs.stage_key)
            wip = bs_prods.filter(status__in=['AVAILABLE', 'WIP', 'IN_PROGRESS', 'QUALITY_CHECK']).count()
            done = bs_prods.filter(status__in=['DONE', 'COMPLETED']).count()
            build_categories.append({
                "stage_key": bs.stage_key,
                "category_name": bs.name,
                "wip_units_count": wip,
                "completed_units_count": done,
                "total_units_count": bs_prods.count()
            })

        # 6. QA METRICS & PASSING PERCENTAGE PER DEVICE GRAPH
        test_prods = all_products.filter(stage_key__in=['TEST', 'ITP-08', 'ITP-09', 'ITP-10', 'PRODUCTION_TEST'])
        devices_under_test = test_prods.exclude(status__in=['DONE', 'COMPLETED', 'RELEASED']).count()

        # Pass percentage per device type (grouped by product code, real data only)
        devices_pass_rates = []
        device_rows = all_products.values('product_code', 'product_name').annotate(
            total=models.Count('id'),
            faulty=models.Count('id', filter=models.Q(inspection_status='FAULTY') | models.Q(status='REJECTED'))
        ).order_by('product_code')
        for row in device_rows:
            total = row['total']
            faulty = row['faulty']
            passed = total - faulty
            devices_pass_rates.append({
                "device_name": row['product_name'],
                "device_code": row['product_code'],
                "total_tested": total,
                "passed_count": passed,
                "failed_count": faulty,
                "pass_percentage": round(passed / total * 100.0, 1)
            })

        # Overall First-Pass Yield (FPY)
        total_inspected_all = all_products.filter(inspection_status__in=['OK', 'FAULTY']).count()
        total_ok_all = all_products.filter(inspection_status='OK').count()
        first_pass_yield = round((total_ok_all / total_inspected_all * 100.0) if total_inspected_all > 0 else 0.0, 1)

        # 7. PACKAGING & RELEASE METRICS
        packaged_devices_count = all_products.filter(stage_key__in=['PACKAGE', 'ITP-11']).count()
        released_devices_count = all_products.filter(stage_key__in=['RELEASE', 'ITP-12']).count()

        # Legacy production units compatibility
        units = ProductionUnit.objects.all()
        paired = len(set(u.system_set_id for u in units if u.system_set_id))

        recent_activity = [
            {
                "id": str(p.id),
                "timestamp": p.created_at.isoformat(),
                "user": p.created_by,
                "action": f"{p.product_name}: {p.status}",
                "unit_id": p.serial_number,
                "category": p.stage_key,
                "details": p.defect_reason or ""
            }
            for p in all_products.order_by('-created_at')[:5]
        ]

        data = {
            # Executive KPIs
            "total_units_in_production": all_products.count(),
            "active_paired_sets": paired,
            "first_pass_yield_pct": first_pass_yield,
            "critical_stock_alerts": critical_stock,

            # 1. Status of each stage accumulated across all users
            "stages_status": stages_status,

            # 2. Inventory Metrics
            "inventory": {
                "available_units": inventory_available_units,
                "store_conforming_units": store_prods.count(),
                "critical_stock_alerts": critical_stock,
                "recent_store_items": store_items_summary
            },

            # 3. Faulty Items
            "faulty": {
                "total_faulty_items": total_faulty_items,
                "items": faulty_items_summary
            },

            # 4. Purchase Order Status
            "procurement": {
                "open_purchase_orders": open_pos,
                "completed_purchase_orders": completed_pos,
                "pending_intakes_count": pending_intakes_count,
                "recent_orders": recent_pos
            },

            # 5. Build Status: units in production for each category
            "build_categories": build_categories,

            # 6. QA Metrics & Per-Device Pass Percentage Graph
            "qa_metrics": {
                "devices_under_test": devices_under_test,
                "first_pass_yield_pct": first_pass_yield,
                "devices_pass_rates": devices_pass_rates
            },

            # 7. Packaging & Released
            "packaging_and_release": {
                "packaged_devices_count": packaged_devices_count,
                "released_devices_count": released_devices_count
            },

            # Backward-compatible fields
            "open_purchase_orders": open_pos,
            "pending_inspections": pending_intakes_count,
            "recent_activity": recent_activity,
            "generated_at": timezone.now().isoformat()
        }
        return api_response(data=data)

