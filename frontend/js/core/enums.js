/**
 * Canonical domain enums and status classes.
 * 1:1 mirror of masar_core/domain/enums.py. Zero legacy aliases.
 */

export class WorkUnitCategory {
  static DIVISION = 'DIVISION';
  static WORK_CENTER = 'WORK_CENTER';
  static VALID = new Set([WorkUnitCategory.DIVISION, WorkUnitCategory.WORK_CENTER]);
  static CHOICES = [
    { value: WorkUnitCategory.DIVISION, label: 'Division' },
    { value: WorkUnitCategory.WORK_CENTER, label: 'Work Center' },
  ];
}

export class StageRole {
  static GENERAL = 'GENERAL';
  static INTAKE = 'INTAKE';
  static INCOMING_INSPECTION = 'INCOMING_INSPECTION';
  static STORE = 'STORE';
  static BUILD = 'BUILD';
  static TEST = 'TEST';
  static PACKAGE = 'PACKAGE';
  static RELEASE = 'RELEASE';

  static CHOICES = [
    { value: StageRole.GENERAL, label: 'General / Standard Work Center' },
    { value: StageRole.INTAKE, label: 'Incoming Intake / Receive' },
    { value: StageRole.INCOMING_INSPECTION, label: 'Incoming Inspection / QA Gate' },
    { value: StageRole.STORE, label: 'Store / Inventory' },
    { value: StageRole.BUILD, label: 'Build / Assembly' },
    { value: StageRole.TEST, label: 'QA Testing / Characterization' },
    { value: StageRole.PACKAGE, label: 'Packaging' },
    { value: StageRole.RELEASE, label: 'Final Release / Acceptance' },
  ];
  static VALID = new Set(StageRole.CHOICES.map((c) => c.value));
}

export class ComponentStatus {
  static AVAILABLE = 'AVAILABLE';
  static RESERVED = 'RESERVED';
  static WIP = 'WIP';
  static CONSUMED = 'CONSUMED';
  static DROPPED = 'DROPPED';
  static REJECTED = 'REJECTED';

  static ACTIVE_STATES = new Set([ComponentStatus.AVAILABLE, ComponentStatus.RESERVED, ComponentStatus.WIP]);
  static TERMINAL_STATES = new Set([ComponentStatus.CONSUMED, ComponentStatus.DROPPED]);
  static VALID = new Set([
    ComponentStatus.AVAILABLE,
    ComponentStatus.RESERVED,
    ComponentStatus.WIP,
    ComponentStatus.CONSUMED,
    ComponentStatus.DROPPED,
    ComponentStatus.REJECTED,
  ]);
}

export class InspectionStatus {
  static OK = 'OK';
  static FAULTY = 'FAULTY';
  static PENDING = 'PENDING';
  static VALID = new Set([InspectionStatus.OK, InspectionStatus.FAULTY, InspectionStatus.PENDING]);
}

export class PurchaseOrderStatus {
  static OPENED = 'Opened';
  static SUBMITTED = 'Submitted';
  static PARTIALLY_RECEIVED = 'Partially Received';
  static RECEIVED = 'Received';
  static CLOSED = 'Closed';
  static COMPLETED = new Set([PurchaseOrderStatus.RECEIVED, PurchaseOrderStatus.CLOSED]);
  static VALID = new Set([
    PurchaseOrderStatus.OPENED,
    PurchaseOrderStatus.SUBMITTED,
    PurchaseOrderStatus.PARTIALLY_RECEIVED,
    PurchaseOrderStatus.RECEIVED,
    PurchaseOrderStatus.CLOSED,
  ]);
}

export class ParameterDataType {
  static NUMERIC = 'NUMERIC';
  static TEXT = 'TEXT';
  static BOOLEAN = 'BOOLEAN';
  static SELECT = 'SELECT';
  static RADIO = 'RADIO';
  static CHECKBOX = 'CHECKBOX';
  static PDF = 'PDF';
  static VALID = new Set([
    ParameterDataType.NUMERIC,
    ParameterDataType.TEXT,
    ParameterDataType.BOOLEAN,
    ParameterDataType.SELECT,
    ParameterDataType.RADIO,
    ParameterDataType.CHECKBOX,
    ParameterDataType.PDF,
  ]);
}

export class AuditAction {
  static LOGIN_SUCCESS = 'LOGIN_SUCCESS';
  static LOGIN_FAILED = 'LOGIN_FAILED';
  static LOGOUT = 'LOGOUT';
  static INVITE_USER = 'INVITE_USER';
  static REGISTER_INVITE = 'REGISTER_INVITE';
  static RESET_PASSWORD = 'RESET_PASSWORD';
  static CHANGE_PASSWORD = 'CHANGE_PASSWORD';
  static CREATE_PRODUCTION_UNIT = 'CREATE_PRODUCTION_UNIT';
  static UPDATE_PRODUCTION_UNIT = 'UPDATE_PRODUCTION_UNIT';
  static DELETE_PRODUCTION_UNIT = 'DELETE_PRODUCTION_UNIT';
  static CREATE_WORK_UNIT = 'CREATE_WORK_UNIT';
  static UPDATE_WORK_UNIT = 'UPDATE_WORK_UNIT';
  static DELETE_WORK_UNIT = 'DELETE_WORK_UNIT';
  static REORDER_WORK_UNITS = 'REORDER_WORK_UNITS';
  static CREATE_COMPONENT = 'CREATE_COMPONENT';
  static UPDATE_COMPONENT = 'UPDATE_COMPONENT';
  static RESERVE_COMPONENT = 'RESERVE_COMPONENT';
  static RELEASE_COMPONENT = 'RELEASE_COMPONENT';
  static REPLACE_INPUT = 'REPLACE_INPUT';
  static DISCARD_INPUT = 'DISCARD_INPUT';
  static DROP_FAULTY = 'DROP_FAULTY';
  static RESOLVE_FAULTY = 'RESOLVE_FAULTY';
  static INSPECT_COMPONENT = 'INSPECT_COMPONENT';
  static START_WIP = 'START_WIP';
  static BIND_WIP_SUBCOMPONENT = 'BIND_WIP_SUBCOMPONENT';
  static FINISH_WIP = 'FINISH_WIP';
  static DELETE_WIP = 'DELETE_WIP';
  static UPLOAD_PDF = 'UPLOAD_PDF';
  static DELETE_PDF = 'DELETE_PDF';
  static IMPORT_CSV = 'IMPORT_CSV';
}
