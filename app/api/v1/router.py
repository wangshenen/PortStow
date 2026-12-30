from typing import Any, Dict, Optional
import uuid
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from app.core.database import db_session
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_write_permission,
    verify_password,
)
from app.repositories.tos_repo import TosRepository
from app.schemas.models import (
    BayCreateRequest,
    BayUpdateRequest,
    LoginRequest,
    SlotUpdateRequest,
    StowageValidateRequest,
    UserCreateRequest,
    VesselCreateRequest,
    VesselUpdateRequest,
)
from app.services.tos_service import TosService, now_iso

router = APIRouter(prefix="/api/v1")

MASTER_TABLE_META = {
    "c_berth": {"pk": "berth_code", "audit": True},
    "c_area": {"pk": "area_code", "audit": True},
    "c_port": {"pk": "port_code", "audit": True},
    "c_country_iso": {"pk": "code_alpha2", "audit": True},
    "c_line_operator": {"pk": "operator_code", "audit": True},
    "c_vessel_owner": {"pk": "owner_code", "audit": True},
    "c_size_type_iso_code": {"pk": "size_type_code", "audit": True},
    "c_service_type": {"pk": "code", "audit": True},
}


@router.post("/auth/login", tags=["认证与用户"])
def login(req: LoginRequest):
    with db_session() as conn:
        user = conn.execute("SELECT * FROM sys_user WHERE username = ?", (req.username,)).fetchone()
        if not user or not verify_password(req.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        if user["is_active"] != 1:
            raise HTTPException(status_code=403, detail="该账号已被停用")
        token_payload = {
            "user_id": user["user_id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role": user["role"],
            "department": user["department"],
        }
        TosRepository.write_audit_log(conn, user["username"], user["role"], "LOGIN", "sys_user", user["username"], "用户登录 Web 管理系统")
        return {"access_token": create_access_token(token_payload), "token_type": "bearer", "user": token_payload}


@router.get("/auth/me", tags=["认证与用户"])
def get_me(user: dict = Depends(get_current_user)):
    return user


@router.get("/system/users", tags=["认证与用户"])
def list_users(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT user_id, username, full_name, role, department, is_active, created_at FROM sys_user ORDER BY created_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]


@router.post("/system/users", tags=["认证与用户"])
def create_user(req: UserCreateRequest, user: dict = Depends(get_current_user)):
    if user.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="仅系统管理员(ADMIN)可创建新账号")
    with db_session() as conn:
        uid = f"u-{uuid.uuid4().hex[:8]}"
        try:
            conn.execute(
                '''
                INSERT INTO sys_user (user_id, username, full_name, password_hash, role, department)
                VALUES (?, ?, ?, ?, ?, ?)
                ''',
                (uid, req.username, req.full_name, hash_password(req.password), req.role, req.department),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"账号创建失败（可能用户名已存在）: {exc}")
        TosRepository.write_audit_log(conn, user["username"], user["role"], "CREATE", "sys_user", req.username, f"创建账号 ({req.role})")
        return {"user_id": uid, "username": req.username}


@router.get("/system/dashboard", tags=["工作台与审计"])
def dashboard(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return TosService.get_dashboard_summary(conn)


@router.get("/system/audit-logs", tags=["工作台与审计"])
def audit_logs(limit: int = Query(50, ge=1, le=200), user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM sys_audit_log ORDER BY log_id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


@router.get("/vessels", tags=["船舶档案管理"])
def list_vessels(
    keyword: Optional[str] = None,
    vessel_type: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    with db_session() as conn:
        return TosRepository.list_vessels(conn, keyword, vessel_type)


@router.post("/vessels", tags=["船舶档案管理"])
def create_vessel(req: VesselCreateRequest, user: dict = Depends(require_write_permission)):
    with db_session() as conn:
        return TosService.create_vessel_with_relations(conn, req, user)


@router.put("/vessels/{vessel_id}", tags=["船舶档案管理"])
def update_vessel(vessel_id: str, req: VesselUpdateRequest, user: dict = Depends(require_write_permission)):
    with db_session() as conn:
        return TosService.update_vessel(conn, vessel_id, req, user)


@router.delete("/vessels/{vessel_id}", tags=["船舶档案管理"])
def delete_vessel(
    vessel_id: str,
    cascade: bool = Query(False, description="是否级联删除名下贝位与箱位"),
    user: dict = Depends(require_write_permission),
):
    with db_session() as conn:
        return TosService.delete_vessel_cascade(conn, vessel_id, cascade, user)


@router.get("/vessels/{vessel_id}/bays", tags=["船图与箱位结构"])
def list_vessel_bays(vessel_id: str, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return TosRepository.list_bays_by_vessel(conn, vessel_id)


@router.post("/bays", tags=["船图与箱位结构"])
def create_bay(req: BayCreateRequest, user: dict = Depends(require_write_permission)):
    with db_session() as conn:
        return TosService.create_bay_and_slots(conn, req, user)


@router.put("/bays/{bay_id}", tags=["船图与箱位结构"])
def update_bay(bay_id: str, req: BayUpdateRequest, user: dict = Depends(require_write_permission)):
    with db_session() as conn:
        return TosService.update_bay_and_sync_slots(conn, bay_id, req, user)


@router.delete("/bays/{bay_id}", tags=["船图与箱位结构"])
def delete_bay(bay_id: str, user: dict = Depends(require_write_permission)):
    with db_session() as conn:
        return TosService.delete_bay_cascade(conn, bay_id, user)


@router.get("/bays/{bay_id}/slots", tags=["船图与箱位结构"])
def list_bay_slots(bay_id: str, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        bay = conn.execute("SELECT * FROM vessel_bay WHERE vessel_bay_id = ?", (bay_id,)).fetchone()
        if not bay:
            raise HTTPException(status_code=404, detail="贝位不存在")
        slots = TosRepository.list_slots_by_bay(conn, bay_id)
        return {"bay": dict(bay), "slots": slots}


@router.put("/slots/{slot_id}", tags=["船图与箱位结构"])
def update_slot(slot_id: str, req: SlotUpdateRequest, user: dict = Depends(require_write_permission)):
    with db_session() as conn:
        return TosService.update_slot_rules(conn, slot_id, req, user)


@router.post("/stowage/validate", tags=["配载规则校验"])
def validate_stowage(req: StowageValidateRequest, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return TosService.validate_stowage(conn, req)


@router.get("/master/{table_name}", tags=["基础资料字典"])
def list_master_records(
    table_name: str,
    keyword: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    user: dict = Depends(get_current_user),
):
    if table_name not in MASTER_TABLE_META:
        raise HTTPException(status_code=400, detail="不支持的基础资料表名")
    with db_session() as conn:
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()]
        if keyword:
            like_clauses = " OR ".join(f"CAST({c} AS TEXT) LIKE ?" for c in cols[:6])
            rows = conn.execute(
                f"SELECT * FROM {table_name} WHERE {like_clauses} LIMIT ?",
                [*([f"%{keyword}%"] * min(len(cols), 6)), limit],
            ).fetchall()
        else:
            rows = conn.execute(f"SELECT * FROM {table_name} LIMIT ?", (limit,)).fetchall()
        dict_info = [
            dict(r)
            for r in conn.execute(
                "SELECT column_name, original_type, required, description FROM _field_dictionary WHERE table_name = ? ORDER BY ordinal ASC",
                (table_name,),
            ).fetchall()
        ]
        return {"table": table_name, "pk": MASTER_TABLE_META[table_name]["pk"], "columns": cols, "dictionary": dict_info, "items": [dict(r) for r in rows]}


@router.post("/master/{table_name}", tags=["基础资料字典"])
def create_master_record(
    table_name: str,
    payload: Dict[str, Any] = Body(...),
    user: dict = Depends(require_write_permission),
):
    if table_name not in MASTER_TABLE_META:
        raise HTTPException(status_code=400, detail="不支持的基础资料表名")
    pk_col = MASTER_TABLE_META[table_name]["pk"]
    with db_session() as conn:
        valid_cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
        data = {k: v for k, v in payload.items() if k in valid_cols and v != ""}
        ts = now_iso()
        if "created_at" in valid_cols:
            data.setdefault("created_at", ts)
            data.setdefault("created_by", user["username"])
            data.setdefault("updated_at", ts)
            data.setdefault("updated_by", user["username"])
        cols_str = ", ".join(data.keys())
        placeholders = ", ".join("?" for _ in data)
        try:
            conn.execute(f"INSERT INTO {table_name} ({cols_str}) VALUES ({placeholders})", list(data.values()))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"新增基础资料失败（主键冲突或字段校验不通过）: {exc}")
        TosRepository.write_audit_log(conn, user["username"], user["role"], "CREATE", table_name, str(data.get(pk_col, "")), "新增基础字典记录")
        return {"status": "ok", "pk": data.get(pk_col)}


@router.delete("/master/{table_name}/{pk_value}", tags=["基础资料字典"])
def delete_master_record(
    table_name: str,
    pk_value: str,
    user: dict = Depends(require_write_permission),
):
    if table_name not in MASTER_TABLE_META:
        raise HTTPException(status_code=400, detail="不支持的基础资料表名")
    pk_col = MASTER_TABLE_META[table_name]["pk"]
    with db_session() as conn:
        try:
            cur = conn.execute(f"DELETE FROM {table_name} WHERE {pk_col} = ?", (pk_value,))
        except Exception as exc:
            raise HTTPException(status_code=409, detail=f"该记录正被船舶主表引用（外键约束 ON DELETE RESTRICT），无法直接删除: {exc}")
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="记录不存在")
        TosRepository.write_audit_log(conn, user["username"], user["role"], "DELETE", table_name, pk_value, "删除基础字典记录")
        return {"status": "deleted", "pk": pk_value}


# ==================== 6. 2D 船图横剖面交互与拖拽配载换位 ====================
@router.get("/vessels/{vessel_id}/bay-section/{bay_no}", tags=["2D船图与拖拽配载"])
def get_bay_cross_section(vessel_id: str, bay_no: int, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        vessel = TosRepository.get_vessel(conn, vessel_id)
        if not vessel:
            raise HTTPException(status_code=404, detail="船舶不存在")
        bays = conn.execute(
            "SELECT * FROM vessel_bay WHERE vessel_id = ? AND bay_no = ? ORDER BY bay_dh ASC",
            (vessel_id, bay_no),
        ).fetchall()
        bay_list = [dict(b) for b in bays]
        bay_ids = [b["vessel_bay_id"] for b in bay_list]
        slots = []
        if bay_ids:
            placeholders = ",".join("?" for _ in bay_ids)
            slot_rows = conn.execute(
                f'''
                SELECT
                    vs.*,
                    vb.bay_no,
                    vb.bay_dh,
                    vb.bay_type,
                    sp.plan_id,
                    sp.container_no,
                    sp.size_type_code,
                    sp.gross_weight_t,
                    sp.pod_code,
                    sp.cargo_type
                FROM vessel_slot vs
                JOIN vessel_bay vb ON vs.bay_id = vb.vessel_bay_id
                LEFT JOIN stowage_plan sp ON sp.slot_id = vs.slot_id
                WHERE vs.bay_id IN ({placeholders})
                ''',
                bay_ids,
            ).fetchall()
            slots = [dict(r) for r in slot_rows]
        return {"vessel": vessel, "bay_no": bay_no, "bays": bay_list, "slots": slots}


@router.post("/vessels/{vessel_id}/bay-section/{bay_no}/seed-containers", tags=["2D船图与拖拽配载"])
def seed_sample_containers(vessel_id: str, bay_no: int, user: dict = Depends(require_write_permission)):
    with db_session() as conn:
        slots = conn.execute(
            '''
            SELECT vs.* FROM vessel_slot vs
            JOIN vessel_bay vb ON vs.bay_id = vb.vessel_bay_id
            WHERE vb.vessel_id = ? AND vb.bay_no = ?
            ORDER BY vb.bay_dh DESC, CAST(vs.tier_no AS INTEGER) ASC, CAST(vs.row_no AS INTEGER) ASC
            ''',
            (vessel_id, bay_no),
        ).fetchall()
        if not slots:
            raise HTTPException(status_code=404, detail="该贝位暂无箱位")
        # Clear existing demo containers in this bay
        conn.execute(
            "DELETE FROM stowage_plan WHERE slot_id IN (SELECT vs.slot_id FROM vessel_slot vs JOIN vessel_bay vb ON vs.bay_id = vb.vessel_bay_id WHERE vb.vessel_id = ? AND vb.bay_no = ?)",
            (vessel_id, bay_no),
        )
        sample_specs = [
            ("COSU2048192", "22G1", 21.4, "SGSIN", "GP"),
            ("CSNU6819204", "45G1", 24.8, "NLRTM", "GP"),
            ("TEMU9910283", "45R1", 19.2, "DEHAM", "RF"),
            ("OOCU4512098", "22G1", 16.5, "USLAX", "GP"),
            ("MSCU7721045", "42G1", 22.0, "AEDUB", "DG"),
            ("MAEU5109284", "22R1", 18.0, "JPTYO", "RF"),
            ("EGLV3094812", "45G1", 23.6, "KRPUS", "GP"),
            ("TRLU8821903", "22U1", 15.8, "GBFLX", "OT"),
        ]
        ts = now_iso()
        inserted = 0
        idx = 0
        for s in slots:
            if idx >= len(sample_specs):
                break
            cno, iso, wt, pod, ctype = sample_specs[idx]
            if ctype == "RF" and s["is_reefer"] != 1:
                continue
            if ctype == "DG" and s["is_hazardous_allowed"] != 1:
                continue
            if ctype == "OT" and s["is_open_top_allowed"] != 1:
                continue
            conn.execute(
                '''
                INSERT INTO stowage_plan (plan_id, vessel_id, slot_id, container_no, size_type_code, gross_weight_t, pod_code, cargo_type, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (str(uuid.uuid4()), vessel_id, s["slot_id"], cno, iso, wt, pod, ctype, ts, user["username"]),
            )
            inserted += 1
            idx += 1
        TosRepository.write_audit_log(
            conn, user["username"], user["role"], "SEED_STOWAGE", "stowage_plan", f"Bay-{bay_no:02d}", f"为 {bay_no:02d} 贝生成 {inserted} 个配载集装箱样本"
        )
        return {"inserted": inserted}


@router.post("/stowage/place", tags=["2D船图与拖拽配载"])
def place_or_update_container(payload: Dict[str, Any] = Body(...), user: dict = Depends(require_write_permission)):
    slot_id = payload.get("slot_id")
    container_no = (payload.get("container_no") or "").strip().upper()
    size_type_code = (payload.get("size_type_code") or "22G1").strip().upper()
    cargo_type = (payload.get("cargo_type") or "GP").strip().upper()
    pod_code = (payload.get("pod_code") or "SGSIN").strip().upper()
    gross_weight_t = float(payload.get("gross_weight_t") or 18.5)

    if not slot_id or not container_no:
        raise HTTPException(status_code=400, detail="箱位ID与箱号不能为空")

    with db_session() as conn:
        slot = conn.execute(
            '''
            SELECT vs.*, vb.vessel_id FROM vessel_slot vs
            JOIN vessel_bay vb ON vs.bay_id = vb.vessel_bay_id
            WHERE vs.slot_id = ?
            ''',
            (slot_id,),
        ).fetchone()
        if not slot:
            raise HTTPException(status_code=404, detail="目标箱位不存在")

        # 规则校验
        if cargo_type == "RF" and slot["is_reefer"] != 1:
            raise HTTPException(status_code=400, detail=f"配载拦截：箱位 {slot['slot_code']} 无冷藏插座，不可放置冷藏箱(RF)")
        if cargo_type == "DG" and slot["is_hazardous_allowed"] != 1:
            raise HTTPException(status_code=400, detail=f"配载拦截：箱位 {slot['slot_code']} 禁止装载危险品(DG)")
        if cargo_type == "OOG" and slot["is_oversize_allowed"] != 1:
            raise HTTPException(status_code=400, detail=f"配载拦截：箱位 {slot['slot_code']} 禁止装载超限箱(OOG)")
        if cargo_type == "OT" and slot["is_open_top_allowed"] != 1:
            raise HTTPException(status_code=400, detail=f"配载拦截：箱位 {slot['slot_code']} 禁止装载开顶箱(OT)")
        if cargo_type == "FR" and slot["is_flat_rack_allowed"] != 1:
            raise HTTPException(status_code=400, detail=f"配载拦截：箱位 {slot['slot_code']} 禁止装载框架箱(FR)")

        ts = now_iso()
        conn.execute("DELETE FROM stowage_plan WHERE slot_id = ?", (slot_id,))
        conn.execute(
            '''
            INSERT INTO stowage_plan (plan_id, vessel_id, slot_id, container_no, size_type_code, gross_weight_t, pod_code, cargo_type, updated_at, updated_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (str(uuid.uuid4()), slot["vessel_id"], slot_id, container_no, size_type_code, gross_weight_t, pod_code, cargo_type, ts, user["username"]),
        )
        TosRepository.write_audit_log(
            conn, user["username"], user["role"], "PLACE_CTN", "stowage_plan", container_no, f"配载至箱位 {slot['slot_code']} ({cargo_type})"
        )
        return {"status": "ok", "slot_code": slot["slot_code"]}


@router.delete("/stowage/slot/{slot_id}", tags=["2D船图与拖拽配载"])
def remove_container_from_slot(slot_id: str, user: dict = Depends(require_write_permission)):
    with db_session() as conn:
        row = conn.execute("SELECT * FROM stowage_plan WHERE slot_id = ?", (slot_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="该箱位当前为空")
        conn.execute("DELETE FROM stowage_plan WHERE slot_id = ?", (slot_id,))
        TosRepository.write_audit_log(
            conn, user["username"], user["role"], "UNLOAD_CTN", "stowage_plan", row["container_no"], f"从箱位移除集装箱"
        )
        return {"status": "removed"}


@router.post("/stowage/move", tags=["2D船图与拖拽配载"])
def move_or_swap_container(payload: Dict[str, Any] = Body(...), user: dict = Depends(require_write_permission)):
    from_slot_id = payload.get("from_slot_id")
    to_slot_id = payload.get("to_slot_id")
    if not from_slot_id or not to_slot_id or from_slot_id == to_slot_id:
        raise HTTPException(status_code=400, detail="源箱位与目标箱位无效")

    with db_session() as conn:
        src_ctn = conn.execute("SELECT * FROM stowage_plan WHERE slot_id = ?", (from_slot_id,)).fetchone()
        if not src_ctn:
            raise HTTPException(status_code=400, detail="源箱位没有集装箱可移动")

        src_slot = conn.execute("SELECT * FROM vessel_slot WHERE slot_id = ?", (from_slot_id,)).fetchone()
        dst_slot = conn.execute("SELECT * FROM vessel_slot WHERE slot_id = ?", (to_slot_id,)).fetchone()
        if not dst_slot:
            raise HTTPException(status_code=404, detail="目标箱位不存在")

        dst_ctn = conn.execute("SELECT * FROM stowage_plan WHERE slot_id = ?", (to_slot_id,)).fetchone()

        def check_fit(ctn, slt):
            ct = ctn["cargo_type"]
            if ct == "RF" and slt["is_reefer"] != 1:
                return f"箱号 {ctn['container_no']} 为冷藏箱(RF)，目标箱位 {slt['slot_code']} 无冷藏插座"
            if ct == "DG" and slt["is_hazardous_allowed"] != 1:
                return f"箱号 {ctn['container_no']} 为危险品(DG)，目标箱位 {slt['slot_code']} 禁止装载危品"
            if ct == "OOG" and slt["is_oversize_allowed"] != 1:
                return f"箱号 {ctn['container_no']} 为超限箱(OOG)，目标箱位 {slt['slot_code']} 禁止装载超限箱"
            if ct == "OT" and slt["is_open_top_allowed"] != 1:
                return f"箱号 {ctn['container_no']} 为开顶箱(OT)，目标箱位 {slt['slot_code']} 禁止装载开顶箱"
            if ct == "FR" and slt["is_flat_rack_allowed"] != 1:
                return f"箱号 {ctn['container_no']} 为框架箱(FR)，目标箱位 {slt['slot_code']} 禁止装载框架箱"
            return None

        err1 = check_fit(src_ctn, dst_slot)
        if err1:
            raise HTTPException(status_code=400, detail=f"拖拽调箱拦截：{err1}")
        if dst_ctn:
            err2 = check_fit(dst_ctn, src_slot)
            if err2:
                raise HTTPException(status_code=400, detail=f"对调拦截：{err2}")

        ts = now_iso()
        if dst_ctn:
            # Swap two containers safely via temp slot_id
            conn.execute("UPDATE stowage_plan SET slot_id = '__TEMP_SWAP__' WHERE plan_id = ?", (src_ctn["plan_id"],))
            conn.execute(
                "UPDATE stowage_plan SET slot_id = ?, updated_at = ?, updated_by = ? WHERE plan_id = ?",
                (from_slot_id, ts, user["username"], dst_ctn["plan_id"]),
            )
            conn.execute(
                "UPDATE stowage_plan SET slot_id = ?, updated_at = ?, updated_by = ? WHERE plan_id = ?",
                (to_slot_id, ts, user["username"], src_ctn["plan_id"]),
            )
            msg = f"拖拽对调：{src_ctn['container_no']}({src_slot['slot_code']}) ⇄ {dst_ctn['container_no']}({dst_slot['slot_code']})"
        else:
            conn.execute(
                "UPDATE stowage_plan SET slot_id = ?, updated_at = ?, updated_by = ? WHERE plan_id = ?",
                (to_slot_id, ts, user["username"], src_ctn["plan_id"]),
            )
            msg = f"拖拽移箱：{src_ctn['container_no']} 从 {src_slot['slot_code']} 移至 {dst_slot['slot_code']}"

        TosRepository.write_audit_log(conn, user["username"], user["role"], "DRAG_MOVE", "stowage_plan", src_ctn["container_no"], msg)
        return {"status": "moved", "message": msg}


@router.post("/slots/batch-update", tags=["2D船图与拖拽配载"])
def batch_update_slots(payload: Dict[str, Any] = Body(...), user: dict = Depends(require_write_permission)):
    slot_ids = payload.get("slot_ids") or []
    updates = payload.get("updates") or {}
    mode_label = payload.get("mode_label") or "批量标记"
    if not slot_ids or not isinstance(slot_ids, list):
        raise HTTPException(status_code=400, detail="请先在船图上拖动选择至少一个箱位")

    allowed_fields = {
        "is_reefer",
        "reefer_voltage",
        "reefer_frequency",
        "reefer_max_power",
        "reefer_socket_remark",
        "is_hazardous_allowed",
        "is_oversize_allowed",
        "is_open_top_allowed",
        "is_flat_rack_allowed",
    }
    clean_updates = {k: v for k, v in updates.items() if k in allowed_fields}
    if not clean_updates:
        raise HTTPException(status_code=400, detail="没有有效的可更新箱位属性")

    with db_session() as conn:
        set_clause = ", ".join(f"{k} = ?" for k in clean_updates.keys())
        vals = list(clean_updates.values())
        updated_cnt = 0
        for sid in slot_ids:
            cur = conn.execute(f"UPDATE vessel_slot SET {set_clause} WHERE slot_id = ?", [*vals, sid])
            updated_cnt += cur.rowcount

        TosRepository.write_audit_log(
            conn,
            user["username"],
            user["role"],
            "BATCH_MARK",
            "vessel_slot",
            f"{updated_cnt} slots",
            f"[{mode_label}] 批量更新 {updated_cnt} 个箱位属性: {clean_updates}",
        )
        return {"updated_count": updated_cnt, "updates": clean_updates}
