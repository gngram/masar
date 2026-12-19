"""WorkCenterFactory — dispatches strictly on canonical StageRole.

Zero stage-key or name-guessing heuristics. Mirrored 1:1 by web/js/domain/WorkCenters.js.
"""
from backend.masar_core.domain.enums import StageRole, WorkUnitCategory
from backend.masar_core.domain.work_unit import Division, WorkCenter, WorkUnit
from backend.masar_core.domain.work_centers.build import BuildWorkCenter
from backend.masar_core.domain.work_centers.general import GeneralWorkCenter
from backend.masar_core.domain.work_centers.incoming_inspection import IncomingInspectionWorkCenter
from backend.masar_core.domain.work_centers.intake import IntakeWorkCenter
from backend.masar_core.domain.work_centers.package import PackageWorkCenter
from backend.masar_core.domain.work_centers.release import ReleaseWorkCenter
from backend.masar_core.domain.work_centers.store import StoreWorkCenter
from backend.masar_core.domain.work_centers.test_center import TestWorkCenter


class WorkCenterFactory:
    """Factory resolving WorkUnit ORM models into canonical OOP instances."""
    _ROLE_MAP: dict[str, type[WorkCenter]] = {
        StageRole.GENERAL: GeneralWorkCenter,
        StageRole.INTAKE: IntakeWorkCenter,
        StageRole.INCOMING_INSPECTION: IncomingInspectionWorkCenter,
        StageRole.STORE: StoreWorkCenter,
        StageRole.BUILD: BuildWorkCenter,
        StageRole.TEST: TestWorkCenter,
        StageRole.PACKAGE: PackageWorkCenter,
        StageRole.RELEASE: ReleaseWorkCenter,
    }

    @classmethod
    def get_class(cls, stage_role: str) -> type[WorkCenter]:
        key = str(stage_role or StageRole.GENERAL).strip().upper()
        return cls._ROLE_MAP.get(key, GeneralWorkCenter)

    @classmethod
    def all_classes(cls) -> list[type[WorkCenter]]:
        return list(cls._ROLE_MAP.values())

    @classmethod
    def from_model(cls, stage, is_first_work_center: bool = False) -> WorkUnit:
        category = str(getattr(stage, 'unit_category', WorkUnitCategory.WORK_CENTER) or WorkUnitCategory.WORK_CENTER).strip().upper()
        if category == WorkUnitCategory.DIVISION:
            return Division.from_model(stage)

        role = str(getattr(stage, 'stage_role', StageRole.GENERAL) or StageRole.GENERAL).strip().upper()
        wc_cls = cls.get_class(role)
        return wc_cls(
            id=str(stage.id),
            production_unit_id=str(stage.production_unit_id) if stage.production_unit_id else None,
            stage_key=stage.stage_key,
            name=stage.name,
            sequence_num=stage.sequence_num,
            description=stage.description,
            parent_stage_key=stage.parent_stage_key,
            stage_role=role if role in StageRole.VALID else StageRole.GENERAL,
            allow_drop_faulty=stage.allow_drop_faulty,
            output_product_name=stage.output_product_name,
            output_product_code=stage.output_product_code,
            output_items=stage.output_items or [],
            bom_inputs=stage.bom_inputs or [],
            source_stages=stage.source_stages or [],
            assigned_parameters=stage.assigned_parameters or [],
            mutable_parameters=stage.mutable_parameters or [],
            intermediate_statuses=stage.intermediate_statuses or [],
            custom_fields=stage.custom_fields or [],
            enabled_widgets=stage.enabled_widgets or {},
            instructions_pdf_name=getattr(stage, 'instructions_pdf_name', '') or '',
            instructions_pdf_size=int(getattr(stage, 'instructions_pdf_size', 0) or 0),
            instructions_pdf_updated_at=(
                stage.instructions_pdf_updated_at.isoformat()
                if getattr(stage, 'instructions_pdf_updated_at', None)
                else ''
            ),
            instructions_pdf_uploaded_by=getattr(stage, 'instructions_pdf_uploaded_by', '') or '',
            is_first_work_center=is_first_work_center,
            created_at=stage.created_at.isoformat() if stage.created_at else None,
        )


__all__ = [
    'WorkCenterFactory',
    'GeneralWorkCenter',
    'IntakeWorkCenter',
    'IncomingInspectionWorkCenter',
    'StoreWorkCenter',
    'BuildWorkCenter',
    'TestWorkCenter',
    'PackageWorkCenter',
    'ReleaseWorkCenter',
]
