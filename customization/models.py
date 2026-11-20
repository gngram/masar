import uuid
from django.db import models
from django.utils import timezone

class InvenTreeSetting(models.Model):
    """Global system configuration key-value store."""
    key = models.CharField(max_length=128, primary_key=True)
    value = models.TextField(default='')
    description = models.TextField(blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inventree_settings'

    def __str__(self):
        return f"{self.key}: {self.value}"



class MasterBomComponent(models.Model):
    """Global Master Bill of Materials (BoM) component definition superset across all stages."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    component_id = models.CharField(max_length=32, unique=True, verbose_name="Component ID")
    component_name = models.CharField(max_length=64, verbose_name="Component Name")
    description = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'master_bom_components'
        ordering = ['component_id']

    def __str__(self):
        return f"{self.component_id} - {self.component_name}"

class ComponentPropertyDefinition(models.Model):
    """Global superset of properties that can be associated with components (e.g. serial number, manufacturer)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    property_key = models.CharField(max_length=64, unique=True, verbose_name="Property Key")
    property_name = models.CharField(max_length=128, verbose_name="Property Name")
    data_type = models.CharField(max_length=32, default='TEXT')  # TEXT, NUMERIC, BOOLEAN, SELECT
    is_required = models.BooleanField(default=False)
    description = models.TextField(blank=True, default='')
    default_value = models.CharField(max_length=255, blank=True, default='')
    options = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'component_property_definitions'
        ordering = ['property_key']

    def __str__(self):
        return f"{self.property_name} ({self.property_key})"

