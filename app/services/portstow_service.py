import json
import random
import uuid
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from app.repositories.tos_repo import TosRepository
from app.services.tos_service import now_iso

DEMO_VESSEL_ID = "v-portstow-40ft-1068"
DEMO_VESSEL_CODE = "BP40-1068"
DEFAULT_VOYAGE = "MV20261127"

FULL_DECK_TIERS = [82, 84, 86, 88]
BAY_SPECS = [
    {"bay": 1, "iso": "002", "bay_no_20": 1, "maxCols": 5, "holdTiers": [10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 2, "iso": "006", "bay_no_20": 5, "maxCols": 11, "holdTiers": [8, 10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 3, "iso": "010", "bay_no_20": 9, "maxCols": 15, "holdTiers": [4, 6, 8, 10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 4, "iso": "014", "bay_no_20": 13, "maxCols": 18, "holdTiers": [2, 4, 6, 8, 10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 5, "iso": "018", "bay_no_20": 17, "maxCols": 20, "holdTiers": [2, 4, 6, 8, 10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 6, "iso": "022", "bay_no_20": 21, "maxCols": 20, "holdTiers": [2, 4, 6, 8, 10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 7, "iso": "026", "bay_no_20": 25, "maxCols": 18, "holdTiers": [2, 4, 6, 8, 10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 8, "iso": "030", "bay_no_20": 29, "maxCols": 15, "holdTiers": [4, 6, 8, 10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 9, "iso": "034", "bay_no_20": 33, "maxCols": 11, "holdTiers": [8, 10, 12], "deckTiers": FULL_DECK_TIERS},
    {"bay": 10, "iso": "038", "bay_no_20": 37, "maxCols": 5, "holdTiers": [10, 12], "deckTiers": FULL_DECK_TIERS},
]

POD_LIST = ["SGP", "RTM", "HAM", "LAX"]
POD_TO_UNLOCODE = {"SGP": "SGSIN", "RTM": "NLRTM", "HAM": "DEHAM", "LAX": "USLAX"}
DG_CLASSES = ["3", "6.1", "8", "9"]
WEIGHT_BANDS = [(4.0, 9.0), (9.0, 14.0), (14.0, 19.0), (19.0, 24.0), (24.0, 29.5)]
YARD_BLOCKS = ["Q1A", "Q2A", "Q3A"]
YARD_BAY_ISOS = ["002", "006", "010", "014", "018", "022"]
YARD_ROWS = 6
YARD_TIERS = 5

_ISO_LETTER_MAP = {
    "A": 10, "B": 12, "C": 13, "D": 14, "E": 15, "F": 16, "G": 17, "H": 18, "I": 19,
    "J": 20, "K": 21, "L": 23, "M": 24, "N": 25, "O": 26, "P": 27, "Q": 28, "R": 29,
    "S": 30, "T": 31, "U": 32, "V": 34, "W": 35, "X": 36, "Y": 37, "Z": 38,
}


def iso6346_check_digit(prefix: str, digits: str) -> str:
    code = prefix + digits
    total = 0
    for idx, ch in enumerate(code):
        val = int(ch) if ch.isdigit() else _ISO_LETTER_MAP[ch]
        total += val * (2 ** idx)
    rem = total % 11
    return "0" if rem == 10 else str(rem)


def bay_cols_visual(max_cols: int) -> List[int]:
    has_zero = (max_cols % 2 == 1)
    pairs = max_cols // 2
    cols = [k * 2 for k in range(pairs, 0, -1)]
    if has_zero:
        cols.append(0)
    cols.extend(k * 2 - 1 for k in range(1, pairs + 1))
    return cols


def tier_cols_of(spec: Dict[str, Any], zone: str, tier: int) -> List[int]:
    full = bay_cols_visual(spec["maxCols"])
    if zone == "D":
        return full if tier in spec["deckTiers"] else []
    if tier not in spec["holdTiers"]:
        return []
    idx = spec["holdTiers"].index(tier)
    inset = (len(spec["holdTiers"]) - 1) - idx
    return full[inset : len(full) - inset]


def cols_center_out(cols: List[int]) -> List[int]:
    out: List[int] = []
    if 0 in cols:
        out.append(0)
    max_r = max(cols) if cols else 0
    for r in range(1, max_r + 1):
        if r in cols:
            out.append(r)
    return out


def generate_containers(seed: int = 20261127, count: int = 600) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    containers: List[Dict[str, Any]] = []
    used_ids = set()
    per_band = max(1, count // len(WEIGHT_BANDS))

    for lo, hi in WEIGHT_BANDS:
        for _ in range(per_band):
            while True:
                n6 = str(100000 + int(rng.random() * 899999))
                cid = f"CSQU{n6}{iso6346_check_digit('CSQU', n6)}"
                if cid not in used_ids:
                    used_ids.add(cid)
                    break
            w = round(lo + rng.random() * (hi - lo) - 0.001, 3)
            w = max(2.0, min(29.99, w))
            pod = POD_LIST[int(rng.random() * len(POD_LIST))]
            r_type = rng.random()
            ctype = "RF" if r_type < 0.10 else ("DG" if r_type < 0.17 else "GP")
            dg_class = DG_CLASSES[int(rng.random() * len(DG_CLASSES))] if ctype == "DG" else None
            containers.append({
                "id": cid,
                "w": w,
                "size": 40,
                "pod": pod,
                "type": ctype,
                "dgClass": dg_class,
                "yardPos": "",
                "level": None,
            })

    # Assign 10-char yard positions (heavy at bottom per stack)
    stacks: List[Dict[str, Any]] = []
    for blk in YARD_BLOCKS:
        for bay_iso in YARD_BAY_ISOS:
            for row in range(1, YARD_ROWS + 1):
                stacks.append({"block": blk, "bay": bay_iso, "row": row, "items": []})

    targets = [
        4 if (idx % 5 == 0) else (5 if (idx % 11 == 0) else 2 + ((idx * 7 + 3) % 3))
        for idx in range(len(stacks))
    ]
    indices = list(range(len(containers)))
    rng.shuffle(indices)

    ptr = 0
    for s_idx, st in enumerate(stacks):
        if ptr >= len(indices):
            break
        h = min(targets[s_idx], len(indices) - ptr)
        for _ in range(h):
            st["items"].append(containers[indices[ptr]])
            ptr += 1

    extra_blocks = ["Q3B", "Q4A", "Q4B"]
    extra_idx = 0
    while ptr < len(indices):
        placed = False
        for st in stacks:
            if ptr >= len(indices):
                break
            if len(st["items"]) < YARD_TIERS:
                st["items"].append(containers[indices[ptr]])
                ptr += 1
                placed = True
        if not placed:
            nb = extra_blocks[extra_idx] if extra_idx < len(extra_blocks) else f"Q{5 + extra_idx}A"
            extra_idx += 1
            for bay_iso in YARD_BAY_ISOS:
                for row in range(1, YARD_ROWS + 1):
                    stacks.append({"block": nb, "bay": bay_iso, "row": row, "items": []})

    for st in stacks:
        if not st["items"]:
            continue
        st["items"].sort(key=lambda c: c["w"], reverse=True)
        for ti, c in enumerate(st["items"]):
            c["yardPos"] = f"{st['block']}{st['bay']}{st['row']:02d}{ti + 1:02d}"

    # Assign initial 1-5 weight levels (equal quantile)
    sorted_by_w = sorted(containers, key=lambda c: c["w"])
    n = len(sorted_by_w)
    for idx, c in enumerate(sorted_by_w):
        c["level"] = min(5, (idx * 5) // n + 1)

    return containers


def ensure_portstow_seed(conn) -> None:
    """Idempotently seed the 40ft 10-bay 1,068-slot vessel and 600 containers."""
    vessel = conn.execute(
        "SELECT vessel_id FROM vessel WHERE vessel_id = ? OR vessel_code = ?",
        (DEMO_VESSEL_ID, DEMO_VESSEL_CODE),
    ).fetchone()

    if not vessel:
        op_row = conn.execute("SELECT operator_code FROM c_line_operator LIMIT 1").fetchone()
        owner_row = conn.execute("SELECT owner_code FROM c_vessel_owner LIMIT 1").fetchone()
        op_code = op_row["operator_code"] if op_row else "COSU"
        owner_code = owner_row["owner_code"] if owner_row else "1043944"
        ts = now_iso()
        conn.execute(
            """
            INSERT INTO vessel (
                vessel_id, vessel_code, vessel_name_zh, vessel_name_en, imo_no, call_sign,
                flag_code, vessel_type, line_operator_code, owner_code,
                vessel_length, vessel_width, moulded_depth, max_draft,
                gross_tonnage, net_tonnage, deadweight_tonnage,
                max_capacity_teu, reefer_capacity, source_type, remark,
                created_at, created_by, updated_at, updated_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                DEMO_VESSEL_ID, DEMO_VESSEL_CODE, "港智配载40尺示范船", "MV PORTSTOW 40FT",
                "IMO9981068", "BP40DEMO", "CN", "FCS", op_code, owner_code,
                "295.00", "48.20", "24.80", "14.50",
                "96000.00", "51000.00", "105000.00",
                2136, 360, "MANUAL",
                "PortStow 40ft 标准10贝1068槽位对称倒梯形示范船（ISO 002-038）",
                ts, "system", ts, "system",
            ),
        )
        vessel_id = DEMO_VESSEL_ID
    else:
        vessel_id = vessel["vessel_id"]

    bay_cnt = conn.execute(
        "SELECT COUNT(1) AS cnt FROM vessel_bay WHERE vessel_id = ?", (vessel_id,)
    ).fetchone()["cnt"]
    if bay_cnt == 0:
        for spec in BAY_SPECS:
            max_cols = spec["maxCols"]
            is_00 = 1 if (max_cols % 2 == 1) else 0
            max_row_num = max(bay_cols_visual(max_cols))
            max_row_str = f"{max_row_num:02d}"

            for zone, tiers in (("D", spec["deckTiers"]), ("H", spec["holdTiers"])):
                bay_id = f"vb-bp40-{spec['iso']}-{zone}"
                conn.execute(
                    """
                    INSERT INTO vessel_bay (
                        vessel_bay_id, vessel_id, bay_no, bay_dh, bay_type,
                        max_tier, min_tier, is_contain_00, max_row
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bay_id,
                        vessel_id,
                        spec["bay_no_20"],
                        zone,
                        "front",
                        f"{max(tiers):02d}",
                        f"{min(tiers):02d}",
                        is_00,
                        max_row_str,
                    ),
                )
                slot_rows = []
                for tier in tiers:
                    h_tier_idx = spec["holdTiers"].index(tier) if zone == "H" else -1
                    cols = cols_center_out(tier_cols_of(spec, zone, tier))
                    for row in cols:
                        slot_code = f"{spec['iso']}{zone}{row:02d}{tier:02d}"
                        slot_id = f"vs-bp40-{slot_code}"
                        has_reefer = 1 if (
                            (zone == "D" and tier in (82, 84))
                            or (zone == "H" and 0 <= h_tier_idx <= 1 and row <= 8)
                        ) else 0
                        slot_rows.append((
                            slot_id, bay_id, slot_code, f"{row:02d}", f"{tier:02d}",
                            has_reefer, 1, 0, 0, 0,
                        ))
                conn.executemany(
                    """
                    INSERT INTO vessel_slot (
                        slot_id, bay_id, slot_code, row_no, tier_no,
                        is_reefer, is_hazardous_allowed, is_oversize_allowed,
                        is_open_top_allowed, is_flat_rack_allowed
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    slot_rows,
                )

    ctn_cnt = conn.execute(
        "SELECT COUNT(1) AS cnt FROM portstow_container WHERE vessel_id = ?", (vessel_id,)
    ).fetchone()["cnt"]
    if ctn_cnt == 0:
        _insert_containers(conn, vessel_id, generate_containers(seed=20261127, count=600))


def _insert_containers(conn, vessel_id: str, containers: List[Dict[str, Any]]) -> None:
    conn.executemany(
        """
        INSERT INTO portstow_container (
            container_no, vessel_id, weight_t, size_ft, pod, cargo_type, dg_class, yard_pos, weight_level
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                c["id"], vessel_id, c["w"], 40, c["pod"], c["type"],
                c.get("dgClass"), c["yardPos"], c.get("level"),
            )
            for c in containers
        ],
    )


class PortStowService:
    @staticmethod
    def get_vessel_id(conn) -> str:
        row = conn.execute(
            "SELECT vessel_id FROM vessel WHERE vessel_id = ? OR vessel_code = ?",
            (DEMO_VESSEL_ID, DEMO_VESSEL_CODE),
        ).fetchone()
        if not row:
            ensure_portstow_seed(conn)
            return DEMO_VESSEL_ID
        return row["vessel_id"]

    @staticmethod
    def get_bootstrap(conn) -> Dict[str, Any]:
        vessel_id = PortStowService.get_vessel_id(conn)
        vessel = dict(
            conn.execute(
                "SELECT vessel_id, vessel_code, vessel_name_zh, vessel_name_en, max_capacity_teu, reefer_capacity FROM vessel WHERE vessel_id = ?",
                (vessel_id,),
            ).fetchone()
        )

        # Read slots directly from vessel_slot JOIN vessel_bay
        slot_rows = conn.execute(
            """
            SELECT s.slot_id, s.slot_code, s.row_no, s.tier_no, s.is_reefer,
                   b.bay_no, b.bay_dh
            FROM vessel_slot s
            JOIN vessel_bay b ON s.bay_id = b.vessel_bay_id
            WHERE b.vessel_id = ?
            ORDER BY b.bay_no ASC, CASE b.bay_dh WHEN 'D' THEN 0 ELSE 1 END, CAST(s.tier_no AS INTEGER) ASC, CAST(s.row_no AS INTEGER) ASC
            """,
            (vessel_id,),
        ).fetchall()

        slots = []
        for r in slot_rows:
            bay_idx = (int(r["bay_no"]) + 3) // 4
            zone = r["bay_dh"]
            row_num = int(r["row_no"])
            tier_num = int(r["tier_no"])
            region = "船头" if bay_idx <= 3 else ("船尾" if bay_idx >= 8 else "船中")
            slots.append({
                "slot_id": r["slot_id"],
                "code": r["slot_code"],
                "bay": bay_idx,
                "zone": zone,
                "row": row_num,
                "tier": tier_num,
                "region": region,
                "size": 40,
                "hasReeferPlug": bool(r["is_reefer"]),
                "isLocked": False,
                "target": None,
                "boxId": None,
            })

        ctn_rows = conn.execute(
            """
            SELECT container_no, weight_t, size_ft, pod, cargo_type, dg_class, yard_pos, weight_level
            FROM portstow_container
            WHERE vessel_id = ?
            ORDER BY rowid ASC
            """,
            (vessel_id,),
        ).fetchall()
        containers = [
            {
                "id": r["container_no"],
                "w": float(r["weight_t"]),
                "size": int(r["size_ft"]),
                "pod": r["pod"],
                "type": r["cargo_type"],
                "dgClass": r["dg_class"],
                "yardPos": r["yard_pos"],
                "level": r["weight_level"],
            }
            for r in ctn_rows
        ]

        plans = PortStowService.list_plans(conn)
        latest_plan = None
        if plans:
            latest_plan = PortStowService.get_plan(conn, plans[0]["plan_id"])

        return {
            "vessel": vessel,
            "voyage": DEFAULT_VOYAGE,
            "slot_count": len(slots),
            "container_count": len(containers),
            "slots": slots,
            "containers": containers,
            "latest_plan": latest_plan,
            "plans": plans,
        }

    @staticmethod
    def list_plans(conn) -> List[Dict[str, Any]]:
        vessel_id = PortStowService.get_vessel_id(conn)
        rows = conn.execute(
            """
            SELECT plan_id, plan_name, algorithm, voyage, loaded_count, metrics_json, created_at, created_by
            FROM portstow_plan_snapshot
            WHERE vessel_id = ?
            ORDER BY created_at DESC, rowid DESC
            LIMIT 50
            """,
            (vessel_id,),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["metrics"] = json.loads(item.pop("metrics_json") or "{}")
            out.append(item)
        return out

    @staticmethod
    def get_plan(conn, plan_id: str) -> Dict[str, Any]:
        row = conn.execute(
            "SELECT * FROM portstow_plan_snapshot WHERE plan_id = ?", (plan_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="未找到指定的配载方案")
        return {
            "plan_id": row["plan_id"],
            "vessel_id": row["vessel_id"],
            "plan_name": row["plan_name"],
            "algorithm": row["algorithm"],
            "voyage": row["voyage"],
            "loaded_count": row["loaded_count"],
            "zone": json.loads(row["zone_json"] or "{}"),
            "planCfg": json.loads(row["plan_cfg_json"] or "{}"),
            "slotAssign": json.loads(row["slot_assign_json"] or "[]"),
            "metrics": json.loads(row["metrics_json"] or "{}"),
            "created_at": row["created_at"],
            "created_by": row["created_by"],
        }

    @staticmethod
    def save_plan(conn, req, user: Dict[str, Any]) -> Dict[str, Any]:
        vessel_id = PortStowService.get_vessel_id(conn)
        plan_id = f"ps-{uuid.uuid4().hex[:10]}"
        ts = now_iso()

        # Map slot_code -> slot_id from vessel_slot
        slot_rows = conn.execute(
            """
            SELECT s.slot_id, s.slot_code
            FROM vessel_slot s
            JOIN vessel_bay b ON s.bay_id = b.vessel_bay_id
            WHERE b.vessel_id = ?
            """,
            (vessel_id,),
        ).fetchall()
        code_to_slot_id = {r["slot_code"]: r["slot_id"] for r in slot_rows}

        # Map container_no -> container attributes
        ctn_rows = conn.execute(
            "SELECT container_no, weight_t, pod, cargo_type FROM portstow_container WHERE vessel_id = ?",
            (vessel_id,),
        ).fetchall()
        ctn_map = {r["container_no"]: dict(r) for r in ctn_rows}

        loaded_items = [item for item in req.slotAssign if len(item) >= 2 and item[1]]
        loaded_count = len(loaded_items)

        conn.execute(
            """
            INSERT INTO portstow_plan_snapshot (
                plan_id, vessel_id, plan_name, algorithm, voyage, loaded_count,
                zone_json, plan_cfg_json, slot_assign_json, metrics_json,
                created_at, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan_id,
                vessel_id,
                req.plan_name.strip() or f"配载方案 {ts}",
                req.algorithm,
                req.voyage or DEFAULT_VOYAGE,
                loaded_count,
                json.dumps(req.zone or {}, ensure_ascii=False),
                json.dumps(req.planCfg or {}, ensure_ascii=False),
                json.dumps(req.slotAssign or [], ensure_ascii=False),
                json.dumps(req.metrics or {}, ensure_ascii=False),
                ts,
                user["username"],
            ),
        )

        # Sync active stowage assignments into TOS standard stowage_plan table
        conn.execute("DELETE FROM stowage_plan WHERE vessel_id = ?", (vessel_id,))
        stow_rows = []
        seen_slots = set()
        for item in loaded_items:
            slot_code = item[0]
            box_id = item[1]
            slot_id = code_to_slot_id.get(slot_code)
            if not slot_id or slot_id in seen_slots:
                continue
            seen_slots.add(slot_id)
            c = ctn_map.get(box_id, {})
            ctype = c.get("cargo_type", "GP")
            size_type = "42R1" if ctype == "RF" else "42G1"
            pod = POD_TO_UNLOCODE.get(c.get("pod", "SGP"), "SGSIN")
            stow_rows.append((
                f"sp-{uuid.uuid4().hex[:12]}",
                vessel_id,
                slot_id,
                box_id,
                size_type,
                float(c.get("weight_t", 15.0)),
                pod,
                ctype if ctype in ("GP", "RF", "DG") else "GP",
                ts,
                user["username"],
            ))
        if stow_rows:
            conn.executemany(
                """
                INSERT INTO stowage_plan (
                    plan_id, vessel_id, slot_id, container_no, size_type_code,
                    gross_weight_t, pod_code, cargo_type, updated_at, updated_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                stow_rows,
            )

        TosRepository.write_audit_log(
            conn,
            user["username"],
            user["role"],
            "SAVE_PLAN",
            "portstow_plan_snapshot",
            plan_id,
            f"保存配载方案「{req.plan_name}」({req.algorithm})，在船 {loaded_count} 箱，已同步至 stowage_plan",
        )
        return {
            "plan_id": plan_id,
            "plan_name": req.plan_name,
            "loaded_count": loaded_count,
            "synced_stowage_rows": len(stow_rows),
            "created_at": ts,
            "created_by": user["username"],
        }

    @staticmethod
    def delete_plan(conn, plan_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
        row = conn.execute(
            "SELECT plan_name FROM portstow_plan_snapshot WHERE plan_id = ?", (plan_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="配载方案不存在")
        conn.execute("DELETE FROM portstow_plan_snapshot WHERE plan_id = ?", (plan_id,))
        TosRepository.write_audit_log(
            conn,
            user["username"],
            user["role"],
            "DELETE_PLAN",
            "portstow_plan_snapshot",
            plan_id,
            f"删除配载方案「{row['plan_name']}」",
        )
        return {"deleted": True, "plan_id": plan_id}

    @staticmethod
    def reset_containers(conn, seed: int, count: int, user: Dict[str, Any]) -> Dict[str, Any]:
        vessel_id = PortStowService.get_vessel_id(conn)
        containers = generate_containers(seed=seed, count=count)
        conn.execute("DELETE FROM portstow_container WHERE vessel_id = ?", (vessel_id,))
        conn.execute("DELETE FROM stowage_plan WHERE vessel_id = ?", (vessel_id,))
        _insert_containers(conn, vessel_id, containers)
        TosRepository.write_audit_log(
            conn,
            user["username"],
            user["role"],
            "RESET_CONTAINERS",
            "portstow_container",
            vessel_id,
            f"重置 40ft 箱单（seed={seed}, count={len(containers)}）并清空当前在船配载",
        )
        return {"seed": seed, "count": len(containers), "containers": containers}
