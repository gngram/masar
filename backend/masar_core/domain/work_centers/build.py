"""Build / Assembly Work Center (supports WIP output building)."""
from backend.masar_core.domain.enums import StageRole
from backend.masar_core.domain.work_unit import WorkCenter


class BuildWorkCenter(WorkCenter):
    role = StageRole.BUILD
    default_allow_drop_faulty = False
    supports_wip_build = True
    is_intake_capable = False
