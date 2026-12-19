"""Cleanroom Store / Inventory Work Center."""
from backend.masar_core.domain.enums import StageRole
from backend.masar_core.domain.work_unit import WorkCenter


class StoreWorkCenter(WorkCenter):
    role = StageRole.STORE
    default_allow_drop_faulty = False
    supports_wip_build = False
    is_intake_capable = False
