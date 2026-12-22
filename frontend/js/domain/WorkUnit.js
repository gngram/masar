/**
 * WorkUnit hierarchy: WorkUnit -> Division, WorkCenter.
 * 1:1 mirror of masar_core/domain/work_unit.py.
 */
import { StageRole, WorkUnitCategory } from '../core/enums.js';
import { WidgetRegistry } from './Widgets.js';
import { ParameterTypeRegistry } from './Parameter.js';

export class WorkUnit {
  constructor(data = {}) {
    this.id = data.id || null;
    this.productionUnitId = data.production_unit_id || null;
    this.stageKey = String(data.stage_key || '').trim().toUpperCase();
    this.name = String(data.name || this.stageKey).trim();
    this.sequenceNum = Number(data.sequence_num || 0);
    this.description = String(data.description || '');
    this.createdAt = data.created_at || null;
  }

  get unitCategory() {
    throw new Error('unitCategory must be implemented by subclass');
  }

  get isDivision() {
    return this.unitCategory === WorkUnitCategory.DIVISION;
  }

  get isWorkCenter() {
    return this.unitCategory === WorkUnitCategory.WORK_CENTER;
  }

  toJSON() {
    throw new Error('toJSON must be implemented by subclass');
  }
}

export class Division extends WorkUnit {
  constructor(data = {}) {
    super(data);
    this.workCenters = Array.isArray(data.work_centers) ? data.work_centers : [];
  }

  get unitCategory() {
    return WorkUnitCategory.DIVISION;
  }

  static fromJSON(json) {
    return new Division(json || {});
  }

  toJSON() {
    return {
      id: this.id,
      production_unit_id: this.productionUnitId,
      stage_key: this.stageKey,
      name: this.name,
      sequence_num: this.sequenceNum,
      description: this.description,
      parent_stage_key: '',
      unit_category: WorkUnitCategory.DIVISION,
      stage_role: StageRole.GENERAL,
      is_division: true,
      is_work_center: false,
      is_first_work_center: false,
      allow_drop_faulty: false,
      output_product_name: '',
      output_product_code: '',
      output_items: [],
      bom_inputs: [],
      source_stages: [],
      assigned_parameters: [],
      mutable_parameters: [],
      intermediate_statuses: [],
      custom_fields: [],
      enabled_widgets: {},
      created_at: this.createdAt,
    };
  }
}

export class WorkCenter extends WorkUnit {
  static role = StageRole.GENERAL;
  static defaultAllowDropFaulty = false;
  static supportsWipBuild = false;
  static isIntakeCapable = false;

  constructor(data = {}) {
    super(data);
    this.parentStageKey = String(data.parent_stage_key || '').trim().toUpperCase();
    const roleVal = String(data.stage_role || this.constructor.role || StageRole.GENERAL).trim().toUpperCase();
    this.stageRole = StageRole.VALID.has(roleVal) ? roleVal : StageRole.GENERAL;
    this._allowDropFaulty = data.allow_drop_faulty ?? null;
    this.outputProductName = String(data.output_product_name || '');
    this.outputProductCode = String(data.output_product_code || '');
    this.outputItems = Array.isArray(data.output_items) ? [...data.output_items] : [];
    this.bomInputs = Array.isArray(data.bom_inputs) ? [...data.bom_inputs] : [];
    this.sourceStages = Array.isArray(data.source_stages)
      ? data.source_stages.map((k) => String(k).trim().toUpperCase()).filter(Boolean)
      : [];
    this.assignedParameters = Array.isArray(data.assigned_parameters) ? [...data.assigned_parameters] : [];
    this.mutableParameters = Array.isArray(data.mutable_parameters) ? [...data.mutable_parameters] : [];
    this.intermediateStatuses = Array.isArray(data.intermediate_statuses) ? [...data.intermediate_statuses] : [];
    this.customFields = Array.isArray(data.custom_fields) ? [...data.custom_fields] : [];
    this.enabledWidgets = data.enabled_widgets && typeof data.enabled_widgets === 'object'
      ? { ...data.enabled_widgets }
      : WidgetRegistry.defaultMap(this.stageKey);
    this.isFirstWorkCenter = Boolean(data.is_first_work_center);
  }

  get unitCategory() {
    return WorkUnitCategory.WORK_CENTER;
  }

  get isInDivision() {
    return Boolean(this.parentStageKey);
  }

  allowsDropFaulty() {
    if (this._allowDropFaulty !== null && this._allowDropFaulty !== undefined) {
      return Boolean(this._allowDropFaulty);
    }
    return Boolean(this.constructor.defaultAllowDropFaulty);
  }

  getWidgets() {
    return WidgetRegistry.fromMap(this.enabledWidgets);
  }

  getWidget(widgetKey) {
    return WidgetRegistry.create(widgetKey, this.enabledWidgets?.[widgetKey] || {});
  }

  get supportsWipBuild() {
    return Boolean(this.constructor.supportsWipBuild);
  }

  get isIntakeCapable() {
    return Boolean(this.constructor.isIntakeCapable);
  }

  get hasDefinedOutputs() {
    return (this.outputItems && this.outputItems.length > 0) || Boolean(this.outputProductCode);
  }

  static findMissingRequiredParameters(parameters = [], rawValues = {}) {
    const vals = rawValues && typeof rawValues === 'object' ? rawValues : {};
    const missing = [];
    for (const p of parameters || []) {
      const isReq = Boolean(p.isRequired ?? p.is_required);
      if (!isReq) continue;
      const key = p.paramKey || p.param_key;
      let raw = vals[key];
      if (raw && typeof raw === 'object' && 'value' in raw) raw = raw.value;
      if (String(raw ?? '').trim() === '') missing.push(p);
    }
    return missing;
  }

  static findPassBlockers(parameters = [], rawValues = {}) {
    const vals = rawValues && typeof rawValues === 'object' ? rawValues : {};
    const blockers = [];
    for (const p of parameters || []) {
      const key = p.paramKey || p.param_key;
      if (!Object.prototype.hasOwnProperty.call(vals, key)) continue;
      const ptype = ParameterTypeRegistry.get(p.dataType || p.data_type);
      const { allowed, reason } = ptype.checkPassInterlock(vals[key], p.options || []);
      if (!allowed) {
        blockers.push({ param: p, key, name: p.name || key, reason });
      }
    }
    return blockers;
  }

  toJSON() {
    return {
      id: this.id,
      production_unit_id: this.productionUnitId,
      stage_key: this.stageKey,
      name: this.name,
      sequence_num: this.sequenceNum,
      description: this.description,
      parent_stage_key: this.parentStageKey,
      unit_category: WorkUnitCategory.WORK_CENTER,
      stage_role: this.stageRole,
      is_division: false,
      is_work_center: true,
      is_first_work_center: this.isFirstWorkCenter,
      allow_drop_faulty: this.allowsDropFaulty(),
      supports_wip_build: this.supportsWipBuild,
      is_intake_capable: this.isIntakeCapable,
      output_product_name: this.outputProductName,
      output_product_code: this.outputProductCode,
      output_items: [...this.outputItems],
      bom_inputs: [...this.bomInputs],
      source_stages: [...this.sourceStages],
      assigned_parameters: [...this.assignedParameters],
      mutable_parameters: [...this.mutableParameters],
      intermediate_statuses: [...this.intermediateStatuses],
      custom_fields: [...this.customFields],
      enabled_widgets: { ...this.enabledWidgets },
      created_at: this.createdAt,
    };
  }
}
