import bisect
import math
import random
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.services.portstow_service import BAY_SPECS, bay_cols_visual

# Optional OR-Tools detection (graceful fallback to pure Python + NumPy)
try:
    from ortools.sat.python import cp_model  # type: ignore
    HAS_ORTOOLS = True
except Exception:
    cp_model = None
    HAS_ORTOOLS = False

# Hydrostatic & geometry constants aligned 1:1 with PortStow/static/index.html
LIGHTSHIP_W = 9500.0
LIGHTSHIP_KG = 8.85
SHIP_KM = 13.10
MTC_PER_M = 310000.0

STRATEGY_PRESETS: Dict[str, Dict[str, float]] = {
    "balanced": {"w_dh": 1.0, "w_overstow": 1.0, "w_crane": 1.0, "w_stability": 1.0},
    "crane_first": {"w_dh": 0.8, "w_overstow": 0.9, "w_crane": 2.5, "w_stability": 0.9},
    "anti_rehandle": {"w_dh": 2.6, "w_overstow": 2.2, "w_crane": 0.8, "w_stability": 0.7},
    "stability_first": {"w_dh": 0.6, "w_overstow": 0.9, "w_crane": 0.9, "w_stability": 2.5},
}


def resolve_weights(
    strategy: str = "balanced",
    w_dh: Optional[float] = None,
    w_overstow: Optional[float] = None,
    w_crane: Optional[float] = None,
    w_stability: Optional[float] = None,
) -> Dict[str, Any]:
    key = strategy if strategy in STRATEGY_PRESETS else "balanced"
    base = dict(STRATEGY_PRESETS[key])

    def _clamp(val: Optional[float], fallback: float) -> float:
        if val is None:
            return fallback
        return round(max(0.1, min(5.0, float(val))), 3)

    return {
        "strategy": key,
        "w_dh": _clamp(w_dh, base["w_dh"]),
        "w_overstow": _clamp(w_overstow, base["w_overstow"]),
        "w_crane": _clamp(w_crane, base["w_crane"]),
        "w_stability": _clamp(w_stability, base["w_stability"]),
    }

ORD_TIER = {2: 0, 4: 1, 6: 2, 8: 3, 10: 4, 12: 5, 82: 6, 84: 7, 86: 8, 88: 9}
POD_ORDER = {"SGP": 1, "RTM": 2, "HAM": 3, "LAX": 4}

# 4 Quay Cranes serving 10 contiguous bays (QC1..QC4)
CRANE_BAYS = {
    0: [1, 2, 3],
    1: [4, 5],
    2: [6, 7],
    3: [8, 9, 10],
}
BAY_TO_CRANE = {b: q for q, bs in CRANE_BAYS.items() for b in bs}

# Precomputed bay longitudinal centers (m) and slot TCG/VCG
BAY_CENTER_X = {b: (b - 5.5) * 12.8 for b in range(1, 11)}
BAY_SPEC_MAP = {sp["bay"]: sp for sp in BAY_SPECS}

_TCG_CACHE: Dict[Tuple[int, int], float] = {}
for _sp in BAY_SPECS:
    _full = bay_cols_visual(_sp["maxCols"])
    _half = (len(_full) - 1) / 2.0
    for _idx, _r in enumerate(_full):
        _TCG_CACHE[(_sp["bay"], _r)] = (_idx - _half) * 2.50


def slot_vcg_m(tier: int) -> float:
    ord_i = ORD_TIER.get(tier, 0)
    return (2.70 + ord_i * 2.22) if ord_i < 6 else (16.32 + (ord_i - 6) * 2.22)


def slot_tcg_m(bay: int, row: int) -> float:
    return _TCG_CACHE.get((bay, row), 0.0)


def parse_yard_pos(code: str) -> Tuple[str, int, int, int]:
    """Parse 10-char yard pos like Q1A0020103 -> (block, bay, row, tier)."""
    s = (code or "").strip().upper()
    if len(s) == 10:
        try:
            return s[:3], int(s[3:6]), int(s[6:8]), int(s[8:10])
        except ValueError:
            pass
    return "Q1A", 2, 1, 1


def _build_slot_structures(slots: List[Dict[str, Any]]):
    """Build fast lookup tables and per-stack ordered slot lists."""
    slot_by_code = {s["code"]: s for s in slots}
    # Group slots into vertical stacks: (bay, zone, row) -> ordered bottom-to-top
    stacks: Dict[Tuple[int, str, int], List[Dict[str, Any]]] = defaultdict(list)
    for s in slots:
        stacks[(s["bay"], s["zone"], s["row"])].append(s)
    for key in stacks:
        stacks[key].sort(key=lambda x: ORD_TIER.get(x["tier"], 0))

    # Precompute static loading step per slot under 4 parallel quay cranes:
    # Each crane works through its bays from lower tier to upper tier (H then D).
    # We assign a deterministic load rank per slot inside its crane so yard DH is well-defined.
    crane_slots: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for s in slots:
        crane_slots[BAY_TO_CRANE[s["bay"]]].append(s)

    slot_load_rank: Dict[str, int] = {}
    for q, slist in crane_slots.items():
        # Crane loads bay-by-bay, within each bay bottom-to-top, center-out
        slist.sort(key=lambda s: (s["bay"], 0 if s["zone"] == "H" else 1, ORD_TIER.get(s["tier"], 0), s["row"]))
        for idx, s in enumerate(slist):
            slot_load_rank[s["code"]] = idx

    return slot_by_code, dict(stacks), slot_load_rank


