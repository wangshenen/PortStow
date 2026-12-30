import sqlite3
from typing import Any, Dict, List, Optional


class TosRepository:
    @staticmethod
    def write_audit_log(
        conn: sqlite3.Connection,
        username: str,
        role: str,
        action: str,
        target_table: str,
        record_key: str,
        detail: str,
    ):
        conn.execute(
            '''
            INSERT INTO sys_audit_log (username, role, action, target_table, record_key, detail)
            VALUES (?, ?, ?, ?, ?, ?)
            ''',
            (username, role, action, target_table, record_key, detail),
        )

    @staticmethod
    def list_vessels(conn: sqlite3.Connection, keyword: Optional[str] = None, vessel_type: Optional[str] = None) -> List[Dict[str, Any]]:
        sql = '''
            SELECT
                v.*,
                lo.operator_name_zh,
                lo.operator_name_en,
                vo.owner_name_zh,
                ci.country_name_zh AS flag_name_zh,
                (SELECT COUNT(1) FROM vessel_bay vb WHERE vb.vessel_id = v.vessel_id) AS bay_count,
                (SELECT COUNT(1) FROM vessel_slot vs
                 JOIN vessel_bay vb ON vs.bay_id = vb.vessel_bay_id
                 WHERE vb.vessel_id = v.vessel_id) AS slot_count,
                (SELECT COUNT(1) FROM vessel_slot vs
                 JOIN vessel_bay vb ON vs.bay_id = vb.vessel_bay_id
                 WHERE vb.vessel_id = v.vessel_id AND vs.is_reefer = 1) AS reefer_slot_count
            FROM vessel v
            LEFT JOIN c_line_operator lo ON v.line_operator_code = lo.operator_code
            LEFT JOIN c_vessel_owner vo ON v.owner_code = vo.owner_code
            LEFT JOIN c_country_iso ci ON v.flag_code = ci.code_alpha2
            WHERE 1=1
        '''
        params: List[Any] = []
        if keyword:
            sql += " AND (v.vessel_code LIKE ? OR v.vessel_name_zh LIKE ? OR v.vessel_name_en LIKE ? OR v.imo_no LIKE ?)"
            like_kw = f"%{keyword}%"
            params.extend([like_kw, like_kw, like_kw, like_kw])
        if vessel_type:
            sql += " AND v.vessel_type = ?"
            params.append(vessel_type)
        sql += " ORDER BY v.updated_at DESC"
        return [dict(r) for r in conn.execute(sql, params).fetchall()]

    @staticmethod
    def get_vessel(conn: sqlite3.Connection, vessel_id: str) -> Optional[Dict[str, Any]]:
        row = conn.execute("SELECT * FROM vessel WHERE vessel_id = ?", (vessel_id,)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def list_bays_by_vessel(conn: sqlite3.Connection, vessel_id: str) -> List[Dict[str, Any]]:
        rows = conn.execute(
            '''
            SELECT
                vb.*,
                (SELECT COUNT(1) FROM vessel_slot vs WHERE vs.bay_id = vb.vessel_bay_id) AS slot_count,
                (SELECT COUNT(1) FROM vessel_slot vs WHERE vs.bay_id = vb.vessel_bay_id AND vs.is_reefer = 1) AS reefer_count
            FROM vessel_bay vb
            WHERE vb.vessel_id = ?
            ORDER BY vb.bay_no ASC, vb.bay_dh ASC
            ''',
            (vessel_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def list_slots_by_bay(conn: sqlite3.Connection, bay_id: str) -> List[Dict[str, Any]]:
        rows = conn.execute(
            '''
            SELECT * FROM vessel_slot
            WHERE bay_id = ?
            ORDER BY CAST(tier_no AS INTEGER) DESC, CAST(row_no AS INTEGER) ASC
            ''',
            (bay_id,),
        ).fetchall()
        return [dict(r) for r in rows]
