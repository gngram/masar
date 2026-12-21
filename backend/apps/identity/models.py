"""Canonical Django ORM models for the Masar traceability engine.

All legacy aliases, duplicate flags, and redundant columns have been removed.
Domain behavior lives in masar_core/domain/ (1:1 mirror of web/js/domain/).
"""
import uuid
import bcrypt
from django.db import models
from django.utils import timezone

from backend.masar_core.domain.enums import (
    ComponentStatus,
    InspectionStatus,
    ParameterDataType,
    StageRole,
    WorkUnitCategory,
)


def hash_password(plain_password: str) -> str:
    """Hash password using bcrypt with standard work factor."""
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(plain_password.encode('utf-8'), salt).decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against bcrypt hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))
    except Exception:
        return False


class ProductionUnit(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    custom_roles = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'org_production_units'

    def __str__(self):
        return f'{self.code} - {self.name}'


class TenantUser(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    password_hash = models.CharField(max_length=255)
    full_name = models.CharField(max_length=255)
    role = models.CharField(max_length=64, default='OPERATOR')
    is_server_admin = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'users'

    def save(self, *args, **kwargs):
        if self.role in ('SERVER_SUPER_ADMIN', 'SERVER_ADMIN') or self.is_server_admin:
            self.is_server_admin = True
        super().save(*args, **kwargs)

    def set_password(self, raw_password: str) -> None:
        self.password_hash = hash_password(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return verify_password(raw_password, self.password_hash)

    def __str__(self):
        return f'{self.full_name} <{self.email}>'


class UserRole(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(TenantUser, on_delete=models.CASCADE, related_name='roles')
    role = models.CharField(max_length=64)
    production_unit = models.ForeignKey(
        ProductionUnit,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='user_roles',
    )

    class Meta:
        db_table = 'user_roles'
        unique_together = ('user', 'role', 'production_unit')


class TrackingParameter(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(
        ProductionUnit,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name='tracking_parameters',
        null=True,
        blank=True,
    )
    param_key = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    unit = models.CharField(max_length=64, blank=True, default='')
    data_type = models.CharField(
        max_length=32,
        choices=ParameterDataType.CHOICES,
        default=ParameterDataType.TEXT,
    )
    default_value = models.CharField(max_length=255, blank=True, default='')
    is_critical = models.BooleanField(default=False)
    is_required = models.BooleanField(default=False)
    description = models.TextField(blank=True, default='')
    param_type = models.CharField(max_length=32, default='COMPONENT_PROPERTY')
    options = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pu_tracking_parameters'
        unique_together = ('production_unit', 'param_key', 'param_type')

    def __str__(self):
        return f'{self.name} ({self.param_key})'


class MasterBomComponent(models.Model):
    """Master Bill of Materials (BoM) catalog entry per ProductionUnit."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(
        ProductionUnit,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name='master_bom_components',
        null=True,
        blank=True,
    )
    component_id = models.CharField(max_length=64, verbose_name='Component ID')
    component_name = models.CharField(max_length=255, verbose_name='Component Name')
    description = models.TextField(blank=True, default='')
    category = models.CharField(max_length=128, blank=True, default='')
    supplier = models.CharField(max_length=255, blank=True, default='')
    unit = models.CharField(max_length=32, default='PCS')
    specifications = models.JSONField(default=dict, blank=True)
    is_traceable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'master_bom_components'
        ordering = ['component_id']
        unique_together = ('production_unit', 'component_id')

    def __str__(self):
        return f'{self.component_id} - {self.component_name}'


class PipelineStage(models.Model):
    """ORM storage for both Division and Work Center nodes."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(
        ProductionUnit,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name='pipeline_stages',
    )
    stage_key = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    sequence_num = models.IntegerField(default=0)
    description = models.TextField(blank=True, default='')
    unit_category = models.CharField(
        max_length=32,
        choices=WorkUnitCategory.CHOICES,
        default=WorkUnitCategory.WORK_CENTER,
    )
    parent_stage_key = models.CharField(max_length=64, blank=True, default='')
    stage_role = models.CharField(
        max_length=32,
        choices=StageRole.CHOICES,
        default=StageRole.GENERAL,
    )
    allow_drop_faulty = models.BooleanField(null=True, blank=True, default=None)
    output_product_name = models.CharField(max_length=255, blank=True, default='')
    output_product_code = models.CharField(max_length=64, blank=True, default='')
    output_items = models.JSONField(default=list, blank=True)
    bom_inputs = models.JSONField(default=list, blank=True)
    source_stages = models.JSONField(default=list, blank=True)
    assigned_parameters = models.JSONField(default=list, blank=True)
    mutable_parameters = models.JSONField(default=list, blank=True)
    intermediate_statuses = models.JSONField(default=list, blank=True)
    custom_fields = models.JSONField(default=list, blank=True)
    enabled_widgets = models.JSONField(default=dict, blank=True)
    instructions_pdf_path = models.CharField(max_length=500, blank=True, default='')
    instructions_pdf_name = models.CharField(max_length=255, blank=True, default='')
    instructions_pdf_size = models.PositiveIntegerField(default=0)
    instructions_pdf_updated_at = models.DateTimeField(null=True, blank=True)
    instructions_pdf_uploaded_by = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'pu_pipeline_stages'
        unique_together = ('production_unit', 'stage_key')

    def resolve_unit_category(self) -> str:
        cat = (self.unit_category or '').strip().upper()
        return WorkUnitCategory.DIVISION if cat == WorkUnitCategory.DIVISION else WorkUnitCategory.WORK_CENTER

    @property
    def is_division(self) -> bool:
        return self.resolve_unit_category() == WorkUnitCategory.DIVISION

    @property
    def is_work_center(self) -> bool:
        return self.resolve_unit_category() == WorkUnitCategory.WORK_CENTER

    def resolve_stage_role(self) -> str:
        explicit = (self.stage_role or '').strip().upper()
        if explicit in StageRole.VALID:
            return explicit
        return StageRole.GENERAL

    def resolve_allow_drop_faulty(self) -> bool:
        if self.allow_drop_faulty is not None:
            return bool(self.allow_drop_faulty)
        return self.resolve_stage_role() in (StageRole.INCOMING_INSPECTION, StageRole.TEST)

    def get_work_centers(self):
        if not self.is_division:
            return PipelineStage.objects.none()
        return PipelineStage.objects.filter(
            production_unit=self.production_unit,
            parent_stage_key=self.stage_key,
        ).order_by('sequence_num', 'id')

    def __str__(self):
        return f'{self.stage_key} - {self.name} ({self.resolve_unit_category()})'


class StageFinishedProduct(models.Model):
    """Tracked component instance, WIP build, or bulk lot."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(
        ProductionUnit,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name='finished_products',
    )
    stage_key = models.CharField(max_length=64)
    serial_number = models.CharField(max_length=128, db_index=True)
    product_code = models.CharField(max_length=64)
    product_name = models.CharField(max_length=255)
    status = models.CharField(
        max_length=32,
        choices=ComponentStatus.CHOICES,
        default=ComponentStatus.AVAILABLE,
    )
    inspection_status = models.CharField(
        max_length=32,
        choices=InspectionStatus.CHOICES,
        default=InspectionStatus.OK,
    )
    defect_reason = models.TextField(blank=True, default='')
    component_origin = models.CharField(max_length=32, default='PROCURED')
    immutable_fields = models.JSONField(default=dict, blank=True)
    bom_components = models.JSONField(default=list, blank=True)
    parameter_values = models.JSONField(default=dict, blank=True)
    reserved_by = models.CharField(max_length=255, blank=True, default='')
    reserved_by_name = models.CharField(max_length=255, blank=True, default='')
    reserved_for_stage = models.CharField(max_length=64, blank=True, default='')
    reserved_at = models.DateTimeField(null=True, blank=True)
    consumed_by_product_id = models.UUIDField(null=True, blank=True)
    consumed_in_stage = models.CharField(max_length=64, blank=True, default='')
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=255)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'pu_stage_finished_products'
        constraints = [
            models.UniqueConstraint(
                fields=['production_unit', 'stage_key', 'serial_number'],
                name='sfp_unique_pu_stage_serial',
            ),
        ]
        indexes = [
            models.Index(fields=['production_unit', 'stage_key', 'status'], name='sfp_pu_stage_status_idx'),
            models.Index(fields=['product_code'], name='sfp_product_code_idx'),
            models.Index(fields=['consumed_by_product_id'], name='sfp_consumed_by_idx'),
        ]


class ComponentPdfAttachment(models.Model):
    """PDF document attached to a component via a PDF-type Parameter."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(
        ProductionUnit,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name='component_pdf_attachments',
    )
    product = models.ForeignKey(
        StageFinishedProduct,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pdf_attachments',
    )
    stage_key = models.CharField(max_length=64, blank=True, default='')
    param_key = models.CharField(max_length=64)
    filename = models.CharField(max_length=255)
    storage_path = models.CharField(max_length=500)
    size_bytes = models.PositiveIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default='')
    uploaded_by = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'pu_component_pdf_attachments'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['production_unit', 'product'], name='cpdf_pu_product_idx'),
            models.Index(fields=['production_unit', 'stage_key', 'param_key'], name='cpdf_pu_stage_param_idx'),
        ]

    def __str__(self):
        return f'{self.param_key}: {self.filename} ({self.id})'


class ApiToken(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token = models.CharField(max_length=255, unique=True)
    user = models.ForeignKey(
        TenantUser,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='tokens',
    )
    is_server_admin = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'api_tokens'


class AuditEvent(models.Model):
    """Append-only immutable audit log for security and traceability events."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.CharField(max_length=255, default='system')
    action = models.CharField(max_length=64)
    entity_type = models.CharField(max_length=64)
    entity_id = models.CharField(max_length=128, blank=True, default='')
    production_unit_id = models.UUIDField(null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'audit_events'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['entity_type', 'entity_id'], name='audit_entity_idx'),
            models.Index(fields=['action', 'created_at'], name='audit_action_time_idx'),
        ]

    def __str__(self):
        return f'[{self.created_at.isoformat()}] {self.actor}: {self.action} {self.entity_type}:{self.entity_id}'


class ContactInquiry(models.Model):
    """Public product information & demo inquiries submitted from the About page."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(max_length=160)
    email = models.EmailField(max_length=255)
    organization = models.CharField(max_length=200)
    phone = models.CharField(max_length=64, blank=True, default='')
    interest = models.CharField(max_length=120, blank=True, default='Product Overview')
    message = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'contact_inquiries'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.full_name} <{self.email}> ({self.organization})'
