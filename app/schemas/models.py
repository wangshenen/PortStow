from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50)
    password: str = Field(..., min_length=4, max_length=100)


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50)
    full_name: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=6, max_length=100)
    role: str = Field("DISPATCHER", pattern="^(ADMIN|DISPATCHER|VIEWER)$")
    department: str = Field("船舶配载中心", max_length=100)


class VesselCreateRequest(BaseModel):
    vessel_code: str = Field(..., min_length=2, max_length=30)
    vessel_name_zh: str = Field(..., min_length=1, max_length=128)
    vessel_name_en: str = Field(..., min_length=1, max_length=128)
    imo_no: str = Field(..., min_length=4, max_length=20)
    call_sign: str = Field("UNKNOWN", max_length=20)
    flag_code: str = Field("CN", min_length=2, max_length=2)
    vessel_type: str = Field("FCS", pattern="^(FCS|BAR)$")
    line_operator_code: str = Field(..., min_length=2, max_length=20)
    line_operator_name_zh: Optional[str] = None
    line_operator_name_en: Optional[str] = None
    owner_code: str = Field(..., min_length=2, max_length=30)
    owner_name_zh: Optional[str] = None
    owner_name_en: Optional[str] = None
    vessel_length: str = "300.00"
    vessel_width: str = "48.00"
    moulded_depth: str = "24.50"
    max_draft: str = "14.50"
    gross_tonnage: str = "110000.00"
    net_tonnage: str = "55000.00"
    deadweight_tonnage: str = "115000.00"
    max_capacity_teu: int = Field(10000, ge=1)
    reefer_capacity: int = Field(800, ge=0)
    remark: Optional[str] = None
    auto_init_structure: bool = False
    init_bay_count: int = Field(2, ge=1, le=20)
    init_max_row: str = "06"


class VesselUpdateRequest(BaseModel):
    vessel_name_zh: Optional[str] = None
    vessel_name_en: Optional[str] = None
    imo_no: Optional[str] = None
    call_sign: Optional[str] = None
    flag_code: Optional[str] = None
    vessel_type: Optional[str] = Field(None, pattern="^(FCS|BAR)$")
    line_operator_code: Optional[str] = None
    owner_code: Optional[str] = None
    vessel_length: Optional[str] = None
    vessel_width: Optional[str] = None
    moulded_depth: Optional[str] = None
    max_draft: Optional[str] = None
    gross_tonnage: Optional[str] = None
    net_tonnage: Optional[str] = None
    deadweight_tonnage: Optional[str] = None
    max_capacity_teu: Optional[int] = None
    reefer_capacity: Optional[int] = None
    remark: Optional[str] = None


class BayCreateRequest(BaseModel):
    vessel_id: str
    bay_no: int = Field(..., ge=1, le=99)
    bay_dh: str = Field(..., pattern="^(D|H)$")
    bay_type: str = Field("single", pattern="^(single|front|back)$")
    max_tier: str = Field(..., min_length=2, max_length=2)
    min_tier: str = Field(..., min_length=2, max_length=2)
    is_contain_00: int = Field(0, ge=0, le=1)
    max_row: str = Field(..., min_length=2, max_length=2)
    default_reefer_rows: List[str] = Field(default_factory=list)


class BayUpdateRequest(BaseModel):
    bay_type: str = Field("single", pattern="^(single|front|back)$")
    max_tier: str = Field(..., min_length=2, max_length=2)
    min_tier: str = Field(..., min_length=2, max_length=2)
    is_contain_00: int = Field(0, ge=0, le=1)
    max_row: str = Field(..., min_length=2, max_length=2)


class SlotUpdateRequest(BaseModel):
    is_reefer: int = Field(0, ge=0, le=1)
    reefer_socket_remark: Optional[str] = None
    reefer_voltage: Optional[int] = None
    reefer_frequency: Optional[str] = None
    reefer_max_power: Optional[str] = None
    is_hazardous_allowed: int = Field(1, ge=0, le=1)
    is_oversize_allowed: int = Field(0, ge=0, le=1)
    is_open_top_allowed: int = Field(0, ge=0, le=1)
    is_flat_rack_allowed: int = Field(0, ge=0, le=1)


class StowageValidateRequest(BaseModel):
    slot_id: str
    size_type_code: str
    is_reefer_cargo: bool = False
    is_hazardous_cargo: bool = False
    is_oversize_cargo: bool = False
    is_open_top_cargo: bool = False
    is_flat_rack_cargo: bool = False


class PortStowSavePlanRequest(BaseModel):
    plan_name: str = Field(..., min_length=1, max_length=100)
    algorithm: str = Field("MANUAL", max_length=40)
    voyage: str = Field("MV20261127", max_length=40)
    zone: Dict[str, Any] = Field(default_factory=dict)
    planCfg: Dict[str, Any] = Field(default_factory=dict)
    slotAssign: List[List[Any]] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)


class PortStowResetContainersRequest(BaseModel):
    seed: int = Field(20261127, ge=1, le=999999999)
    count: int = Field(600, ge=50, le=1068)


class PortStowOptimizeCompareRequest(BaseModel):
    time_limit_sec: float = Field(3.0, ge=0.8, le=8.0)
    seed: int = Field(42, ge=1, le=999999999)
    include_ablation: bool = False
    strategy: str = Field("balanced", pattern="^(balanced|crane_first|anti_rehandle|stability_first)$")
    w_dh: Optional[float] = Field(None, ge=0.1, le=5.0)
    w_overstow: Optional[float] = Field(None, ge=0.1, le=5.0)
    w_crane: Optional[float] = Field(None, ge=0.1, le=5.0)
    w_stability: Optional[float] = Field(None, ge=0.1, le=5.0)


class PortStowHfSubmitRequest(BaseModel):
    participant_code: str = Field(..., min_length=1, max_length=40)
    exp_group: str = Field(..., pattern="^(A_manual|B_ai_assisted)$")
    task_duration_sec: float = Field(..., ge=0.0, le=86400.0)
    manual_moves: int = Field(0, ge=0, le=10000)
    init_violations: int = Field(0, ge=0, le=10000)
    final_violations: int = Field(0, ge=0, le=10000)
    final_dh: int = Field(0, ge=0, le=100000)
    final_obj: float = Field(0.0, ge=0.0)
    sus_answers: List[int] = Field(..., min_length=10, max_length=10)
    tlx_answers: List[int] = Field(..., min_length=6, max_length=6)
    notes: Optional[str] = Field("", max_length=1000)
