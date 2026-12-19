/**
 * Built-in Work Center subclasses and WorkCenterFactory.
 * 1:1 mirror of masar_core/domain/work_centers/.
 */
import { StageRole, WorkUnitCategory } from '../core/enums.js';
import { Division, WorkCenter } from './WorkUnit.js';

export class GeneralWorkCenter extends WorkCenter {
  static role = StageRole.GENERAL;
  static defaultAllowDropFaulty = false;
  static supportsWipBuild = false;
  static isIntakeCapable = false;
}

export class IntakeWorkCenter extends WorkCenter {
  static role = StageRole.INTAKE;
  static defaultAllowDropFaulty = false;
  static supportsWipBuild = false;
  static isIntakeCapable = true;
}

export class IncomingInspectionWorkCenter extends WorkCenter {
  static role = StageRole.INCOMING_INSPECTION;
  static defaultAllowDropFaulty = true;
  static supportsWipBuild = false;
  static isIntakeCapable = false;
}

export class StoreWorkCenter extends WorkCenter {
  static role = StageRole.STORE;
  static defaultAllowDropFaulty = false;
  static supportsWipBuild = false;
  static isIntakeCapable = false;
}

export class BuildWorkCenter extends WorkCenter {
  static role = StageRole.BUILD;
  static defaultAllowDropFaulty = false;
  static supportsWipBuild = true;
  static isIntakeCapable = false;
}

export class TestWorkCenter extends WorkCenter {
  static role = StageRole.TEST;
  static defaultAllowDropFaulty = true;
  static supportsWipBuild = false;
  static isIntakeCapable = false;
}

export class PackageWorkCenter extends WorkCenter {
  static role = StageRole.PACKAGE;
  static defaultAllowDropFaulty = false;
  static supportsWipBuild = false;
  static isIntakeCapable = false;
}

export class ReleaseWorkCenter extends WorkCenter {
  static role = StageRole.RELEASE;
  static defaultAllowDropFaulty = false;
  static supportsWipBuild = false;
  static isIntakeCapable = false;
}

export class WorkCenterFactory {
  static _roleMap = {
    [StageRole.GENERAL]: GeneralWorkCenter,
    [StageRole.INTAKE]: IntakeWorkCenter,
    [StageRole.INCOMING_INSPECTION]: IncomingInspectionWorkCenter,
    [StageRole.STORE]: StoreWorkCenter,
    [StageRole.BUILD]: BuildWorkCenter,
    [StageRole.TEST]: TestWorkCenter,
    [StageRole.PACKAGE]: PackageWorkCenter,
    [StageRole.RELEASE]: ReleaseWorkCenter,
  };

  static getClass(stageRole) {
    const key = String(stageRole || StageRole.GENERAL).trim().toUpperCase();
    return WorkCenterFactory._roleMap[key] || GeneralWorkCenter;
  }

  static allClasses() {
    return Object.values(WorkCenterFactory._roleMap);
  }

  static fromJSON(json) {
    if (!json) return null;
    const category = String(json.unit_category || WorkUnitCategory.WORK_CENTER).trim().toUpperCase();
    if (category === WorkUnitCategory.DIVISION) {
      return Division.fromJSON(json);
    }
    const Cls = WorkCenterFactory.getClass(json.stage_role);
    return new Cls(json);
  }
}
