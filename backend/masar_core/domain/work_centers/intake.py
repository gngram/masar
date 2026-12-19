"""Intake / Material Receiving Work Center."""
from backend.masar_core.domain.enums import StageRole
from backend.masar_core.domain.work_unit import WorkCenter


class IntakeWorkCenter(WorkCenter):
    role = StageRole.INTAKE
    default_allow_drop_faulty = False
    supports_wip_build = False
    is_intake_capable = True
