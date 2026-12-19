"""QA Testing / Characterization Work Center."""
from backend.masar_core.domain.enums import StageRole
from backend.masar_core.domain.work_unit import WorkCenter


class TestWorkCenter(WorkCenter):
    role = StageRole.TEST
    default_allow_drop_faulty = True
    supports_wip_build = False
    is_intake_capable = False
