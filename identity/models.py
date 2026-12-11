import uuid
from django.db import models
from django.utils import timezone
import bcrypt

def hash_password(plain_password: str) -> str:
    """Hash password using bcrypt with standard work factor."""
    salt = bcrypt.gensalt(rounds=10)
    hashed = bcrypt.hashpw(plain_password.encode('utf-8'), salt)
    return hashed.decode('utf-8')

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
        return f"{self.code} - {self.name}"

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
        if self.role in ('SERVER_SUPER_ADMIN', 'SERVER_ADMIN') or getattr(self, 'is_server_admin', False):
            self.is_server_admin = True
        super().save(*args, **kwargs)

    def set_password(self, raw_password):
        self.password_hash = hash_password(raw_password)

    def check_password(self, raw_password):
        return verify_password(raw_password, self.password_hash)

# Compatibility alias
ServerAdmin = TenantUser

class UserRole(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(TenantUser, on_delete=models.CASCADE, related_name='roles')
    role = models.CharField(max_length=64)
    production_unit = models.ForeignKey(ProductionUnit, on_delete=models.CASCADE, null=True, blank=True, related_name='user_roles')

    class Meta:
        db_table = 'user_roles'
        unique_together = ('user', 'role', 'production_unit')

class TrackingParameter(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(ProductionUnit, on_delete=models.CASCADE, related_name='tracking_parameters', null=True, blank=True)
    param_key = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    unit = models.CharField(max_length=64, blank=True, default='')
    data_type = models.CharField(max_length=32, default='NUMERIC')  # NUMERIC, TEXT, BOOLEAN, SELECT
    default_value = models.CharField(max_length=255, blank=True, default='')
    is_critical = models.BooleanField(default=False)
    is_required = models.BooleanField(default=False)
    description = models.TextField(blank=True, default='')
    param_type = models.CharField(max_length=32, default='STAGE')  # STAGE, COMPONENT_PROPERTY
    options = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pu_tracking_parameters'
        unique_together = ('production_unit', 'param_key', 'param_type')

    @property
    def property_key(self):
        return self.param_key

    @property_key.setter
    def property_key(self, val):
        self.param_key = val

    @property
    def property_name(self):
        return self.name

    @property_name.setter
    def property_name(self, val):
        self.name = val

    def __str__(self):
        return f"{self.name} ({self.param_key})"

# Compatibility alias
ComponentPropertyDefinition = TrackingParameter

class MasterBomComponent(models.Model):
    """Master Bill of Materials (BoM) and procured component definition per production unit."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(
        ProductionUnit,
        on_delete=models.CASCADE,
        related_name='master_bom_components',
        null=True,
        blank=True
    )
    component_id = models.CharField(max_length=64, verbose_name="Component ID")
    component_name = models.CharField(max_length=255, verbose_name="Component Name")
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

    @property
    def item_code(self):
        return self.component_id

    @item_code.setter
    def item_code(self, val):
        self.component_id = val

    @property
    def name(self):
        return self.component_name

    @name.setter
    def name(self, val):
        self.component_name = val

    def __str__(self):
        return f"{self.component_id} - {self.component_name}"

# Compatibility alias
ProcuredComponent = MasterBomComponent

class UnitCategory:
    """Standardized software architecture unit categories:
    - COMPOSITE_UNIT: Higher-level entity that contains and coordinates multiple Subunits.
    - STANDALONE_UNIT: Independent entity that exists and operates without belonging to a Composite Unit.
    - SUBUNIT: Individual functional entity that forms part of a Composite Unit.
    """
    COMPOSITE_UNIT = 'COMPOSITE_UNIT'
    STANDALONE_UNIT = 'STANDALONE_UNIT'
    SUBUNIT = 'SUBUNIT'

    CHOICES = [
        (COMPOSITE_UNIT, 'Composite Unit'),
        (STANDALONE_UNIT, 'Standalone Unit'),
        (SUBUNIT, 'Subunit'),
        # Legacy values retained for backward compatibility
        ('GROUP', 'Composite Unit (Legacy)'),
        ('UNIT', 'Standalone Unit (Legacy)'),
        ('PARENT', 'Composite Unit (Legacy)'),
        ('CHILD', 'Subunit (Legacy)'),
        ('CHILD_ONLY', 'Subunit (Legacy)'),
    ]

    COMPOSITE_ALIASES = ('COMPOSITE_UNIT', 'COMPOSITE', 'GROUP', 'PARENT')
    STANDALONE_ALIASES = ('STANDALONE_UNIT', 'STANDALONE', 'UNIT')
    SUBUNIT_ALIASES = ('SUBUNIT', 'SUB_UNIT', 'CHILD', 'CHILD_ONLY')
    LEGACY_COMPOSITE_KEYS = (
        'BUILD', 'INVENTORY', 'INCOMING_INSPECTION',
        'SUBASSEMBLY', 'MAIN_ASSEMBLY', 'PRODUCTION_TEST',
    )
    LEGACY_COMPOSITE_ASSEMBLY_TYPES = ('COMPOSITE_UNIT', 'BUILD_UNIT', 'GROUP_CONTAINER')


class StageRole:
    """Explicit operational role for a unit/subunit, removing naming heuristics."""
    GENERAL = 'GENERAL'
    INTAKE = 'INTAKE'
    INCOMING_INSPECTION = 'INCOMING_INSPECTION'
    STORE = 'STORE'
    BUILD = 'BUILD'
    TEST = 'TEST'
    PACKAGE = 'PACKAGE'
    RELEASE = 'RELEASE'

    CHOICES = [
        (GENERAL, 'General / Standard Unit'),
        (INTAKE, 'Incoming Intake / Receive'),
        (INCOMING_INSPECTION, 'Incoming Inspection / QA Gate'),
        (STORE, 'Cleanroom Store / Inventory'),
        (BUILD, 'Build / Assembly'),
        (TEST, 'QA Testing / Characterization'),
        (PACKAGE, 'Packaging'),
        (RELEASE, 'Final Release / Acceptance'),
    ]
    VALID = {c[0] for c in CHOICES}


class PipelineStage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(ProductionUnit, on_delete=models.CASCADE, related_name='pipeline_stages')
    stage_key = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    sequence_num = models.IntegerField(default=0)
    description = models.TextField(blank=True, default='')
    output_product_name = models.CharField(max_length=255, blank=True, default='')
    output_product_code = models.CharField(max_length=64, blank=True, default='')
    output_items = models.JSONField(default=list, blank=True)
    input_items = models.JSONField(default=list, blank=True)
    intermediate_statuses = models.JSONField(default=list, blank=True)
    custom_fields = models.JSONField(default=list, blank=True)
    assembly_type = models.CharField(max_length=64, blank=True, default='')
    parent_stage_key = models.CharField(max_length=64, blank=True, default='')
    assigned_parameters = models.JSONField(default=list, blank=True)
    mutable_parameters = models.JSONField(default=list, blank=True)
    is_subassembly = models.BooleanField(default=False)
    bom_inputs = models.JSONField(default=list, blank=True)
    source_stages = models.JSONField(default=list, blank=True)
    unit_category = models.CharField(
        max_length=32,
        choices=UnitCategory.CHOICES,
        default=UnitCategory.STANDALONE_UNIT,
        blank=True
    )
    stage_role = models.CharField(
        max_length=32,
        choices=StageRole.CHOICES,
        default='',
        blank=True
    )
    allow_drop_faulty = models.BooleanField(null=True, blank=True, default=None)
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
        """Return canonical category: COMPOSITE_UNIT, SUBUNIT, or STANDALONE_UNIT."""
        cat = (self.unit_category or '').strip().upper()
        if (
            cat in UnitCategory.COMPOSITE_ALIASES
            or self.assembly_type in UnitCategory.LEGACY_COMPOSITE_ASSEMBLY_TYPES
            or self.stage_key in UnitCategory.LEGACY_COMPOSITE_KEYS
        ):
            return UnitCategory.COMPOSITE_UNIT
        if cat in UnitCategory.SUBUNIT_ALIASES or bool((self.parent_stage_key or '').strip()):
            return UnitCategory.SUBUNIT
        return UnitCategory.STANDALONE_UNIT

    @property
    def is_composite_unit(self) -> bool:
        return self.resolve_unit_category() == UnitCategory.COMPOSITE_UNIT

    @property
    def is_standalone_unit(self) -> bool:
        return self.resolve_unit_category() == UnitCategory.STANDALONE_UNIT

    @property
    def is_subunit(self) -> bool:
        return self.resolve_unit_category() == UnitCategory.SUBUNIT

    def resolve_stage_role(self) -> str:
        """Return the configured StageRole; falls back to legacy key inference only when unset."""
        explicit = (self.stage_role or '').strip().upper()
        if explicit in StageRole.VALID:
            return explicit
        if self.is_composite_unit:
            return StageRole.GENERAL

        key_upper = (self.stage_key or '').strip().upper()
        parent_upper = (self.parent_stage_key or '').strip().upper()
        name_upper = (self.name or '').strip().upper()

        if (
            'INCOMING' in parent_upper
            or key_upper in ('INCOMING_INSPECTION', 'INCOMING', 'INSPECT', 'VERIFY', 'VERIFY_STORE')
            or key_upper.startswith('ITP-01')
            or 'INCOMING' in name_upper
        ):
            return StageRole.INCOMING_INSPECTION
        if key_upper in ('RECEIVE', 'ITP-01') or 'RECEIVE' in name_upper or 'INTAKE' in name_upper:
            return StageRole.INTAKE
        if key_upper in ('RELEASE', 'ITP-12') or ('RELEASE' in name_upper and 'INVENTORY' not in name_upper):
            return StageRole.RELEASE
        if key_upper in ('PACKAGE', 'ITP-11') or 'PACKAG' in name_upper:
            return StageRole.PACKAGE
        if key_upper in ('TEST', 'ITP-08', 'ITP-09', 'ITP-10', 'PRODUCTION_TEST') or 'TEST' in parent_upper or 'TEST' in name_upper:
            return StageRole.TEST
        if key_upper in ('SCAN', 'STORE', 'STORE_KIT', 'ITP-03') or 'STORE' in name_upper:
            return StageRole.STORE
        if (
            parent_upper in ('BUILD', 'SUBASSEMBLY', 'MAIN_ASSEMBLY')
            or key_upper.startswith('BUILD_')
            or key_upper in ('ITP-05', 'ITP-06')
            or 'BUILD' in name_upper
            or 'ASSEMBL' in name_upper
        ):
            return StageRole.BUILD
        return StageRole.GENERAL

    def resolve_allow_drop_faulty(self) -> bool:
        """Return True if faulty components can be dropped at this stage.
        Explicit allow_drop_faulty always takes precedence; falls back to stage_role/legacy when None.
        """
        if self.allow_drop_faulty is not None:
            return bool(self.allow_drop_faulty)
        explicit_role = (self.stage_role or '').strip().upper()
        if explicit_role in StageRole.VALID:
            return explicit_role == StageRole.INCOMING_INSPECTION
        return self.resolve_stage_role() in (StageRole.INCOMING_INSPECTION, StageRole.INTAKE)

    def get_subunits(self):
        """Return ordered constituent Subunits coordinated by this Composite Unit."""
        if not self.is_composite_unit:
            return PipelineStage.objects.none()
        return PipelineStage.objects.filter(
            production_unit=self.production_unit,
            parent_stage_key=self.stage_key,
        ).order_by('sequence_num', 'id')

class StageFinishedProduct(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    production_unit = models.ForeignKey(ProductionUnit, on_delete=models.CASCADE, related_name='finished_products')
    stage_key = models.CharField(max_length=64)
    serial_number = models.CharField(max_length=128, unique=True)
    product_code = models.CharField(max_length=64)
    product_name = models.CharField(max_length=255)
    status = models.CharField(max_length=32, default='AVAILABLE')
    inspection_status = models.CharField(max_length=32, default='OK')  # OK, FAULTY, PENDING
    defect_reason = models.TextField(blank=True, default='')
    component_origin = models.CharField(max_length=32, default='PROCURED')  # PROCURED, SUBASSEMBLY_OUTPUT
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
        indexes = [
            models.Index(fields=['production_unit', 'stage_key', 'status'], name='sfp_pu_stage_status_idx'),
            models.Index(fields=['product_code'], name='sfp_product_code_idx'),
            models.Index(fields=['consumed_by_product_id'], name='sfp_consumed_by_idx'),
        ]

class ApiToken(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token = models.CharField(max_length=255, unique=True)
    user = models.ForeignKey(TenantUser, null=True, blank=True, on_delete=models.CASCADE, related_name='tokens')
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
        return f"[{self.created_at.isoformat()}] {self.actor}: {self.action} {self.entity_type}:{self.entity_id}"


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
        return f"{self.full_name} <{self.email}> ({self.organization})"


