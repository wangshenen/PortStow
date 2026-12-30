from datetime import datetime, timezone, timedelta
import sqlite3
from typing import Any, Dict, List, Tuple
import uuid
from fastapi import HTTPException
from app.repositories.tos_repo import TosRepository
from app.schemas.models import (
    BayCreateRequest,
    BayUpdateRequest,
    SlotUpdateRequest,
    StowageValidateRequest,
    VesselCreateRequest,
    VesselUpdateRequest,
)

TZ_CN = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(TZ_CN).isoformat()


def compute_bay_grid(max_row: str, min_tier: str, max_tier: str, is_contain_00: int) -> Tuple[List[str], List[str]]:
    r_max = int(max_row)
    t_min = int(min_tier)
    t_max = int(max_tier)
    if t_min > t_max or t_min % 2 != 0 or t_max % 2 != 0:
        raise HTTPException(status_code=400, detail="层号(min_tier/max_tier)必须为偶数且起始层不大于最高层（如甲板 82~90，舱内 02~10）")
    if r_max < 1 or r_max > 30:
        raise HTTPException(status_code=400, detail="最大排数(max_row)必须在 01 ~ 30 之间")

    rows = (["00"] if is_contain_00 == 1 else []) + [f"{r:02d}" for r in range(1, r_max + 1)]
    tiers = [f"{t:02d}" for t in range(t_min, t_max + 1, 2)]
    return rows, tiers


