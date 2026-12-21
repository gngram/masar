import uuid
from django.db import models
from django.utils import timezone

class StockLocation(models.Model):
    """Masar hierarchical storage locations."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='children')
    name = models.CharField(max_length=128)
    description = models.TextField(blank=True, default='')
    path = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'stock_locations'

    def __str__(self):
        return self.path or self.name

class StockItem(models.Model):
    """Inventory and Masar Stock Item with serial tracking."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(
        'identity.ProductionUnit',
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        null=True,
        blank=True,
        related_name='stock_items',
    )
    bom_component = models.ForeignKey(
        'identity.MasterBomComponent',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_items',
    )
    item_code = models.CharField(max_length=128, unique=True)
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=64, default='Optical')
    quantity_on_hand = models.FloatField(default=0.0)
    quantity_allocated = models.FloatField(default=0.0)
    reorder_point = models.FloatField(default=0.0)
    unit = models.CharField(max_length=32, default='PCS')
    batch_lot_number = models.CharField(max_length=128, blank=True, default='')
    storage_location = models.CharField(max_length=255, blank=True, default='')
    location = models.ForeignKey(StockLocation, on_delete=models.SET_NULL, null=True, blank=True, related_name='items')
    is_serialized = models.BooleanField(default=False)
    serial_numbers = models.JSONField(default=list, blank=True, null=True)
    status = models.CharField(max_length=64, default='AVAILABLE')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'stock_items'
        indexes = [
            models.Index(fields=['batch_lot_number'], name='stock_batch_lot_idx'),
            models.Index(fields=['status'], name='stock_status_idx'),
        ]

    def __str__(self):
        return f"{self.item_code} - {self.name} ({self.quantity_on_hand} {self.unit})"

class StockTracking(models.Model):
    """Audit log for stock movements, adjustments, and allocations."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_item = models.ForeignKey(StockItem, on_delete=models.CASCADE, related_name='tracking_history')
    change_type = models.CharField(max_length=64, default='ADJUST')
    quantity_delta = models.FloatField(default=0.0)
    notes = models.TextField(blank=True, default='')
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'stock_tracking'
        indexes = [
            models.Index(fields=['stock_item', 'timestamp'], name='stock_track_item_ts_idx'),
        ]
