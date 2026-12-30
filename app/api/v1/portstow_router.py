import csv
import io
import json
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from app.core.config import BASE_DIR
from app.core.database import db_session
from app.core.security import get_current_user, require_write_permission
from app.repositories.tos_repo import TosRepository
from app.schemas.models import (
    PortStowHfSubmitRequest,
    PortStowOptimizeCompareRequest,
    PortStowResetContainersRequest,
    PortStowSavePlanRequest,
)
from app.services.optimizer_service import compare_baseline_vs_optimized
from app.services.portstow_service import PortStowService
from app.services.tos_service import now_iso

router = APIRouter(prefix="/api/v1/portstow", tags=["PortStow 智能配载工作台"])


@router.get("/bootstrap")
def bootstrap(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return PortStowService.get_bootstrap(conn)


@router.post("/containers/reset")
def reset_containers(
    req: PortStowResetContainersRequest,
    user: dict = Depends(require_write_permission),
):
    with db_session() as conn:
        return PortStowService.reset_containers(conn, req.seed, req.count, user)


@router.get("/plans")
def list_plans(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return PortStowService.list_plans(conn)


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        return PortStowService.get_plan(conn, plan_id)


@router.post("/plans/save")
def save_plan(
    req: PortStowSavePlanRequest,
    user: dict = Depends(require_write_permission),
):
    with db_session() as conn:
        return PortStowService.save_plan(conn, req, user)


@router.delete("/plans/{plan_id}")
def delete_plan(
    plan_id: str,
    user: dict = Depends(require_write_permission),
):
    with db_session() as conn:
        return PortStowService.delete_plan(conn, plan_id, user)


@router.post("/optimize/compare")
def optimize_compare(
    req: PortStowOptimizeCompareRequest,
    user: dict = Depends(get_current_user),
):
    with db_session() as conn:
        boot = PortStowService.get_bootstrap(conn)
        result = compare_baseline_vs_optimized(
            slots=boot["slots"],
            containers=boot["containers"],
            time_limit_sec=req.time_limit_sec,
            seed=req.seed,
            include_ablation=req.include_ablation,
            strategy=req.strategy,
            w_dh=req.w_dh,
            w_overstow=req.w_overstow,
            w_crane=req.w_crane,
            w_stability=req.w_stability,
        )
        bm = result["baseline"]["metrics"]
        om = result["optimized"]["metrics"]
        ab_txt = ""
        if req.include_ablation and "pure_alns" in result:
            am = result["pure_alns"]["metrics"]
            ab_txt = f" | 纯ALNS总目标 {am['objective_score']}"
        TosRepository.write_audit_log(
            conn,
            user["username"],
            user["role"],
            "OPTIMIZE_COMPARE",
            "portstow_optimizer",
            boot["vessel"]["vessel_code"],
            (
                f"执行优化对比(n={len(boot['containers'])}, t={req.time_limit_sec}s, strategy={req.strategy}, ablation={req.include_ablation}): "
                f"DH {bm['yard_dh']}->{om['yard_dh']}, "
                f"重压轻 {bm['weight_inversions']}->{om['weight_inversions']}, "
                f"倒箱 {bm['pod_overstows']}->{om['pod_overstows']}, "
                f"岸桥均衡 {bm['crane_balance_score']}->{om['crane_balance_score']}, "
                f"总目标 {bm['objective_score']}->{om['objective_score']}{ab_txt}"
            ),
        )
        return result


@router.get("/benchmark-data")
def get_benchmark_data(user: dict = Depends(get_current_user)):
    """Read-only endpoint returning exported benchmark_results.json if present."""
    path = Path(BASE_DIR) / "benchmark_results.json"
    if not path.exists():
        return {"exists": False, "source": None, "rows": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            rows = json.load(f)
        return {"exists": True, "source": "benchmark_results.json", "rows": rows}
    except Exception:
        return {"exists": False, "source": None, "rows": []}


def _calc_sus_score(answers: list) -> float:
    """Standard SUS (0-100): odd items (idx 0,2,4,6,8) -> x-1; even items (idx 1,3,5,7,9) -> 5-x; sum * 2.5."""
    if len(answers) != 10 or any(not (1 <= int(x) <= 5) for x in answers):
        raise HTTPException(status_code=422, detail="SUS 量表须为 10 道 1~5 分整数题")
    total = 0
    for idx, val in enumerate(answers):
        v = int(val)
        total += (v - 1) if (idx % 2 == 0) else (5 - v)
    return round(total * 2.5, 2)


def _calc_tlx_score(answers: list) -> float:
    """Raw NASA-TLX (0-100): mean of 6 workload dimensions (lower = lower workload)."""
    if len(answers) != 6 or any(not (0 <= int(x) <= 100) for x in answers):
        raise HTTPException(status_code=422, detail="NASA-TLX 量表须为 6 个 0~100 分维度")
    return round(sum(int(x) for x in answers) / 6.0, 2)


@router.post("/hf/submit")
def submit_hf_eval(
    req: PortStowHfSubmitRequest,
    user: dict = Depends(require_write_permission),
):
    sus_score = _calc_sus_score(req.sus_answers)
    tlx_score = _calc_tlx_score(req.tlx_answers)
    ts = now_iso()
    pcode = req.participant_code.strip()

    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO portstow_hf_eval (
                participant_code, exp_group, task_duration_sec, manual_moves,
                init_violations, final_violations, final_dh, final_obj,
                sus_answers_json, sus_score, tlx_answers_json, tlx_score,
                notes, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pcode,
                req.exp_group,
                round(float(req.task_duration_sec), 2),
                int(req.manual_moves),
                int(req.init_violations),
                int(req.final_violations),
                int(req.final_dh),
                round(float(req.final_obj), 2),
                json.dumps([int(x) for x in req.sus_answers]),
                sus_score,
                json.dumps([int(x) for x in req.tlx_answers]),
                tlx_score,
                (req.notes or "").strip(),
                user["username"],
                ts,
            ),
        )
        rec_id = cur.lastrowid
        TosRepository.write_audit_log(
            conn,
            user["username"],
            user["role"],
            "HF_EVAL_SUBMIT",
            "portstow_hf_eval",
            f"{pcode}#{rec_id}",
            (
                f"提交人因工效测评 [{pcode} / {req.exp_group}]: "
                f"耗时 {req.task_duration_sec:.1f}s, 调箱 {req.manual_moves} 次, "
                f"冲突 {req.init_violations}->{req.final_violations}, "
                f"SUS={sus_score}, NASA-TLX={tlx_score}"
            ),
        )
    return {
        "id": rec_id,
        "participant_code": pcode,
        "exp_group": req.exp_group,
        "sus_score": sus_score,
        "tlx_score": tlx_score,
        "created_at": ts,
    }


@router.get("/hf/records")
def list_hf_records(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM portstow_hf_eval ORDER BY id DESC LIMIT 200"
        ).fetchall()

    records = []
    for r in rows:
        item = dict(r)
        item["sus_answers"] = json.loads(item.pop("sus_answers_json") or "[]")
        item["tlx_answers"] = json.loads(item.pop("tlx_answers_json") or "[]")
        records.append(item)

    def _agg(group_key: str) -> dict:
        grp = [x for x in records if x["exp_group"] == group_key]
        n = len(grp)
        if n == 0:
            return {
                "n": 0,
                "avg_duration_sec": None,
                "avg_manual_moves": None,
                "avg_final_violations": None,
                "avg_sus_score": None,
                "avg_tlx_score": None,
            }
        return {
            "n": n,
            "avg_duration_sec": round(sum(x["task_duration_sec"] for x in grp) / n, 2),
            "avg_manual_moves": round(sum(x["manual_moves"] for x in grp) / n, 2),
            "avg_final_violations": round(sum(x["final_violations"] for x in grp) / n, 2),
            "avg_sus_score": round(sum(x["sus_score"] for x in grp) / n, 2),
            "avg_tlx_score": round(sum(x["tlx_score"] for x in grp) / n, 2),
        }

    return {
        "total": len(records),
        "summary": {
            "A_manual": _agg("A_manual"),
            "B_ai_assisted": _agg("B_ai_assisted"),
        },
        "records": records,
    }


@router.get("/hf/export")
def export_hf_csv(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM portstow_hf_eval ORDER BY id ASC").fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id", "participant_code", "exp_group", "task_duration_sec", "manual_moves",
        "init_violations", "final_violations", "final_dh", "final_obj",
        "sus_q1", "sus_q2", "sus_q3", "sus_q4", "sus_q5",
        "sus_q6", "sus_q7", "sus_q8", "sus_q9", "sus_q10", "sus_score",
        "tlx_mental", "tlx_physical", "tlx_temporal", "tlx_performance",
        "tlx_effort", "tlx_frustration", "tlx_score",
        "notes", "created_by", "created_at",
    ])
    for r in rows:
        sus = json.loads(r["sus_answers_json"] or "[]")
        tlx = json.loads(r["tlx_answers_json"] or "[]")
        sus_pad = (sus + [""] * 10)[:10]
        tlx_pad = (tlx + [""] * 6)[:6]
        writer.writerow([
            r["id"], r["participant_code"], r["exp_group"], r["task_duration_sec"],
            r["manual_moves"], r["init_violations"], r["final_violations"],
            r["final_dh"], r["final_obj"],
            *sus_pad, r["sus_score"],
            *tlx_pad, r["tlx_score"],
            r["notes"] or "", r["created_by"], r["created_at"],
        ])

    csv_bytes = buf.getvalue().encode("utf-8-sig")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="portstow_hf_eval.csv"'},
    )