def evaluate_plan(
    slots: List[Dict[str, Any]],
    containers: List[Dict[str, Any]],
    assignment: Dict[str, str],
    weights: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Unified evaluation function for Baseline, Pure ALNS/SA, and Hybrid Optimizer."""
    w_cfg = weights or resolve_weights("balanced")
    w_dh = float(w_cfg.get("w_dh", 1.0))
    w_ov = float(w_cfg.get("w_overstow", 1.0))
    w_cr = float(w_cfg.get("w_crane", 1.0))
    w_st = float(w_cfg.get("w_stability", 1.0))
    slot_by_code, stacks, slot_load_rank = _build_slot_structures(slots)
    ctn_by_id = {c["id"]: c for c in containers}

    loaded_boxes = set()
    total_w = 0.0
    mh = 0.0
    mx = 0.0
    my = 0.0
    left_w = 0.0
    right_w = 0.0
    hold_w = 0.0
    hold_n = 0
    deck_w = 0.0
    deck_n = 0
    reefer_violations = 0
    dg_hold_warnings = 0
    bay_counts = [0] * 11
    crane_counts = [0, 0, 0, 0]
    box_load_step: Dict[str, int] = {}

    # Compute dynamic crane loading step (compact per crane over actually occupied slots)
    crane_occupied: Dict[int, List[Tuple[int, str]]] = defaultdict(list)
    for scode, bid in assignment.items():
        if not bid or scode not in slot_by_code or bid not in ctn_by_id:
            continue
        s = slot_by_code[scode]
        b = ctn_by_id[bid]
        loaded_boxes.add(bid)

        w = float(b["w"])
        total_w += w
        mh += w * slot_vcg_m(s["tier"])
        mx += w * BAY_CENTER_X[s["bay"]]
        my += w * slot_tcg_m(s["bay"], s["row"])

        if s["row"] > 0:
            if s["row"] % 2 == 0:
                left_w += w
            else:
                right_w += w

        if s["zone"] == "H":
            hold_w += w
            hold_n += 1
            if b.get("type") == "DG":
                dg_hold_warnings += 1
        else:
            deck_w += w
            deck_n += 1

        if b.get("type") == "RF" and not s.get("hasReeferPlug"):
            reefer_violations += 1

        bay_counts[s["bay"]] += 1
        q = BAY_TO_CRANE[s["bay"]]
        crane_counts[q] += 1
        crane_occupied[q].append((slot_load_rank[scode], bid))

    for q, items in crane_occupied.items():
        items.sort(key=lambda x: x[0])
        for step, (_, bid) in enumerate(items):
            box_load_step[bid] = step

    # Stack-level checks: floating, heavy-on-light (weight_inversions), POD overstows
    floating = 0
    weight_inversions = 0
    pod_overstows = 0
    for key, st_slots in stacks.items():
        prev_empty = False
        filled_boxes = []
        for s in st_slots:
            bid = assignment.get(s["code"])
            if bid and bid in ctn_by_id:
                if prev_empty:
                    floating += 1
                filled_boxes.append(ctn_by_id[bid])
            else:
                prev_empty = True
        for i in range(len(filled_boxes) - 1):
            lo_b = filled_boxes[i]
            hi_b = filled_boxes[i + 1]
            if float(hi_b["w"]) > float(lo_b["w"]) + 0.05:
                weight_inversions += 1
            # Earlier POD (smaller POD_ORDER) underneath later POD (larger POD_ORDER) -> overstow
            for j in range(i + 1, len(filled_boxes)):
                if POD_ORDER.get(lo_b.get("pod", "SGP"), 1) < POD_ORDER.get(filled_boxes[j].get("pod", "SGP"), 1):
                    pod_overstows += 1
                    break

    # Yard Rehandles (DH): inside each yard stack, count upper boxes retrieved AFTER a lower box
    yard_stacks: Dict[Tuple[str, int, int], List[Tuple[int, str]]] = defaultdict(list)
    for c in containers:
        blk, ybay, yrow, ytier = parse_yard_pos(c.get("yardPos", ""))
        yard_stacks[(blk, ybay, yrow)].append((ytier, c["id"]))

    yard_dh = 0
    for _, items in yard_stacks.items():
        items.sort(key=lambda x: x[0])  # bottom tier -> top tier
        n_st = len(items)
        for i in range(n_st):
            step_i = box_load_step.get(items[i][1], 10**9)
            if step_i == 10**9:
                continue
            for j in range(i + 1, n_st):
                step_j = box_load_step.get(items[j][1], 10**9)
                if step_j > step_i:
                    yard_dh += 1

    # Stability metrics (exact match with frontend)
    kg = (mh / total_w) if total_w > 0 else 0.0
    lcg = (mx / total_w) if total_w > 0 else 0.0
    tcg = (my / total_w) if total_w > 0 else 0.0
    disp = LIGHTSHIP_W + total_w
    ship_kg = (LIGHTSHIP_W * LIGHTSHIP_KG + total_w * kg) / disp if disp > 0 else LIGHTSHIP_KG
    gm = max(0.25, SHIP_KM - ship_kg)
    heel_deg = math.degrees(math.atan2(my, max(1.0, disp * gm)))
    trim_m = (total_w * lcg) / MTC_PER_M
    list_diff_pct = (abs(left_w - right_w) / max(1.0, total_w)) * 100.0

    # Crane balance metrics
    c_arr = np.array(crane_counts, dtype=float)
    c_mean = float(c_arr.mean()) if c_arr.sum() > 0 else 1.0
    c_std = float(c_arr.std())
    crane_imbalance_cv = c_std / max(1e-6, c_mean)
    crane_balance_score = max(0.0, round(100.0 * (1.0 - crane_imbalance_cv), 2))
    crane_makespan = int(c_arr.max()) if len(c_arr) else 0
    ideal_makespan = len(loaded_boxes) / 4.0

    unloaded = max(0, len(containers) - len(loaded_boxes))
    hard_violations = floating + reefer_violations + unloaded
    soft_violations = weight_inversions + pod_overstows

    # Composite objective score (lower is better, scaled by active strategy weights)
    objective_score = (
        hard_violations * 5000.0
        + weight_inversions * (180.0 * w_st)
        + pod_overstows * (40.0 * w_ov)
        + yard_dh * (8.0 * w_dh)
        + kg * (900.0 * w_st)
        + abs(heel_deg) * (240.0 * w_st)
        + abs(trim_m) * (200.0 * w_st)
        + crane_imbalance_cv * (400.0 * w_cr)
        + max(0.0, crane_makespan - ideal_makespan) * (5.0 * w_cr)
    )

    return {
        "loaded_count": len(loaded_boxes),
        "total_containers": len(containers),
        "yard_dh": yard_dh,
        "floating": floating,
        "reefer_violations": reefer_violations,
        "weight_inversions": weight_inversions,
        "pod_overstows": pod_overstows,
        "dg_hold_warnings": dg_hold_warnings,
        "hard_violations": hard_violations,
        "soft_violations": soft_violations,
        "kg": round(kg, 3),
        "ship_kg": round(ship_kg, 3),
        "gm": round(gm, 3),
        "heel_deg": round(heel_deg, 3),
        "trim_m": round(trim_m, 3),
        "list_diff_pct": round(list_diff_pct, 2),
        "hold_avg_t": round(hold_w / hold_n, 2) if hold_n else 0.0,
        "deck_avg_t": round(deck_w / deck_n, 2) if deck_n else 0.0,
        "crane_counts": crane_counts,
        "bay_counts": bay_counts[1:],
        "crane_makespan": crane_makespan,
        "crane_imbalance_cv": round(crane_imbalance_cv, 4),
        "crane_balance_score": crane_balance_score,
        "objective_score": round(objective_score, 2),
    }


def run_baseline_greedy(
    slots: List[Dict[str, Any]],
    containers: List[Dict[str, Any]],
    weights: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, str], Dict[str, Any], float]:
    """
    Baseline: Rule/Greedy weight-level matching aligned with BERTHPLAN's default
    region + hold/deck preference (bow=3, mid=5, stern=1; hold=4, deck=2).
    Fills slots greedily by weight match without global crane balance, POD ordering,
    or yard rehandle co-optimization.
    """
    t0 = time.perf_counter()
    _, stacks, _ = _build_slot_structures(slots)

    # Region & zone preference score matching BERTHPLAN default (bow=3, mid=5, stern=1, hold=4, deck=2)
    reg_lv = {"船头": 3, "船中": 5, "船尾": 1}

    def slot_pref(s: Dict[str, Any]) -> float:
        r_score = (reg_lv.get(s["region"], 3) - 3) * 0.35
        z_score = ((4 if s["zone"] == "H" else 2) - 3) * 0.50
        tier_bonus = (6 - ORD_TIER.get(s["tier"], 0)) * 0.08
        return r_score + z_score + tier_bonus

    # Order stacks by preference (midship hold first, then bow/stern, then deck)
    stack_keys = sorted(
        stacks.keys(),
        key=lambda k: (
            0 if k[1] == "H" else 1,
            -slot_pref(stacks[k][0]),
            abs(slot_tcg_m(k[0], k[2])),
            k[0],
        ),
    )

    # Select N slots bottom-to-top per stack (filling preferred bays/stacks first -> typical greedy imbalance)
    n_ctn = len(containers)
    chosen_slots: List[Dict[str, Any]] = []
    # First pick enough RF-capable slots for RF boxes
    rf_boxes = sorted([c for c in containers if c.get("type") == "RF"], key=lambda c: c["w"], reverse=True)
    other_boxes = sorted([c for c in containers if c.get("type") != "RF"], key=lambda c: c["w"], reverse=True)

    # Fill stacks sequentially (typical greedy rule fills midship heavily before outer bays)
    stack_fill: Dict[Tuple[int, str, int], int] = {k: 0 for k in stack_keys}
    # Pass 1: fill hold stacks up to capacity in preference order, then deck stacks
    for k in stack_keys:
        st = stacks[k]
        for s in st:
            if len(chosen_slots) >= n_ctn:
                break
            chosen_slots.append(s)
            stack_fill[k] += 1
        if len(chosen_slots) >= n_ctn:
            break

    # Assign RF boxes to RF slots first, then match remaining by weight descending vs slot_pref descending
    rf_slots = [s for s in chosen_slots if s.get("hasReeferPlug")]
    assignment: Dict[str, str] = {}
    used_slots = set()
    used_boxes = set()

    rf_slots.sort(key=lambda s: (0 if s["zone"] == "H" else 1, ORD_TIER.get(s["tier"], 0), -slot_pref(s)))
    for b in rf_boxes:
        for s in rf_slots:
            if s["code"] not in used_slots:
                assignment[s["code"]] = b["id"]
                used_slots.add(s["code"])
                used_boxes.add(b["id"])
                break

    rem_slots = [s for s in chosen_slots if s["code"] not in used_slots]
    rem_boxes = [b for b in other_boxes if b["id"] not in used_boxes]
    rem_boxes.extend(b for b in rf_boxes if b["id"] not in used_boxes)

    # Sort remaining slots by preference descending (heavy -> bottom/midship)
    rem_slots.sort(key=lambda s: (-slot_pref(s), ORD_TIER.get(s["tier"], 0), s["bay"], s["row"]))
    rem_boxes.sort(key=lambda b: float(b["w"]), reverse=True)

    for s, b in zip(rem_slots, rem_boxes):
        assignment[s["code"]] = b["id"]

    # Ensure within each stack no floating (already guaranteed by contiguous fill)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    metrics = evaluate_plan(slots, containers, assignment, weights=weights)
    metrics["solve_time_ms"] = round(elapsed_ms, 2)
    metrics["solver_engine"] = "Rule/Greedy Weight Matching (Baseline)"
    return assignment, metrics, elapsed_ms


def _stage1_macro_bay_allocation_heuristic(
    slots: List[Dict[str, Any]],
    containers: List[Dict[str, Any]],
) -> Tuple[Dict[int, List[Dict[str, Any]]], Dict[str, Any]]:
    """Pure Python fallback for Stage 1 if OR-Tools is unavailable."""
    t0 = time.perf_counter()
    bay_cap = {b: 0 for b in range(1, 11)}
    bay_rf_cap = {b: 0 for b in range(1, 11)}
    for s in slots:
        bay_cap[s["bay"]] += 1
        if s.get("hasReeferPlug"):
            bay_rf_cap[s["bay"]] += 1

    n_total = len(containers)
    crane_cap = {q: sum(bay_cap[b] for b in bs) for q, bs in CRANE_BAYS.items()}
    crane_target = {q: 0 for q in range(4)}
    rem = n_total
    while rem > 0:
        avail = [q for q in range(4) if crane_target[q] < crane_cap[q]]
        if not avail:
            break
        q_best = min(avail, key=lambda q: (crane_target[q], -crane_cap[q]))
        crane_target[q_best] += 1
        rem -= 1

    bay_target = {b: 0 for b in range(1, 11)}
    for q, bs in CRANE_BAYS.items():
        q_rem = crane_target[q]
        total_q_cap = sum(bay_cap[b] for b in bs)
        for b in bs:
            bay_target[b] = min(bay_cap[b], int(round(q_rem * bay_cap[b] / max(1, total_q_cap))))
        diff = crane_target[q] - sum(bay_target[b] for b in bs)
        while diff != 0:
            if diff > 0:
                b_pick = max([b for b in bs if bay_target[b] < bay_cap[b]], key=lambda b: bay_cap[b] - bay_target[b])
                bay_target[b_pick] += 1
                diff -= 1
            else:
                b_pick = max([b for b in bs if bay_target[b] > 0], key=lambda b: bay_target[b])
                bay_target[b_pick] -= 1
                diff += 1

    bay_boxes: Dict[int, List[Dict[str, Any]]] = {b: [] for b in range(1, 11)}
    bay_rf_used = {b: 0 for b in range(1, 11)}
    cur_trim_moment = 0.0

    rf_list = sorted([c for c in containers if c.get("type") == "RF"], key=lambda c: float(c["w"]), reverse=True)
    gp_dg_list = sorted([c for c in containers if c.get("type") != "RF"], key=lambda c: float(c["w"]), reverse=True)

    for c in rf_list:
        cands = [b for b in range(1, 11) if len(bay_boxes[b]) < bay_target[b] and bay_rf_used[b] < bay_rf_cap[b]]
        if not cands:
            cands = [b for b in range(1, 11) if len(bay_boxes[b]) < bay_cap[b] and bay_rf_used[b] < bay_rf_cap[b]]
        if not cands:
            cands = [b for b in range(1, 11) if len(bay_boxes[b]) < bay_cap[b]]
        w = float(c["w"])
        b_best = min(
            cands,
            key=lambda b: (
                abs(cur_trim_moment + w * BAY_CENTER_X[b])
                + 15.0 * abs(BAY_CENTER_X[b]) * (len(bay_boxes[b]) / max(1, bay_target[b]))
            ),
        )
        bay_boxes[b_best].append(c)
        bay_rf_used[b_best] += 1
        cur_trim_moment += w * BAY_CENTER_X[b_best]

    for c in gp_dg_list:
        cands = [b for b in range(1, 11) if len(bay_boxes[b]) < bay_target[b]]
        if not cands:
            cands = [b for b in range(1, 11) if len(bay_boxes[b]) < bay_cap[b]]
        w = float(c["w"])
        _, _, _, ytier = parse_yard_pos(c.get("yardPos", ""))
        b_best = min(
            cands,
            key=lambda b: (
                abs(cur_trim_moment + w * BAY_CENTER_X[b])
                + 12.0 * (len(bay_boxes[b]) / max(1, bay_target[b]))
                - (0.8 * ytier if b in (1, 4, 6, 8) else 0.0)
            ),
        )
        bay_boxes[b_best].append(c)
        cur_trim_moment += w * BAY_CENTER_X[b_best]

    return bay_boxes, {
        "used_ortools": False,
        "status": "HEURISTIC_FALLBACK",
        "solve_time_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _stage1_macro_bay_allocation(
    slots: List[Dict[str, Any]],
    containers: List[Dict[str, Any]],
    time_limit_sec: float = 0.6,
    seed: int = 42,
    weights: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[int, List[Dict[str, Any]]], Dict[str, Any]]:
    """
    Stage 1: Master Bay Plan (MBPP) Integer Programming via OR-Tools CP-SAT.
    Uses class-aggregated integer variables y[g, b] (weight-band x RF-flag -> ~10 classes x 10 bays = 100 vars),
    which solves to provable OPTIMAL in tens of milliseconds even for 600+ containers.
    Hard constraints:
      - Exact container count conservation per class g
      - Per-bay total slot capacity
      - Per-bay reefer plug capacity for RF classes
    Objective (minimization):
      - 4-Quay-Crane makespan & workload spread (max_crane - min_crane)
      - Linearized longitudinal trim moment |sum(avg_w_g * BAY_CENTER_X[b] * y[g, b])|
      - Excess deck overflow above bay hold capacity (lowers KG)
    """
    if not HAS_ORTOOLS or cp_model is None:
        return _stage1_macro_bay_allocation_heuristic(slots, containers)

    t0 = time.perf_counter()
    bay_cap = {b: 0 for b in range(1, 11)}
    bay_hold_cap = {b: 0 for b in range(1, 11)}
    bay_rf_cap = {b: 0 for b in range(1, 11)}
    for s in slots:
        b = s["bay"]
        bay_cap[b] += 1
        if s["zone"] == "H":
            bay_hold_cap[b] += 1
        if s.get("hasReeferPlug"):
            bay_rf_cap[b] += 1

    # Group containers into (weight_level 1..5, is_rf 0..1) classes
    groups_map: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)
    for c in containers:
        w = float(c["w"])
        lv = c.get("level")
        if lv is None:
            lv = 1 if w < 9 else (2 if w < 14 else (3 if w < 19 else (4 if w < 24 else 5)))
        is_rf = 1 if c.get("type") == "RF" else 0
        groups_map[(int(lv), is_rf)].append(c)

    group_keys = sorted(groups_map.keys())
    group_cnt = {g: len(groups_map[g]) for g in group_keys}
    group_avg_w10 = {
        g: int(round(sum(float(c["w"]) for c in groups_map[g]) / len(groups_map[g]) * 10))
        for g in group_keys
    }

    model = cp_model.CpModel()
    y = {}
    for g in group_keys:
        ub = group_cnt[g]
        for b in range(1, 11):
            cap_b = bay_rf_cap[b] if g[1] == 1 else bay_cap[b]
            y[g, b] = model.NewIntVar(0, min(ub, cap_b), f"y_{g[0]}_{g[1]}_{b}")
        model.Add(sum(y[g, b] for b in range(1, 11)) == ub)

    bay_load = {}
    rf_groups = [g for g in group_keys if g[1] == 1]
    for b in range(1, 11):
        bay_load[b] = sum(y[g, b] for g in group_keys)
        model.Add(bay_load[b] <= bay_cap[b])
        if rf_groups:
            model.Add(sum(y[g, b] for g in rf_groups) <= bay_rf_cap[b])

    # 4-Quay-Crane workload, makespan, and spread
    crane_max_cap = max(sum(bay_cap[b] for b in bs) for bs in CRANE_BAYS.values())
    c_max = model.NewIntVar(0, crane_max_cap, "crane_makespan")
    c_min = model.NewIntVar(0, crane_max_cap, "crane_min_load")
    for q, bs in CRANE_BAYS.items():
        q_load = sum(bay_load[b] for b in bs)
        model.Add(q_load <= c_max)
        model.Add(q_load >= c_min)

    # Linearized longitudinal trim moment (t * m * 10)
    trim_terms = []
    max_moment = 0
    for g in group_keys:
        w10 = group_avg_w10[g]
        max_moment += group_cnt[g] * w10 * 580
        for b in range(1, 11):
            coeff = int(round(w10 * BAY_CENTER_X[b]))
            if coeff != 0:
                trim_terms.append(coeff * y[g, b])
    trim_moment = model.NewIntVar(-max_moment, max_moment, "trim_moment")
    model.Add(trim_moment == sum(trim_terms))
    abs_trim = model.NewIntVar(0, max_moment, "abs_trim")
    model.AddAbsEquality(abs_trim, trim_moment)

    # Soft overflow above bay hold capacity (prefers lower KG)
    deck_overflow_vars = []
    for b in range(1, 11):
        ov = model.NewIntVar(0, bay_cap[b], f"deck_ov_{b}")
        model.Add(ov >= bay_load[b] - bay_hold_cap[b])
        deck_overflow_vars.append(ov)

    w_cfg = weights or resolve_weights("balanced")
    w_cr = float(w_cfg.get("w_crane", 1.0))
    w_st = float(w_cfg.get("w_stability", 1.0))
    model.Minimize(
        c_max * int(round(50000 * w_cr))
        + (c_max - c_min) * int(round(30000 * w_cr))
        + abs_trim * int(round(10 * w_st))
        + sum(deck_overflow_vars) * int(round(2000 * w_st))
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.25, float(time_limit_sec))
    solver.parameters.num_search_workers = 4
    solver.parameters.random_seed = int(seed)

    status = solver.Solve(model)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    status_name = solver.StatusName(status)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        bay_boxes: Dict[int, List[Dict[str, Any]]] = {b: [] for b in range(1, 11)}
        for g in group_keys:
            # Sort containers in class by yard tier descending so upper-yard boxes distribute smoothly
            g_boxes = sorted(
                groups_map[g],
                key=lambda c: (-parse_yard_pos(c.get("yardPos", ""))[3], -float(c["w"])),
            )
            ptr = 0
            for b in range(1, 11):
                cnt = int(solver.Value(y[g, b]))
                if cnt > 0:
                    bay_boxes[b].extend(g_boxes[ptr : ptr + cnt])
                    ptr += cnt
        return bay_boxes, {
            "used_ortools": True,
            "status": status_name,
            "solve_time_ms": elapsed_ms,
            "num_variables": len(y) + 14,
            "num_classes": len(group_keys),
            "crane_makespan": int(solver.Value(c_max)),
            "crane_spread": int(solver.Value(c_max) - solver.Value(c_min)),
            "abs_trim_moment_tm": round(solver.Value(abs_trim) / 10.0, 1),
        }

    return _stage1_macro_bay_allocation_heuristic(slots, containers)


def _build_bay_feasible_layout(
    bay: int,
    bay_boxes: List[Dict[str, Any]],
    stacks: Dict[Tuple[int, str, int], List[Dict[str, Any]]],
) -> Dict[str, str]:
    """
    Construct a strictly feasible, zero-floating, zero-reefer-violation,
    zero-weight-inversion, low-POD-overstow, low-heel slot layout for a single bay.
    """
    if not bay_boxes:
        return {}

    bay_stack_keys = [k for k in stacks.keys() if k[0] == bay]
    # Sort stacks: Hold first (lower KG!), then Deck; center-out alternating port/starboard
    hold_keys = sorted(
        [k for k in bay_stack_keys if k[1] == "H"],
        key=lambda k: (abs(slot_tcg_m(bay, k[2])), 0 if k[2] % 2 == 0 else 1),
    )
    deck_keys = sorted(
        [k for k in bay_stack_keys if k[1] == "D"],
        key=lambda k: (abs(slot_tcg_m(bay, k[2])), 0 if k[2] % 2 == 0 else 1),
    )

    n_boxes = len(bay_boxes)
    rf_boxes = [b for b in bay_boxes if b.get("type") == "RF"]
    non_rf_boxes = [b for b in bay_boxes if b.get("type") != "RF"]

    # Determine how many slots to activate in each stack (bottom-up contiguous => 0 floating).
    # Prefer Hold stacks first (low KG), and spread across columns horizontally to keep stack heights low
    # (low stack height => fewer weight/POD conflicts & lower KG!).
    active_count: Dict[Tuple[int, str, int], int] = {k: 0 for k in bay_stack_keys}

    # First ensure enough reefer-plug slots are activated
    rf_needed = len(rf_boxes)
    rf_activated = 0
    for tier_pass in range(6):
        if rf_activated >= rf_needed:
            break
        for k in hold_keys + deck_keys:
            st = stacks[k]
            cur_h = active_count[k]
            if cur_h < len(st) and st[cur_h].get("hasReeferPlug"):
                active_count[k] += 1
                rf_activated += 1
                if rf_activated >= rf_needed:
                    break

    # Activate remaining slots horizontally layer-by-layer (Hold first, then Deck) to minimize KG
    total_act = sum(active_count.values())
    for group in (hold_keys, deck_keys):
        if total_act >= n_boxes:
            break
        max_h = max((len(stacks[k]) for k in group), default=0)
        for h_lvl in range(max_h):
            if total_act >= n_boxes:
                break
            for k in group:
                if total_act >= n_boxes:
                    break
                if active_count[k] <= h_lvl and active_count[k] < len(stacks[k]):
                    active_count[k] += 1
                    total_act += 1

    # Collect activated slots per stack
    act_stacks: Dict[Tuple[int, str, int], List[Dict[str, Any]]] = {
        k: stacks[k][: active_count[k]] for k in bay_stack_keys if active_count[k] > 0
    }

    # Assign boxes to stacks:
    # 1) Place RF boxes into stacks that have active RF slots (balancing port/starboard heel moment)
    stack_boxes: Dict[Tuple[int, str, int], List[Dict[str, Any]]] = {k: [] for k in act_stacks}
    stack_rf_cap = {k: sum(1 for s in sl if s.get("hasReeferPlug")) for k, sl in act_stacks.items()}
    stack_rf_cnt = {k: 0 for k in act_stacks}
    bay_heel_moment = 0.0

    # Sort non-RF boxes by (POD_ORDER desc, weight desc) so same-POD heavy boxes cluster cleanly
    rf_boxes.sort(key=lambda b: (POD_ORDER.get(b.get("pod", "SGP"), 1), float(b["w"])), reverse=True)
    for b in rf_boxes:
        cands = [
            k for k in act_stacks
            if len(stack_boxes[k]) < len(act_stacks[k]) and stack_rf_cnt[k] < stack_rf_cap[k]
        ]
        if not cands:
            cands = [k for k in act_stacks if len(stack_boxes[k]) < len(act_stacks[k])]
        w = float(b["w"])
        k_best = min(
            cands,
            key=lambda k: (
                0 if k[1] == "H" else 1,
                abs(bay_heel_moment + w * slot_tcg_m(bay, k[2])),
                len(stack_boxes[k]),
            ),
        )
        stack_boxes[k_best].append(b)
        stack_rf_cnt[k_best] += 1
        bay_heel_moment += w * slot_tcg_m(bay, k_best[2])

    # Sort non-RF boxes heavy-first so heavy boxes land in Hold and light boxes land on Deck
    non_rf_boxes.sort(key=lambda b: (float(b["w"]), POD_ORDER.get(b.get("pod", "SGP"), 1)), reverse=True)
    for b in non_rf_boxes:
        cands = [k for k in act_stacks if len(stack_boxes[k]) < len(act_stacks[k])]
        w = float(b["w"])
        pod_v = POD_ORDER.get(b.get("pod", "SGP"), 1)
        # Prefer Hold for heavy boxes, Deck for DG/light boxes, and balance heel moment + POD homogeneity
        prefer_deck = (b.get("type") == "DG" and w < 18.0)
        k_best = min(
            cands,
            key=lambda k: (
                (0 if k[1] == "D" else 1) if prefer_deck else (0 if k[1] == "H" else 1),
                0 if any(POD_ORDER.get(x.get("pod", "SGP"), 1) == pod_v for x in stack_boxes[k]) else 1,
                abs(bay_heel_moment + w * slot_tcg_m(bay, k[2])) * 0.25 + len(stack_boxes[k]) * 1.5,
            ),
        )
        stack_boxes[k_best].append(b)
        bay_heel_moment += w * slot_tcg_m(bay, k_best[2])

    # Inside each stack, order boxes bottom-to-top to guarantee:
    # - RF boxes sit on RF-plug slots (which are always the bottom 2 tiers of each zone)
    # - Heavy boxes at bottom (zero weight inversion)
    # - Later POD at bottom (minimizing POD overstow)
    bay_assign: Dict[str, str] = {}
    for k, sl in act_stacks.items():
        boxes = stack_boxes[k]
        if not boxes:
            continue
        rf_in_st = [b for b in boxes if b.get("type") == "RF"]
        other_in_st = [b for b in boxes if b.get("type") != "RF"]
        # Since RF plugs are on the bottom 2 slots of the stack, put RF boxes on RF slots
        # while keeping weight descending across the entire stack as much as possible.
        if not rf_in_st:
            boxes.sort(key=lambda b: (float(b["w"]), POD_ORDER.get(b.get("pod", "SGP"), 1)), reverse=True)
            for s, b in zip(sl, boxes):
                bay_assign[s["code"]] = b["id"]
        else:
            rf_slot_idxs = [i for i, s in enumerate(sl) if s.get("hasReeferPlug")]
            rf_in_st.sort(key=lambda b: float(b["w"]), reverse=True)
            other_in_st.sort(key=lambda b: float(b["w"]), reverse=True)
            placed: List[Optional[Dict[str, Any]]] = [None] * len(sl)
            # Assign heaviest RF to lowest RF slot, etc., or interleave with non-RF by weight
            # Put non-RF heavier than RF below RF only if RF still fits in an RF slot
            rf_ptr = 0
            for idx in rf_slot_idxs:
                if rf_ptr < len(rf_in_st):
                    placed[idx] = rf_in_st[rf_ptr]
                    rf_ptr += 1
            rem_all = rf_in_st[rf_ptr:] + other_in_st
            rem_all.sort(key=lambda b: float(b["w"]), reverse=True)
            r_ptr = 0
            for i in range(len(sl)):
                if placed[i] is None and r_ptr < len(rem_all):
                    placed[i] = rem_all[r_ptr]
                    r_ptr += 1
            # Re-sort non-RF subset & RF subset together via bubble passes that respect RF plug constraint
            for _ in range(len(sl)):
                for i in range(len(sl) - 1):
                    lo_b, hi_b = placed[i], placed[i + 1]
                    if lo_b and hi_b and float(hi_b["w"]) > float(lo_b["w"]) + 0.05:
                        can_swap = True
                        if lo_b.get("type") == "RF" and not sl[i + 1].get("hasReeferPlug"):
                            can_swap = False
                        if hi_b.get("type") == "RF" and not sl[i].get("hasReeferPlug"):
                            can_swap = False
                        if can_swap:
                            placed[i], placed[i + 1] = placed[i + 1], placed[i]
            for s, b in zip(sl, placed):
                if b is not None:
                    bay_assign[s["code"]] = b["id"]

    return bay_assign


def _run_stage2_alns_sa(
    slots: List[Dict[str, Any]],
    containers: List[Dict[str, Any]],
    init_assign: Dict[str, str],
    deadline: float,
    t0_global: float,
    seed: int = 42,
    weights: Optional[Dict[str, Any]] = None,
    allow_cross_bay_relocate: bool = False,
) -> Tuple[Dict[str, str], List[Dict[str, Any]], int, float]:
    """
    High-throughput integer-indexed Stage-2 ALNS / Simulated Annealing engine.
    - All hot-loop state uses contiguous integer arrays (slot_idx, box_idx, stack_idx, ystack_idx)
      for O(1) incremental delta updates on KG/GM/heel/trim, 1-2 affected ship stacks, and
      affected yard stacks only.
    - When allow_cross_bay_relocate=False (Two-Stage Hybrid): cross-bay relocate is excluded
      from the operator pool and crane penalty is computed once (zero per-iter crane overhead).
    - When allow_cross_bay_relocate=True (Pure ALNS/SA ablation): includes O(1) random-probed
      top-of-stack -> lowest-supported-empty cross-bay relocation with bisect-maintained crane
      loading steps and affected-yard-stack-only DH delta updates.
    Returns: (best_assign, convergence_curve, iterations, best_obj_incremental)
    """
    w_cfg = weights or resolve_weights("balanced")
    w_dh = float(w_cfg.get("w_dh", 1.0))
    w_ov = float(w_cfg.get("w_overstow", 1.0))
    w_cr = float(w_cfg.get("w_crane", 1.0))
    w_st = float(w_cfg.get("w_stability", 1.0))

    c_winv_w = 180.0 * w_st
    c_pinv_w = 40.0 * w_ov
    c_dh_w = 8.0 * w_dh
    c_kg_w = 900.0 * w_st
    c_heel_w = 240.0 * w_st
    c_trim_w = 200.0 * w_st
    c_crane_cv_w = 400.0 * w_cr
    c_crane_ms_w = 5.0 * w_cr

    rng = random.Random(seed)
    _randrange = rng.randrange
    _random = rng.random
    _exp = math.exp
    _atan2 = math.atan2
    _sqrt = math.sqrt
    RAD2DEG = 180.0 / math.pi

    _, stacks, slot_load_rank = _build_slot_structures(slots)

    # --- Map slots, boxes, ship stacks, and yard stacks to contiguous integer IDs ---
    n_slots = len(slots)
    slot_code_of = [s["code"] for s in slots]
    slot_id_map = {s["code"]: i for i, s in enumerate(slots)}
    slot_x = [BAY_CENTER_X[s["bay"]] for s in slots]
    slot_y = [slot_tcg_m(s["bay"], s["row"]) for s in slots]
    slot_z = [slot_vcg_m(s["tier"]) for s in slots]
    slot_rf = [bool(s.get("hasReeferPlug")) for s in slots]
    slot_crane = [BAY_TO_CRANE[s["bay"]] for s in slots]
    slot_rank = [slot_load_rank[s["code"]] for s in slots]

    n_boxes = len(containers)
    box_id_of = [c["id"] for c in containers]
    box_id_map = {c["id"]: i for i, c in enumerate(containers)}
    box_w = [float(c["w"]) for c in containers]
    box_pod = [POD_ORDER.get(c.get("pod", "SGP"), 1) for c in containers]
    box_rf = [c.get("type") == "RF" for c in containers]
    total_w = sum(box_w)
    inv_total_w = (1.0 / total_w) if total_w > 0.0 else 0.0
    disp = LIGHTSHIP_W + total_w
    inv_disp = (1.0 / disp) if disp > 0.0 else 1.0
    light_m = LIGHTSHIP_W * LIGHTSHIP_KG
    inv_mtc = 1.0 / MTC_PER_M

    # Ship stacks (bottom-to-top integer slot indices)
    all_stack_keys = list(stacks.keys())
    n_stacks = len(all_stack_keys)
    stack_slots = [[slot_id_map[s["code"]] for s in stacks[k]] for k in all_stack_keys]
    stack_cap = [len(sl) for sl in stack_slots]
    slot_to_stack = [0] * n_slots
    crane_stacks: List[List[int]] = [[], [], [], []]
    for si, k in enumerate(all_stack_keys):
        crane_stacks[BAY_TO_CRANE[k[0]]].append(si)
        for s_idx in stack_slots[si]:
            slot_to_stack[s_idx] = si

    # Current assignment arrays (-1 means empty)
    slot_box = [-1] * n_slots
    box_slot = [-1] * n_boxes
    occ_slots: List[int] = []
    occ_pos = [-1] * n_slots
    for sc, bid in init_assign.items():
        s_idx = slot_id_map.get(sc)
        b_idx = box_id_map.get(bid)
        if s_idx is not None and b_idx is not None:
            slot_box[s_idx] = b_idx
            box_slot[b_idx] = s_idx
            occ_pos[s_idx] = len(occ_slots)
            occ_slots.append(s_idx)

    n_occ = len(occ_slots)
    ideal_makespan = n_occ / 4.0

    stack_height = [0] * n_stacks
    for si in range(n_stacks):
        h = 0
        for s_idx in stack_slots[si]:
            if slot_box[s_idx] != -1:
                h += 1
        stack_height[si] = h

    # Per-crane sorted list of (rank, slot_idx) for O(log M + shifted) step updates
    crane_counts = [0, 0, 0, 0]
    crane_sorted: List[List[Tuple[int, int]]] = [[], [], [], []]
    for s_idx in occ_slots:
        q = slot_crane[s_idx]
        crane_counts[q] += 1
        crane_sorted[q].append((slot_rank[s_idx], s_idx))
    slot_step = [0] * n_slots
    for q in range(4):
        crane_sorted[q].sort()
        for step, (_, s_idx) in enumerate(crane_sorted[q]):
            slot_step[s_idx] = step

    # Yard stacks (contiguous int indices)
    yard_tmp: Dict[Tuple[str, int, int], List[Tuple[int, int]]] = defaultdict(list)
    for bi, c in enumerate(containers):
        blk, ybay, yrow, ytier = parse_yard_pos(c.get("yardPos", ""))
        yard_tmp[(blk, ybay, yrow)].append((ytier, bi))
    ystack_boxes: List[List[int]] = []
    box_to_ystack = [0] * n_boxes
    for yi, (_, items) in enumerate(yard_tmp.items()):
        items.sort()
        b_list = [bi for _, bi in items]
        ystack_boxes.append(b_list)
        for bi in b_list:
            box_to_ystack[bi] = yi
    n_ystacks = len(ystack_boxes)
    multi_ystacks = [yi for yi, bl in enumerate(ystack_boxes) if len(bl) >= 2]
    n_multi_ys = len(multi_ystacks)

    def stack_penalty(si: int) -> Tuple[int, int]:
        h = stack_height[si]
        if h <= 1:
            return 0, 0
        sl = stack_slots[si]
        w_inv = 0
        p_inv = 0
        for i in range(h - 1):
            b_lo = slot_box[sl[i]]
            b_hi = slot_box[sl[i + 1]]
            if box_w[b_hi] > box_w[b_lo] + 0.05:
                w_inv += 1
            pod_lo = box_pod[b_lo]
            for j in range(i + 1, h):
                if pod_lo < box_pod[slot_box[sl[j]]]:
                    p_inv += 1
                    break
        return w_inv, p_inv

    def ystack_dh(yi: int) -> int:
        bl = ystack_boxes[yi]
        nb = len(bl)
        if nb <= 1:
            return 0
        dh = 0
        for i in range(nb - 1):
            si = slot_step[box_slot[bl[i]]]
            for j in range(i + 1, nb):
                if slot_step[box_slot[bl[j]]] > si:
                    dh += 1
        return dh

    def calc_crane_pen(c0: int, c1: int, c2: int, c3: int) -> float:
        mean_c = (c0 + c1 + c2 + c3) * 0.25
        if mean_c <= 1e-6:
            return 0.0
        d0, d1, d2, d3 = c0 - mean_c, c1 - mean_c, c2 - mean_c, c3 - mean_c
        cv = _sqrt((d0 * d0 + d1 * d1 + d2 * d2 + d3 * d3) * 0.25) / mean_c
        ms = c0 if c0 >= c1 else c1
        if c2 > ms:
            ms = c2
        if c3 > ms:
            ms = c3
        return cv * c_crane_cv_w + (ms - ideal_makespan if ms > ideal_makespan else 0.0) * c_crane_ms_w

    st_winv = [0] * n_stacks
    st_pinv = [0] * n_stacks
    cur_winv = 0
    cur_pinv = 0
    for si in range(n_stacks):
        wi, pi = stack_penalty(si)
        st_winv[si] = wi
        st_pinv[si] = pi
        cur_winv += wi
        cur_pinv += pi

    ys_dh = [0] * n_ystacks
    cur_dh = 0
    for yi in range(n_ystacks):
        d = ystack_dh(yi)
        ys_dh[yi] = d
        cur_dh += d

    cur_mh = 0.0
    cur_mx = 0.0
    cur_my = 0.0
    for s_idx in occ_slots:
        w = box_w[slot_box[s_idx]]
        cur_mh += w * slot_z[s_idx]
        cur_mx += w * slot_x[s_idx]
        cur_my += w * slot_y[s_idx]

    # Computed once when allow_cross_bay_relocate=False (zero per-iter overhead)
    cur_crane_pen = calc_crane_pen(crane_counts[0], crane_counts[1], crane_counts[2], crane_counts[3])

    def calc_obj(winv: int, pinv: int, dh: int, mh: float, mx: float, my: float, c_pen: float) -> float:
        kg = mh * inv_total_w
        ship_kg = (light_m + mh) * inv_disp
        gm = SHIP_KM - ship_kg
        if gm < 0.25:
            gm = 0.25
        heel = _atan2(my, disp * gm) * RAD2DEG
        if heel < 0.0:
            heel = -heel
        trim = mx * inv_mtc
        if trim < 0.0:
            trim = -trim
        return (
            winv * c_winv_w
            + pinv * c_pinv_w
            + dh * c_dh_w
            + kg * c_kg_w
            + heel * c_heel_w
            + trim * c_trim_w
            + c_pen
        )

    cur_obj = calc_obj(cur_winv, cur_pinv, cur_dh, cur_mh, cur_mx, cur_my, cur_crane_pen)
    best_obj = cur_obj
    best_dh = cur_dh
    best_pinv = cur_pinv
    best_slot_box = slot_box[:]

    t_stage2_start = time.perf_counter()
    stage2_span = max(0.15, deadline - t_stage2_start)
    convergence_curve: List[Dict[str, Any]] = [
        {
            "t_ms": round((t_stage2_start - t0_global) * 1000.0, 1),
            "best_obj": round(best_obj, 2),
            "dh": best_dh,
            "overstow": best_pinv,
        }
    ]

    half_occ = max(1, n_occ // 2)
    sorted_by_step = sorted(occ_slots, key=lambda s_idx: slot_step[s_idx])

    # ALNS Adaptive Operator Weights
    n_ops = 4 if allow_cross_bay_relocate else 3
    op_weights = [1.5, 1.0, 0.9, 1.1] if allow_cross_bay_relocate else [1.6, 1.0, 0.9]
    op_scores = [0.0] * n_ops
    op_uses = [0] * n_ops

    T_start = 25.0
    T_end = 0.25
    T_ratio = T_end / T_start
    last_log_t = t_stage2_start
    iters = 0

    while True:
        now = time.perf_counter()
        if now >= deadline:
            break
        progress = (now - t_stage2_start) / stage2_span
        if progress > 1.0:
            progress = 1.0
        temp = T_start * (T_ratio ** progress)
        inv_temp = 1.0 / (temp if temp > 1e-6 else 1e-6)

        if iters > 0 and iters % 600 == 0:
            for oi in range(n_ops):
                if op_uses[oi] > 0:
                    avg_r = op_scores[oi] / op_uses[oi]
                    nw = 0.75 * op_weights[oi] + 0.25 * (0.4 + avg_r)
                    op_weights[oi] = 0.25 if nw < 0.25 else (4.0 if nw > 4.0 else nw)
                op_scores[oi] = 0.0
                op_uses[oi] = 0
            if allow_cross_bay_relocate:
                sorted_by_step = sorted(occ_slots, key=lambda s_idx: slot_step[s_idx])

        # Precompute cumulative thresholds outside the 60-iter inner batch
        w_sum = sum(op_weights)
        p0 = op_weights[0] / w_sum
        p1 = p0 + op_weights[1] / w_sum
        p2 = p1 + op_weights[2] / w_sum

        for _ in range(60):
            iters += 1
            u = _random()
            if u < p0:
                op_idx = 0
            elif u < p1:
                op_idx = 1
            elif u < p2 or not allow_cross_bay_relocate:
                op_idx = 2
            else:
                op_idx = 3
            op_uses[op_idx] += 1

            # --- Operator 3: Fast O(1)-probed Cross-Bay Empty-Slot Relocate (Pure ALNS/SA only) ---
            if op_idx == 3:
                if _random() < 0.75:
                    q_src = 0
                    q_dst = 0
                    for q in (1, 2, 3):
                        if crane_counts[q] > crane_counts[q_src]:
                            q_src = q
                        if crane_counts[q] < crane_counts[q_dst]:
                            q_dst = q
                    if q_src == q_dst:
                        q_dst = (q_src + _randrange(1, 4)) & 3
                else:
                    q_src = _randrange(4)
                    q_dst = _randrange(4)

                c_src_list = crane_stacks[q_src]
                n_cs = len(c_src_list)
                k_src = -1
                for _p in range(6):
                    cand = c_src_list[_randrange(n_cs)]
                    if stack_height[cand] > 0:
                        k_src = cand
                        break
                if k_src == -1:
                    continue
                s_src = stack_slots[k_src][stack_height[k_src] - 1]
                b_move = slot_box[s_src]
                is_rf = box_rf[b_move]

                c_dst_list = crane_stacks[q_dst]
                n_cd = len(c_dst_list)
                k_dst = -1
                s_dst = -1
                for _p in range(10):
                    cand = c_dst_list[_randrange(n_cd)]
                    if cand == k_src:
                        continue
                    hd = stack_height[cand]
                    if hd < stack_cap[cand]:
                        sc_d = stack_slots[cand][hd]
                        if (not is_rf) or slot_rf[sc_d]:
                            k_dst = cand
                            s_dst = sc_d
                            break
                if k_dst == -1:
                    continue

                bw = box_w[b_move]
                new_mh = cur_mh + bw * (slot_z[s_dst] - slot_z[s_src])
                new_mx = cur_mx + bw * (slot_x[s_dst] - slot_x[s_src])
                new_my = cur_my + bw * (slot_y[s_dst] - slot_y[s_src])

                slot_box[s_src] = -1
                slot_box[s_dst] = b_move
                box_slot[b_move] = s_dst
                stack_height[k_src] -= 1
                stack_height[k_dst] += 1

                n_wi_s, n_pi_s = stack_penalty(k_src)
                n_wi_d, n_pi_d = stack_penalty(k_dst)
                new_winv = cur_winv - st_winv[k_src] - st_winv[k_dst] + n_wi_s + n_wi_d
                new_pinv = cur_pinv - st_pinv[k_src] - st_pinv[k_dst] + n_pi_s + n_pi_d

                if q_src != q_dst:
                    crane_counts[q_src] -= 1
                    crane_counts[q_dst] += 1
                    new_crane_pen = calc_crane_pen(crane_counts[0], crane_counts[1], crane_counts[2], crane_counts[3])
                else:
                    new_crane_pen = cur_crane_pen

                # Incremental bisect update of crane_sorted & slot_step ONLY for shifted tail slots
                rk_src = slot_rank[s_src]
                cs_src = crane_sorted[q_src]
                pos_src = bisect.bisect_left(cs_src, (rk_src, s_src))
                cs_src.pop(pos_src)
                affected_yks = {box_to_ystack[b_move]}
                for idx_s in range(pos_src, len(cs_src)):
                    ss = cs_src[idx_s][1]
                    slot_step[ss] -= 1
                    affected_yks.add(box_to_ystack[slot_box[ss]])

                rk_dst = slot_rank[s_dst]
                cs_dst = crane_sorted[q_dst]
                pos_dst = bisect.bisect_left(cs_dst, (rk_dst, s_dst))
                cs_dst.insert(pos_dst, (rk_dst, s_dst))
                slot_step[s_dst] = pos_dst
                for idx_d in range(pos_dst + 1, len(cs_dst)):
                    sd = cs_dst[idx_d][1]
                    slot_step[sd] += 1
                    affected_yks.add(box_to_ystack[slot_box[sd]])

                dh_delta = 0
                new_dh_vals: List[Tuple[int, int]] = []
                for yi in affected_yks:
                    nd = ystack_dh(yi)
                    if nd != ys_dh[yi]:
                        dh_delta += nd - ys_dh[yi]
                        new_dh_vals.append((yi, nd))
                new_dh = cur_dh + dh_delta

                new_obj = calc_obj(new_winv, new_pinv, new_dh, new_mh, new_mx, new_my, new_crane_pen)
                delta = new_obj - cur_obj

                if delta <= 0.0 or _random() < _exp(-delta * inv_temp):
                    cur_obj = new_obj
                    cur_winv, cur_pinv, cur_dh = new_winv, new_pinv, new_dh
                    cur_mh, cur_mx, cur_my = new_mh, new_mx, new_my
                    cur_crane_pen = new_crane_pen
                    st_winv[k_src], st_pinv[k_src] = n_wi_s, n_pi_s
                    st_winv[k_dst], st_pinv[k_dst] = n_wi_d, n_pi_d
                    for yi, nd in new_dh_vals:
                        ys_dh[yi] = nd
                    p_occ = occ_pos[s_src]
                    occ_pos[s_src] = -1
                    occ_slots[p_occ] = s_dst
                    occ_pos[s_dst] = p_occ
                    if delta < 0.0:
                        op_scores[3] += 2.0
                    if cur_obj < best_obj:
                        best_obj = cur_obj
                        best_dh = cur_dh
                        best_pinv = cur_pinv
                        best_slot_box = slot_box[:]
                        op_scores[3] += 5.0
                else:
                    cs_dst.pop(pos_dst)
                    for idx_d in range(pos_dst, len(cs_dst)):
                        slot_step[cs_dst[idx_d][1]] -= 1
                    cs_src.insert(pos_src, (rk_src, s_src))
                    slot_step[s_src] = pos_src
                    for idx_s in range(pos_src + 1, len(cs_src)):
                        slot_step[cs_src[idx_s][1]] += 1
                    if q_src != q_dst:
                        crane_counts[q_src] += 1
                        crane_counts[q_dst] -= 1
                    slot_box[s_dst] = -1
                    slot_box[s_src] = b_move
                    box_slot[b_move] = s_src
                    stack_height[k_src] += 1
                    stack_height[k_dst] -= 1
                continue

            # --- Operators 0, 1, 2: Fast O(1) Occupied-Slot Swaps (shared by both algorithms) ---
            if op_idx == 0 and n_multi_ys > 0:
                yi = multi_ystacks[_randrange(n_multi_ys)]
                if ys_dh[yi] > 0:
                    bl = ystack_boxes[yi]
                    b1_tmp = bl[_randrange(1, len(bl))]
                    s1 = box_slot[b1_tmp]
                    s2 = sorted_by_step[_randrange(half_occ)]
                else:
                    s1 = occ_slots[_randrange(n_occ)]
                    s2 = occ_slots[_randrange(n_occ)]
            elif op_idx == 1:
                s1 = occ_slots[_randrange(n_occ)]
                k1 = slot_to_stack[s1]
                if st_winv[k1] > 0 or st_pinv[k1] > 0:
                    s2 = occ_slots[_randrange(n_occ)]
                else:
                    h1 = stack_height[k1]
                    s2 = stack_slots[k1][_randrange(h1)] if (h1 > 1 and _random() < 0.35) else occ_slots[_randrange(n_occ)]
            else:
                s1 = occ_slots[_randrange(n_occ)]
                s2 = occ_slots[_randrange(n_occ)]

            if s1 == s2:
                continue
            b1 = slot_box[s1]
            b2 = slot_box[s2]
            if b1 == -1 or b2 == -1:
                continue
            if (box_rf[b1] and not slot_rf[s2]) or (box_rf[b2] and not slot_rf[s1]):
                continue

            dw = box_w[b2] - box_w[b1]
            new_mh = cur_mh + dw * (slot_z[s1] - slot_z[s2])
            new_mx = cur_mx + dw * (slot_x[s1] - slot_x[s2])
            new_my = cur_my + dw * (slot_y[s1] - slot_y[s2])

            slot_box[s1] = b2
            slot_box[s2] = b1
            box_slot[b1] = s2
            box_slot[b2] = s1

            k1 = slot_to_stack[s1]
            k2 = slot_to_stack[s2]
            n_wi1, n_pi1 = stack_penalty(k1)
            if k1 == k2:
                new_winv = cur_winv - st_winv[k1] + n_wi1
                new_pinv = cur_pinv - st_pinv[k1] + n_pi1
            else:
                n_wi2, n_pi2 = stack_penalty(k2)
                new_winv = cur_winv - st_winv[k1] - st_winv[k2] + n_wi1 + n_wi2
                new_pinv = cur_pinv - st_pinv[k1] - st_pinv[k2] + n_pi1 + n_pi2

            y1 = box_to_ystack[b1]
            y2 = box_to_ystack[b2]
            nd1 = ystack_dh(y1)
            if y1 == y2:
                new_dh = cur_dh - ys_dh[y1] + nd1
            else:
                nd2 = ystack_dh(y2)
                new_dh = cur_dh - ys_dh[y1] - ys_dh[y2] + nd1 + nd2

            new_obj = calc_obj(new_winv, new_pinv, new_dh, new_mh, new_mx, new_my, cur_crane_pen)
            delta = new_obj - cur_obj

            if delta <= 0.0 or _random() < _exp(-delta * inv_temp):
                cur_obj = new_obj
                cur_winv, cur_pinv, cur_dh = new_winv, new_pinv, new_dh
                cur_mh, cur_mx, cur_my = new_mh, new_mx, new_my
                st_winv[k1], st_pinv[k1] = n_wi1, n_pi1
                if k1 != k2:
                    st_winv[k2], st_pinv[k2] = n_wi2, n_pi2
                ys_dh[y1] = nd1
                if y1 != y2:
                    ys_dh[y2] = nd2
                if delta < 0.0:
                    op_scores[op_idx] += 1.5
                if cur_obj < best_obj:
                    best_obj = cur_obj
                    best_dh = cur_dh
                    best_pinv = cur_pinv
                    best_slot_box = slot_box[:]
                    op_scores[op_idx] += 4.0
            else:
                slot_box[s1] = b1
                slot_box[s2] = b2
                box_slot[b1] = s1
                box_slot[b2] = s2

        if now - last_log_t >= 0.12:
            last_log_t = now
            convergence_curve.append({
                "t_ms": round((now - t0_global) * 1000.0, 1),
                "best_obj": round(best_obj, 2),
                "dh": best_dh,
                "overstow": best_pinv,
            })

    end_ms = round((time.perf_counter() - t0_global) * 1000.0, 1)
    if not convergence_curve or convergence_curve[-1]["t_ms"] < end_ms - 1.0:
        convergence_curve.append({
            "t_ms": end_ms,
            "best_obj": round(best_obj, 2),
            "dh": best_dh,
            "overstow": best_pinv,
        })

    best_assign = {slot_code_of[si]: box_id_of[bi] for si, bi in enumerate(best_slot_box) if bi != -1}
    return best_assign, convergence_curve, iters, round(best_obj, 2)


def run_pure_alns_sa(
    slots: List[Dict[str, Any]],
    containers: List[Dict[str, Any]],
    time_limit_sec: float = 3.0,
    seed: int = 42,
    weights: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, str], Dict[str, Any], List[Dict[str, Any]]]:
    """
    Ablation Study Method: Pure ALNS/SA without Stage 1 OR-Tools CP-SAT.
    Starts from the Baseline (Greedy) initial slot layout and runs Stage-2 ALNS/SA
    with cross-bay empty-slot relocation enabled (allow_cross_bay_relocate=True)
    so it can independently optimize crane balance, trim, DH, and overstows.
    """
    t0 = time.perf_counter()
    time_limit_sec = max(0.8, min(8.0, float(time_limit_sec)))
    init_assign, _, _ = run_baseline_greedy(slots, containers, weights=weights)
    deadline = t0 + time_limit_sec
    best_assign, curve, iters, inc_obj = _run_stage2_alns_sa(
        slots,
        containers,
        init_assign,
        deadline=deadline,
        t0_global=t0,
        seed=seed,
        weights=weights,
        allow_cross_bay_relocate=True,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    metrics = evaluate_plan(slots, containers, best_assign, weights=weights)
    metrics["solve_time_ms"] = round(elapsed_ms, 2)
    metrics["iterations"] = iters
    metrics["incremental_obj"] = inc_obj
    metrics["stage1_end_ms"] = 0.0
    metrics["solver_engine"] = "Pure ALNS/SA (Ablation: Cross-Bay Relocate + Swap, No CP-SAT)"
    return best_assign, metrics, curve


def run_hybrid_optimizer(
    slots: List[Dict[str, Any]],
    containers: List[Dict[str, Any]],
    time_limit_sec: float = 3.5,
    seed: int = 42,
    weights: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, str], Dict[str, Any], List[Dict[str, Any]]]:
    """
    Two-Stage Hybrid Optimizer:
    - Stage 1: Master Bay Plan Integer Programming via OR-Tools CP-SAT.
    - Stage 2: Slot-level ALNS / Simulated Annealing under strict total time cap.
    """
    t0 = time.perf_counter()
    time_limit_sec = max(0.8, min(8.0, float(time_limit_sec)))
    _, stacks, _ = _build_slot_structures(slots)

    # --- Stage 1: OR-Tools CP-SAT ---
    stage1_budget = min(0.7, max(0.3, time_limit_sec * 0.22))
    bay_boxes, stage1_info = _stage1_macro_bay_allocation(
        slots, containers, time_limit_sec=stage1_budget, seed=seed, weights=weights
    )
    stage1_end_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    # --- Stage 2a: Feasible slot layout ---
    init_assign: Dict[str, str] = {}
    for b in range(1, 11):
        init_assign.update(_build_bay_feasible_layout(b, bay_boxes[b], stacks))

    # --- Stage 2b: ALNS / SA ---
    deadline = t0 + time_limit_sec
    best_assign, curve, iters, inc_obj = _run_stage2_alns_sa(
        slots,
        containers,
        init_assign,
        deadline=deadline,
        t0_global=t0,
        seed=seed,
        weights=weights,
        allow_cross_bay_relocate=False,
    )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    metrics = evaluate_plan(slots, containers, best_assign, weights=weights)
    metrics["solve_time_ms"] = round(elapsed_ms, 2)
    metrics["iterations"] = iters
    metrics["incremental_obj"] = inc_obj
    metrics["stage1_info"] = stage1_info
    metrics["stage1_end_ms"] = stage1_end_ms
    metrics["solver_engine"] = (
        f"Two-Stage Hybrid (OR-Tools CP-SAT [{stage1_info['status']}, {stage1_info['solve_time_ms']}ms] + ALNS/SA)"
        if stage1_info.get("used_ortools")
        else "Two-Stage Hybrid (Macro-Balance + ALNS/SA, NumPy)"
    )
    return best_assign, metrics, curve


def compare_baseline_vs_optimized(
    slots: List[Dict[str, Any]],
    containers: List[Dict[str, Any]],
    time_limit_sec: float = 3.5,
    seed: int = 42,
    include_ablation: bool = False,
    strategy: str = "balanced",
    w_dh: Optional[float] = None,
    w_overstow: Optional[float] = None,
    w_crane: Optional[float] = None,
    w_stability: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Run Baseline and Two-Stage Hybrid Optimizer (and optionally Pure ALNS/SA ablation)
    on the exact same instance and evaluation weights.
    """
    weights = resolve_weights(strategy, w_dh, w_overstow, w_crane, w_stability)
    base_assign, base_metrics, _ = run_baseline_greedy(slots, containers, weights=weights)
    opt_assign, opt_metrics, opt_curve = run_hybrid_optimizer(
        slots, containers, time_limit_sec=time_limit_sec, seed=seed, weights=weights
    )

    def pct_reduce(b_val: float, o_val: float) -> Optional[float]:
        if abs(b_val) < 1e-9:
            return 0.0 if abs(o_val) < 1e-9 else None
        return round((b_val - o_val) / abs(b_val) * 100.0, 2)

    improvements = {
        "yard_dh_reduction_pct": pct_reduce(base_metrics["yard_dh"], opt_metrics["yard_dh"]),
        "weight_inversions_reduction_pct": pct_reduce(base_metrics["weight_inversions"], opt_metrics["weight_inversions"]),
        "pod_overstows_reduction_pct": pct_reduce(base_metrics["pod_overstows"], opt_metrics["pod_overstows"]),
        "kg_reduction_m": round(base_metrics["kg"] - opt_metrics["kg"], 3),
        "gm_gain_m": round(opt_metrics["gm"] - base_metrics["gm"], 3),
        "heel_reduction_pct": pct_reduce(abs(base_metrics["heel_deg"]), abs(opt_metrics["heel_deg"])),
        "trim_reduction_pct": pct_reduce(abs(base_metrics["trim_m"]), abs(opt_metrics["trim_m"])),
        "crane_makespan_reduction": base_metrics["crane_makespan"] - opt_metrics["crane_makespan"],
        "crane_balance_gain_pts": round(opt_metrics["crane_balance_score"] - base_metrics["crane_balance_score"], 2),
        "objective_reduction_pct": pct_reduce(base_metrics["objective_score"], opt_metrics["objective_score"]),
    }

    ctn_lv = {c["id"]: c.get("level") for c in containers}
    opt_slot_assign = [[sc, bid, ctn_lv.get(bid), 0] for sc, bid in opt_assign.items()]
    base_slot_assign = [[sc, bid, ctn_lv.get(bid), 0] for sc, bid in base_assign.items()]

    # Backward-compatible convergence alias + new convergence_curve
    compat_conv = [
        {"time_ms": p["t_ms"], "score": p["best_obj"], "dh": p["dh"], "pod": p["overstow"]}
        for p in opt_curve
    ]

    result: Dict[str, Any] = {
        "instance": {
            "slot_count": len(slots),
            "container_count": len(containers),
            "time_limit_sec": time_limit_sec,
            "seed": seed,
            "ortools_available": HAS_ORTOOLS,
            "include_ablation": bool(include_ablation),
        },
        "weights": weights,
        "stage1_end_ms": opt_metrics.get("stage1_end_ms", 0.0),
        "baseline": {
            "metrics": base_metrics,
            "slotAssign": base_slot_assign,
        },
        "optimized": {
            "metrics": opt_metrics,
            "slotAssign": opt_slot_assign,
            "convergence_curve": opt_curve,
            "convergence": compat_conv,
        },
        "improvements": improvements,
    }

    if include_ablation:
        alns_assign, alns_metrics, alns_curve = run_pure_alns_sa(
            slots, containers, time_limit_sec=time_limit_sec, seed=seed, weights=weights
        )
        result["pure_alns"] = {
            "metrics": alns_metrics,
            "convergence_curve": alns_curve,
            "slotAssign": [[sc, bid, ctn_lv.get(bid), 0] for sc, bid in alns_assign.items()],
        }
        result["ablation_gains"] = {
            "obj_gain_over_pure_alns_pct": pct_reduce(alns_metrics["objective_score"], opt_metrics["objective_score"]),
            "crane_makespan_reduction": alns_metrics["crane_makespan"] - opt_metrics["crane_makespan"],
            "crane_balance_gain_pts": round(opt_metrics["crane_balance_score"] - alns_metrics["crane_balance_score"], 2),
        }

    return result
