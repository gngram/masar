"""Operational Status oversight classes: StockStatus, ProcurementStatus, ProductionStatus.

Mirrored 1:1 by web/js/domain/Status.js.
"""
from django.db.models import Q

from backend.masar_core.domain.enums import (
    ComponentStatus,
    InspectionStatus,
    PurchaseOrderStatus,
    StageRole,
)


class StockStatus:
    """Aggregates inventory stock status categorized into Procured, Good, and Faulty."""

    def __init__(self, production_unit_id: str | None = None):
        self.production_unit_id = str(production_unit_id) if production_unit_id else None

    def get_summary(self) -> dict:
        from backend.apps.stock.models import StockItem

        qs = StockItem.objects.all()
        if self.production_unit_id:
            qs = qs.filter(Q(production_unit_id=self.production_unit_id) | Q(production_unit__isnull=True))

        items = list(qs)
        total_items = len(items)
        total_on_hand = sum(float(i.quantity_on_hand or 0) for i in items)
        total_allocated = sum(float(i.quantity_allocated or 0) for i in items)
        low_stock_count = sum(1 for i in items if (i.quantity_on_hand or 0) <= (i.reorder_point or 0) and (i.reorder_point or 0) > 0)
        by_category: dict[str, int] = {}
        for i in items:
            cat = i.category or 'General'
            by_category[cat] = by_category.get(cat, 0) + 1

        return {
            'production_unit_id': self.production_unit_id,
            'total_items': total_items,
            'total_on_hand': total_on_hand,
            'total_allocated': total_allocated,
            'low_stock_count': low_stock_count,
            'by_category': by_category,
        }

    def to_dict(self) -> dict:
        return self.get_summary()


class ProcurementStatus:
    """Aggregates vendor PurchaseOrder status metrics."""

    def __init__(self, production_unit_id: str | None = None):
        self.production_unit_id = str(production_unit_id) if production_unit_id else None

    def get_summary(self) -> dict:
        from backend.apps.procurement.models import Company, PurchaseOrder

        qs = PurchaseOrder.objects.all()
        if self.production_unit_id:
            qs = qs.filter(production_unit_id=self.production_unit_id)

        orders = list(qs)
        by_status: dict[str, int] = {}
        total_value = 0.0
        for po in orders:
            st = po.status or PurchaseOrderStatus.OPENED
            by_status[st] = by_status.get(st, 0) + 1
            total_value += float(po.total_amount or 0)

        return {
            'production_unit_id': self.production_unit_id,
            'total_orders': len(orders),
            'open_orders': sum(1 for po in orders if po.status not in PurchaseOrderStatus.COMPLETED),
            'received_orders': sum(1 for po in orders if po.status in PurchaseOrderStatus.COMPLETED),
            'total_amount': round(total_value, 2),
            'supplier_count': Company.objects.filter(is_supplier=True).count(),
            'by_status': by_status,
        }

    def to_dict(self) -> dict:
        return self.get_summary()


class ProductionStatus:
    """Aggregates live operational Work Center and hardware unit production status."""

    def __init__(self, production_unit_id: str | None = None):
        self.production_unit_id = str(production_unit_id) if production_unit_id else None

    def get_summary(self) -> dict:
        from backend.apps.identity.models import PipelineStage, StageFinishedProduct
        from backend.apps.production.models import BuildOrder, ProductionUnit as HardwareUnit

        hw_qs = HardwareUnit.objects.all()
        sfp_qs = StageFinishedProduct.objects.all()
        stages_qs = PipelineStage.objects.all()
        if self.production_unit_id:
            hw_qs = hw_qs.filter(production_unit_id=self.production_unit_id)
            sfp_qs = sfp_qs.filter(production_unit_id=self.production_unit_id)
            stages_qs = stages_qs.filter(production_unit_id=self.production_unit_id)

        release_keys = set(
            stages_qs.filter(stage_role=StageRole.RELEASE).values_list('stage_key', flat=True)
        )
        total_sfp = sfp_qs.count()
        available_count = sfp_qs.filter(status=ComponentStatus.AVAILABLE).count()
        wip_count = sfp_qs.filter(status=ComponentStatus.WIP).count()
        reserved_count = sfp_qs.filter(status=ComponentStatus.RESERVED).count()
        faulty_count = sfp_qs.filter(
            Q(inspection_status=InspectionStatus.FAULTY) | Q(status=ComponentStatus.REJECTED)
        ).count()
        released_count = sfp_qs.filter(stage_key__in=release_keys).count() if release_keys else 0

        return {
            'production_unit_id': self.production_unit_id,
            'hardware_units_total': hw_qs.count(),
            'build_orders_total': BuildOrder.objects.count(),
            'stage_products_total': total_sfp,
            'available_count': available_count,
            'wip_count': wip_count,
            'reserved_count': reserved_count,
            'faulty_count': faulty_count,
            'released_count': released_count,
        }

    def to_dict(self) -> dict:
        return self.get_summary()
