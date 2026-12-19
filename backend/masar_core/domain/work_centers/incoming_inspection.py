"""Incoming Inspection / QA Gate Work Center."""
from backend.masar_core.domain.enums import StageRole
from backend.masar_core.domain.work_unit import WorkCenter


class IncomingInspectionWorkCenter(WorkCenter):
    role = StageRole.INCOMING_INSPECTION
    default_allow_drop_faulty = True
    supports_wip_build = False
    is_intake_capable = False
