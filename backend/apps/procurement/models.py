import uuid
from django.db import models
from django.utils import timezone

class Company(models.Model):
    """Masar Company model representing Suppliers and Manufacturers."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255, unique=True)
    description = models.TextField(blank=True, default='')
    website = models.URLField(blank=True, default='')
    is_supplier = models.BooleanField(default=True)
    is_manufacturer = models.BooleanField(default=False)
    is_customer = models.BooleanField(default=False)
    contact_name = models.CharField(max_length=255, blank=True, default='')
    contact_email = models.EmailField(blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'companies'
        verbose_name_plural = 'Companies'

    def __str__(self):
        return self.name

class PurchaseOrderStatus:
    OPENED = 'Opened'
    SUBMITTED = 'Submitted'
    PARTIALLY_RECEIVED = 'Partially Received'
    RECEIVED = 'Received'
    CLOSED = 'Closed'

class PurchaseOrder(models.Model):
    """Vendor procurement orders for components and raw hardware."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(
        'identity.ProductionUnit',
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        null=True,
        blank=True,
        related_name='purchase_orders',
    )
    po_number = models.CharField(max_length=128, unique=True)
    supplier = models.ForeignKey(Company, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders')
    supplier_name = models.CharField(max_length=255)
    status = models.CharField(max_length=64, default=PurchaseOrderStatus.OPENED)  # Opened, Submitted, Partially Received, Received, Closed
    total_amount = models.FloatField(default=0.0)
    currency = models.CharField(max_length=16, default='USD')
    issued_date = models.DateTimeField(default=timezone.now)
    expected_delivery = models.DateTimeField(null=True, blank=True)
    created_by = models.UUIDField(default=uuid.uuid4)
    items = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'purchase_orders'

    def get_total_ordered_qty(self):
        items = self.items or []
        return sum(float(it.get('quantity', 0) or 0) for it in items)

    def get_total_received_qty(self):
        items = self.items or []
        return sum(float(it.get('received_quantity', 0) or 0) for it in items)

    def get_fulfillment_percentage(self):
        ordered = self.get_total_ordered_qty()
        if ordered <= 0:
            return 100.0 if self.status in ('Received', 'RECEIVED', 'Closed', 'CLOSED', 'FULFILLED', 'COMPLETED') else 0.0
        received = self.get_total_received_qty()
        return min(100.0, round((received / ordered) * 100.0, 1))

    def __str__(self):
        return f"{self.po_number} ({self.supplier_name}) - {self.status}"