class TosService:
    @staticmethod
    def get_dashboard_summary(conn: sqlite3.Connection) -> Dict[str, Any]:
        stats = {
            "vessel_count": conn.execute("SELECT COUNT(1) FROM vessel").fetchone()[0],
            "bay_count": conn.execute("SELECT COUNT(1) FROM vessel_bay").fetchone()[0],
            "slot_count": conn.execute("SELECT COUNT(1) FROM vessel_slot").fetchone()[0],
            "reefer_slot_count": conn.execute("SELECT COUNT(1) FROM vessel_slot WHERE is_reefer = 1").fetchone()[0],
            "port_count": conn.execute("SELECT COUNT(1) FROM c_port").fetchone()[0],
            "operator_count": conn.execute("SELECT COUNT(1) FROM c_line_operator").fetchone()[0],
            "berth_count": conn.execute("SELECT COUNT(1) FROM c_berth").fetchone()[0],
            "iso_code_count": conn.execute("SELECT COUNT(1) FROM c_size_type_iso_code").fetchone()[0],
        }
        recent_logs = [
            dict(r)
            for r in conn.execute("SELECT * FROM sys_audit_log ORDER BY log_id DESC LIMIT 12").fetchall()
        ]
        return {"stats": stats, "recent_logs": recent_logs}

    @staticmethod
    def create_vessel_with_relations(conn: sqlite3.Connection, req: VesselCreateRequest, user: dict) -> Dict[str, Any]:
        ts = now_iso()
        username = user["username"]
        auto_actions: List[str] = []

        flag_row = conn.execute("SELECT code_alpha2 FROM c_country_iso WHERE code_alpha2 = ?", (req.flag_code.upper(),)).fetchone()
        if not flag_row:
            raise HTTPException(status_code=400, detail=f"船旗国代码 '{req.flag_code}' 不在 c_country_iso 标准字典中")

        op_code = req.line_operator_code.upper()
        op_row = conn.execute("SELECT operator_code FROM c_line_operator WHERE operator_code = ?", (op_code,)).fetchone()
        if not op_row:
            op_zh = req.line_operator_name_zh or f"{op_code} 航运公司"
            op_en = req.line_operator_name_en or f"{op_code} Shipping Line"
            conn.execute(
                '''
                INSERT INTO c_line_operator (operator_code, operator_name_zh, operator_name_en, imo_company_no, remark, created_at, created_by, updated_at, updated_by)
                VALUES (?, ?, ?, ?, '建船时自动补录', ?, ?, ?, ?)
                ''',
                (op_code, op_zh, op_en, "0000000", ts, username, ts, username),
            )
            auto_actions.append(f"自动在 c_line_operator 补录船公司 [{op_code}]")

        own_code = req.owner_code.upper()
        own_row = conn.execute("SELECT owner_code FROM c_vessel_owner WHERE owner_code = ?", (own_code,)).fetchone()
        if not own_row:
            own_zh = req.owner_name_zh or f"{own_code} 船东实体"
            own_en = req.owner_name_en or f"{own_code} Vessel Owner"
            conn.execute(
                '''
                INSERT INTO c_vessel_owner (owner_code, owner_name_zh, owner_name_en, remark, created_at, created_by, updated_at, updated_by)
                VALUES (?, ?, ?, '建船时自动补录', ?, ?, ?, ?)
                ''',
                (own_code, own_zh, own_en, ts, username, ts, username),
            )
            auto_actions.append(f"自动在 c_vessel_owner 补录船东 [{own_code}]")

        vessel_id = str(uuid.uuid4())
        v_code = req.vessel_code.upper()
        try:
            conn.execute(
                '''
                INSERT INTO vessel (
                    vessel_id, vessel_code, vessel_name_zh, vessel_name_en, imo_no, call_sign,
                    flag_code, vessel_type, line_operator_code, owner_code,
                    vessel_length, vessel_width, moulded_depth, max_draft,
                    gross_tonnage, net_tonnage, deadweight_tonnage,
                    max_capacity_teu, reefer_capacity, source_type, remark,
                    created_at, created_by, updated_at, updated_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'MANUAL', ?, ?, ?, ?, ?)
                ''',
                (
                    vessel_id, v_code, req.vessel_name_zh, req.vessel_name_en, req.imo_no, req.call_sign,
                    req.flag_code.upper(), req.vessel_type, op_code, own_code,
                    req.vessel_length, req.vessel_width, req.moulded_depth, req.max_draft,
                    req.gross_tonnage, req.net_tonnage, req.deadweight_tonnage,
                    req.max_capacity_teu, req.reefer_capacity, req.remark,
                    ts, username, ts, username,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=400, detail=f"船舶代码重复或外键约束冲突: {exc}")

        generated_slots = 0
        if req.auto_init_structure:
            for idx in range(req.init_bay_count):
                bay_no = 1 + idx * 2
                for bay_dh, min_t, max_t in [("D", "82", "86"), ("H", "02", "06")]:
                    bay_req = BayCreateRequest(
                        vessel_id=vessel_id,
                        bay_no=bay_no,
                        bay_dh=bay_dh,
                        bay_type="single",
                        min_tier=min_t,
                        max_tier=max_t,
                        is_contain_00=0,
                        max_row=req.init_max_row,
                        default_reefer_rows=["01", "02"] if bay_dh == "D" else [],
                    )
                    res = TosService.create_bay_and_slots(conn, bay_req, user, write_log=False)
                    generated_slots += res["generated_slots"]
            auto_actions.append(f"自动初始化 {req.init_bay_count * 2} 个贝位及 {generated_slots} 个标准箱位")

        summary = f"新增船舶 {v_code}({req.vessel_name_zh})" + (f"；{'；'.join(auto_actions)}" if auto_actions else "")
        TosRepository.write_audit_log(conn, username, user["role"], "CREATE_CASCADE", "vessel", v_code, summary)
        return {"vessel_id": vessel_id, "vessel_code": v_code, "auto_actions": auto_actions}

    @staticmethod
    def update_vessel(conn: sqlite3.Connection, vessel_id: str, req: VesselUpdateRequest, user: dict) -> Dict[str, Any]:
        existing = TosRepository.get_vessel(conn, vessel_id)
        if not existing:
            raise HTTPException(status_code=404, detail="未找到指定船舶")
        updates = {k: v for k, v in req.model_dump().items() if v is not None}
        if not updates:
            return existing
        updates["updated_at"] = now_iso()
        updates["updated_by"] = user["username"]
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        try:
            conn.execute(f"UPDATE vessel SET {set_clause} WHERE vessel_id = ?", [*updates.values(), vessel_id])
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=400, detail=f"关联外键校验失败: {exc}")
        TosRepository.write_audit_log(
            conn, user["username"], user["role"], "UPDATE", "vessel", existing["vessel_code"], f"更新字段: {', '.join(updates.keys())}"
        )
        return TosRepository.get_vessel(conn, vessel_id)

    @staticmethod
    def delete_vessel_cascade(conn: sqlite3.Connection, vessel_id: str, cascade: bool, user: dict) -> Dict[str, Any]:
        vessel = TosRepository.get_vessel(conn, vessel_id)
        if not vessel:
            raise HTTPException(status_code=404, detail="船舶不存在")

        bay_cnt = conn.execute("SELECT COUNT(1) FROM vessel_bay WHERE vessel_id = ?", (vessel_id,)).fetchone()[0]
        slot_cnt = conn.execute(
            "SELECT COUNT(1) FROM vessel_slot vs JOIN vessel_bay vb ON vs.bay_id = vb.vessel_bay_id WHERE vb.vessel_id = ?",
            (vessel_id,),
        ).fetchone()[0]

        if (bay_cnt > 0 or slot_cnt > 0) and not cascade:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "RELATIONAL_DEPENDENCY",
                    "message": f"船舶 [{vessel['vessel_code']}] 下关联了 {bay_cnt} 个贝位和 {slot_cnt} 个箱位（数据库约束 ON DELETE RESTRICT），请确认是否执行级联删除。",
                    "bay_count": bay_cnt,
                    "slot_count": slot_cnt,
                },
            )

        conn.execute(
            "DELETE FROM vessel_slot WHERE bay_id IN (SELECT vessel_bay_id FROM vessel_bay WHERE vessel_id = ?)",
            (vessel_id,),
        )
        conn.execute("DELETE FROM vessel_bay WHERE vessel_id = ?", (vessel_id,))
        conn.execute("DELETE FROM vessel WHERE vessel_id = ?", (vessel_id,))

        detail = f"级联删除船舶 [{vessel['vessel_code']}]，同步清理 {bay_cnt} 个贝位、{slot_cnt} 个箱位"
        TosRepository.write_audit_log(conn, user["username"], user["role"], "DELETE_CASCADE", "vessel", vessel["vessel_code"], detail)
        return {"deleted_vessel": vessel["vessel_code"], "deleted_bays": bay_cnt, "deleted_slots": slot_cnt}

    @staticmethod
    def create_bay_and_slots(conn: sqlite3.Connection, req: BayCreateRequest, user: dict, write_log: bool = True) -> Dict[str, Any]:
        if req.bay_no % 2 != 1:
            raise HTTPException(status_code=400, detail="集装箱船贝位号(bay_no)必须为奇数（如 01, 03, 05...）")
        vessel = TosRepository.get_vessel(conn, req.vessel_id)
        if not vessel:
            raise HTTPException(status_code=404, detail="所属船舶不存在")

        dup = conn.execute(
            "SELECT 1 FROM vessel_bay WHERE vessel_id = ? AND bay_no = ? AND bay_dh = ? AND bay_type = ?",
            (req.vessel_id, req.bay_no, req.bay_dh, req.bay_type),
        ).fetchone()
        if dup:
            raise HTTPException(status_code=400, detail=f"该船已存在 {req.bay_no:02d}{req.bay_dh} ({req.bay_type}) 贝位")

        rows, tiers = compute_bay_grid(req.max_row, req.min_tier, req.max_tier, req.is_contain_00)
        bay_id = str(uuid.uuid4())
        conn.execute(
            '''
            INSERT INTO vessel_bay (vessel_bay_id, vessel_id, bay_no, bay_dh, bay_type, max_tier, min_tier, is_contain_00, max_row)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (bay_id, req.vessel_id, req.bay_no, req.bay_dh, req.bay_type, req.max_tier, req.min_tier, req.is_contain_00, req.max_row),
        )

        slot_records = []
        for t in tiers:
            for r in rows:
                slot_code = f"{req.bay_no:03d}{req.bay_dh}{r}{t}"
                is_reefer = 1 if (req.bay_dh == "D" and r in req.default_reefer_rows) else 0
                slot_records.append(
                    (
                        str(uuid.uuid4()),
                        bay_id,
                        slot_code,
                        r,
                        t,
                        is_reefer,
                        "380V/50Hz 标准冷箱插座" if is_reefer else None,
                        380 if is_reefer else None,
                        "50Hz" if is_reefer else None,
                        "15kW" if is_reefer else None,
                        1,
                        1 if (req.bay_dh == "D" and t == req.max_tier) else 0,
                        1 if (req.bay_dh == "D" and t == req.max_tier) else 0,
                        1 if (req.bay_dh == "D" and t == req.max_tier) else 0,
                    )
                )

        conn.executemany(
            '''
            INSERT INTO vessel_slot (
                slot_id, bay_id, slot_code, row_no, tier_no, is_reefer,
                reefer_socket_remark, reefer_voltage, reefer_frequency, reefer_max_power,
                is_hazardous_allowed, is_oversize_allowed, is_open_top_allowed, is_flat_rack_allowed
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            slot_records,
        )

        if write_log:
            TosRepository.write_audit_log(
                conn,
                user["username"],
                user["role"],
                "CREATE_CASCADE",
                "vessel_bay",
                f"{vessel['vessel_code']}-{req.bay_no:02d}{req.bay_dh}",
                f"新增贝位并自动生成 {len(slot_records)} 个关联箱位 (vessel_slot)",
            )
        return {"vessel_bay_id": bay_id, "generated_slots": len(slot_records)}

    @staticmethod
    def update_bay_and_sync_slots(conn: sqlite3.Connection, bay_id: str, req: BayUpdateRequest, user: dict) -> Dict[str, Any]:
        bay = conn.execute("SELECT * FROM vessel_bay WHERE vessel_bay_id = ?", (bay_id,)).fetchone()
        if not bay:
            raise HTTPException(status_code=404, detail="贝位不存在")

        rows, tiers = compute_bay_grid(req.max_row, req.min_tier, req.max_tier, req.is_contain_00)
        valid_coords = {(r, t) for r in rows for t in tiers}

        existing_slots = conn.execute("SELECT slot_id, row_no, tier_no FROM vessel_slot WHERE bay_id = ?", (bay_id,)).fetchall()
        existing_coords = {(s["row_no"], s["tier_no"]): s["slot_id"] for s in existing_slots}

        to_delete = [sid for coord, sid in existing_coords.items() if coord not in valid_coords]
        if to_delete:
            conn.executemany("DELETE FROM vessel_slot WHERE slot_id = ?", [(sid,) for sid in to_delete])

        to_insert = []
        for r, t in sorted(valid_coords):
            if (r, t) not in existing_coords:
                slot_code = f"{bay['bay_no']:03d}{bay['bay_dh']}{r}{t}"
                to_insert.append((str(uuid.uuid4()), bay_id, slot_code, r, t))
        if to_insert:
            conn.executemany(
                "INSERT INTO vessel_slot (slot_id, bay_id, slot_code, row_no, tier_no) VALUES (?, ?, ?, ?, ?)",
                to_insert,
            )

        conn.execute(
            '''
            UPDATE vessel_bay
            SET bay_type = ?, max_tier = ?, min_tier = ?, is_contain_00 = ?, max_row = ?
            WHERE vessel_bay_id = ?
            ''',
            (req.bay_type, req.max_tier, req.min_tier, req.is_contain_00, req.max_row, bay_id),
        )
        TosRepository.write_audit_log(
            conn,
            user["username"],
            user["role"],
            "SYNC_CASCADE",
            "vessel_bay",
            bay_id,
            f"调整贝位结构，自动新增 {len(to_insert)} 个箱位、移除 {len(to_delete)} 个越界箱位",
        )
        return {"added_slots": len(to_insert), "removed_slots": len(to_delete)}

    @staticmethod
    def delete_bay_cascade(conn: sqlite3.Connection, bay_id: str, user: dict) -> Dict[str, Any]:
        bay = conn.execute("SELECT * FROM vessel_bay WHERE vessel_bay_id = ?", (bay_id,)).fetchone()
        if not bay:
            raise HTTPException(status_code=404, detail="贝位不存在")
        slot_cnt = conn.execute("SELECT COUNT(1) FROM vessel_slot WHERE bay_id = ?", (bay_id,)).fetchone()[0]
        conn.execute("DELETE FROM vessel_bay WHERE vessel_bay_id = ?", (bay_id,))
        TosRepository.write_audit_log(
            conn,
            user["username"],
            user["role"],
            "DELETE_CASCADE",
            "vessel_bay",
            f"{bay['bay_no']:02d}{bay['bay_dh']}",
            f"删除贝位并自动级联清理 {slot_cnt} 个关联箱位",
        )
        return {"deleted_bay_id": bay_id, "cascaded_deleted_slots": slot_cnt}

    @staticmethod
    def update_slot_rules(conn: sqlite3.Connection, slot_id: str, req: SlotUpdateRequest, user: dict) -> Dict[str, Any]:
        slot = conn.execute("SELECT * FROM vessel_slot WHERE slot_id = ?", (slot_id,)).fetchone()
        if not slot:
            raise HTTPException(status_code=404, detail="箱位不存在")
        conn.execute(
            '''
            UPDATE vessel_slot SET
                is_reefer = ?, reefer_socket_remark = ?, reefer_voltage = ?,
                reefer_frequency = ?, reefer_max_power = ?,
                is_hazardous_allowed = ?, is_oversize_allowed = ?,
                is_open_top_allowed = ?, is_flat_rack_allowed = ?
            WHERE slot_id = ?
            ''',
            (
                req.is_reefer, req.reefer_socket_remark, req.reefer_voltage,
                req.reefer_frequency, req.reefer_max_power,
                req.is_hazardous_allowed, req.is_oversize_allowed,
                req.is_open_top_allowed, req.is_flat_rack_allowed,
                slot_id,
            ),
        )
        TosRepository.write_audit_log(
            conn, user["username"], user["role"], "UPDATE", "vessel_slot", slot["slot_code"], "更新箱位冷箱供电及特种箱准入规则"
        )
        return dict(conn.execute("SELECT * FROM vessel_slot WHERE slot_id = ?", (slot_id,)).fetchone())

    @staticmethod
    def validate_stowage(conn: sqlite3.Connection, req: StowageValidateRequest) -> Dict[str, Any]:
        slot = conn.execute(
            '''
            SELECT vs.*, vb.bay_no, vb.bay_dh, v.vessel_code, v.vessel_name_zh
            FROM vessel_slot vs
            JOIN vessel_bay vb ON vs.bay_id = vb.vessel_bay_id
            JOIN vessel v ON vb.vessel_id = v.vessel_id
            WHERE vs.slot_id = ?
            ''',
            (req.slot_id,),
        ).fetchone()
        if not slot:
            raise HTTPException(status_code=404, detail="目标箱位不存在")

        iso = conn.execute(
            "SELECT * FROM c_size_type_iso_code WHERE size_type_code = ?", (req.size_type_code.upper(),)
        ).fetchone()
        if not iso:
            raise HTTPException(status_code=400, detail=f"未知 ISO 箱型代码: {req.size_type_code}")

        reasons: List[str] = []
        need_reefer = req.is_reefer_cargo or iso["ctn_type"] == "RF"
        need_ot = req.is_open_top_cargo or iso["ctn_type"] == "OT"
        need_fr = req.is_flat_rack_cargo or iso["ctn_type"] == "FR"

        if need_reefer and slot["is_reefer"] != 1:
            reasons.append(f"箱型/货物需要冷藏供电，但箱位 {slot['slot_code']} 未配备冷箱插座 (is_reefer=0)")
        if req.is_hazardous_cargo and slot["is_hazardous_allowed"] != 1:
            reasons.append(f"箱位 {slot['slot_code']} 禁止装载危险品 (is_hazardous_allowed=0)")
        if req.is_oversize_cargo and slot["is_oversize_allowed"] != 1:
            reasons.append(f"箱位 {slot['slot_code']} 禁止装载超限箱 (is_oversize_allowed=0)")
        if need_ot and slot["is_open_top_allowed"] != 1:
            reasons.append(f"开顶箱(OT)禁止配载至箱位 {slot['slot_code']} (is_open_top_allowed=0)")
        if need_fr and slot["is_flat_rack_allowed"] != 1:
            reasons.append(f"框架箱(FR)禁止配载至箱位 {slot['slot_code']} (is_flat_rack_allowed=0)")

        return {
            "allowed": len(reasons) == 0,
            "slot_code": slot["slot_code"],
            "vessel": f"{slot['vessel_code']} ({slot['vessel_name_zh']})",
            "iso_info": dict(iso),
            "reasons": reasons if reasons else ["所有安全与供电规则校验通过，允许配载"],
        }
