"""Canonical domain enums and status classes.

Mirrored 1:1 by web/js/core/enums.js. Zero legacy aliases.
"""


class WorkUnitCategory:
    """Canonical manufacturing hierarchy categories."""
    DIVISION = 'DIVISION'
    WORK_CENTER = 'WORK_CENTER'

    CHOICES = [
        (DIVISION, 'Division'),
        (WORK_CENTER, 'Work Center'),
    ]
    VALID = {DIVISION, WORK_CENTER}


class StageRole:
    """Explicit operational role determining which built-in WorkCenter class handles execution."""
    GENERAL = 'GENERAL'
    INTAKE = 'INTAKE'
    INCOMING_INSPECTION = 'INCOMING_INSPECTION'
    STORE = 'STORE'
    BUILD = 'BUILD'
    TEST = 'TEST'
    PACKAGE = 'PACKAGE'
    RELEASE = 'RELEASE'

    CHOICES = [
        (GENERAL, 'General / Standard Work Center'),
        (INTAKE, 'Incoming Intake / Receive'),
        (INCOMING_INSPECTION, 'Incoming Inspection / QA Gate'),
        (STORE, 'Store / Inventory'),
        (BUILD, 'Build / Assembly'),
        (TEST, 'QA Testing / Characterization'),
        (PACKAGE, 'Packaging'),
        (RELEASE, 'Final Release / Acceptance'),
    ]
    VALID = {c[0] for c in CHOICES}


class ComponentStatus:
    """Lifecycle states of a TrackedComponent."""
    AVAILABLE = 'AVAILABLE'
    RESERVED = 'RESERVED'
    WIP = 'WIP'
    CONSUMED = 'CONSUMED'
    DROPPED = 'DROPPED'
    REJECTED = 'REJECTED'

    ACTIVE_STATES = {AVAILABLE, RESERVED, WIP}
    TERMINAL_STATES = {CONSUMED, DROPPED}
    VALID = ACTIVE_STATES | TERMINAL_STATES | {REJECTED}

    CHOICES = [
        (AVAILABLE, 'Available'),
        (RESERVED, 'Reserved'),
        (WIP, 'Work In Progress'),
        (CONSUMED, 'Consumed'),
        (DROPPED, 'Dropped (Faulty)'),
        (REJECTED, 'Rejected'),
    ]


class InspectionStatus:
    """Quality inspection verdict for a TrackedComponent."""
    OK = 'OK'
    FAULTY = 'FAULTY'
    PENDING = 'PENDING'

    VALID = {OK, FAULTY, PENDING}
    CHOICES = [
        (OK, 'OK / Pass'),
        (FAULTY, 'Faulty / Fail'),
        (PENDING, 'Pending Inspection'),
    ]


class PurchaseOrderStatus:
    """Status values for vendor PurchaseOrder records."""
    OPENED = 'Opened'
    SUBMITTED = 'Submitted'
    PARTIALLY_RECEIVED = 'Partially Received'
    RECEIVED = 'Received'
    CLOSED = 'Closed'

    COMPLETED = {RECEIVED, CLOSED}
    VALID = {OPENED, SUBMITTED, PARTIALLY_RECEIVED, RECEIVED, CLOSED}
    CHOICES = [(v, v) for v in (OPENED, SUBMITTED, PARTIALLY_RECEIVED, RECEIVED, CLOSED)]


class ParameterDataType:
    """Supported Parameter data type keys."""
    NUMERIC = 'NUMERIC'
    TEXT = 'TEXT'
    BOOLEAN = 'BOOLEAN'
    SELECT = 'SELECT'
    RADIO = 'RADIO'
    CHECKBOX = 'CHECKBOX'
    PDF = 'PDF'

    VALID = {NUMERIC, TEXT, BOOLEAN, SELECT, RADIO, CHECKBOX, PDF}
    CHOICES = [
        (NUMERIC, 'Numeric'),
        (TEXT, 'Text'),
        (BOOLEAN, 'Boolean'),
        (SELECT, 'Select Dropdown'),
        (RADIO, 'Radio Choice'),
        (CHECKBOX, 'Multi-Select Checkbox'),
        (PDF, 'PDF Attachment'),
    ]


class AuditAction:
    """Canonical audit event action names."""
    LOGIN_SUCCESS = 'LOGIN_SUCCESS'
    LOGIN_FAILED = 'LOGIN_FAILED'
    LOGOUT = 'LOGOUT'
    INVITE_USER = 'INVITE_USER'
    REGISTER_INVITE = 'REGISTER_INVITE'
    RESET_PASSWORD = 'RESET_PASSWORD'
    CHANGE_PASSWORD = 'CHANGE_PASSWORD'
    CREATE_PRODUCTION_UNIT = 'CREATE_PRODUCTION_UNIT'
    UPDATE_PRODUCTION_UNIT = 'UPDATE_PRODUCTION_UNIT'
    DELETE_PRODUCTION_UNIT = 'DELETE_PRODUCTION_UNIT'
    CREATE_WORK_UNIT = 'CREATE_WORK_UNIT'
    UPDATE_WORK_UNIT = 'UPDATE_WORK_UNIT'
    DELETE_WORK_UNIT = 'DELETE_WORK_UNIT'
    REORDER_WORK_UNITS = 'REORDER_WORK_UNITS'
    CREATE_COMPONENT = 'CREATE_COMPONENT'
    UPDATE_COMPONENT = 'UPDATE_COMPONENT'
    RESERVE_COMPONENT = 'RESERVE_COMPONENT'
    RELEASE_COMPONENT = 'RELEASE_COMPONENT'
    REPLACE_INPUT = 'REPLACE_INPUT'
    DISCARD_INPUT = 'DISCARD_INPUT'
    DROP_FAULTY = 'DROP_FAULTY'
    RESOLVE_FAULTY = 'RESOLVE_FAULTY'
    INSPECT_COMPONENT = 'INSPECT_COMPONENT'
    START_WIP = 'START_WIP'
    BIND_WIP_SUBCOMPONENT = 'BIND_WIP_SUBCOMPONENT'
    FINISH_WIP = 'FINISH_WIP'
    DELETE_WIP = 'DELETE_WIP'
    UPLOAD_PDF = 'UPLOAD_PDF'
    DELETE_PDF = 'DELETE_PDF'
    IMPORT_CSV = 'IMPORT_CSV'
