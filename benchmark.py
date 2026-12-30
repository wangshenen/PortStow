"""
PortStow 三方消融与多规模基准对比实验脚本 (200 / 400 / 600 箱)
对照方法：
  1) Baseline (Greedy): 规则/贪心权重匹配
  2) Pure ALNS/SA (Ablation): 去除第一阶段 OR-Tools CP-SAT，直接从贪心初始解进入第二阶段局部搜索
  3) OR-Tools CP-SAT + ALNS/SA: 完整两阶段混合优化

用法:
    python PortStow/benchmark.py --time-limit 2.5 --export
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.database import db_session, init_system_tables
from app.services.optimizer_service import compare_baseline_vs_optimized
from app.services.portstow_service import PortStowService, generate_containers


def run_benchmark(scales=(200, 400, 600), time_limit: float = 2.5, seed: int = 42, export: bool = False):
    init_system_tables()
    with db_session() as conn:
        boot = PortStowService.get_bootstrap(conn)
    slots = boot["slots"]

    rows = []
    print("=" * 120)
    print(f"PortStow 三方消融与多规模基准实验 | 船型: BP40-1068 ({len(slots)} 槽位) | 单次时限: {time_limit:.1f}s | Seed: {seed}")
    print("=" * 120)
    header = (
        f"{'规模':>4} | {'方法':<24} | {'翻箱DH':>6} | {'重压轻':>5} | {'压港倒箱':>6} | "
        f"{'GM(m)':>5} | {'|横倾|°':>6} | {'|纵倾|m':>6} | {'岸桥峰值':>6} | {'均衡度%':>7} | {'综合目标':>9} | {'耗时(ms)':>8}"
    )
    print(header)
    print("-" * 120)

    for idx, n_ctn in enumerate(scales):
        containers = generate_containers(seed=20261127 + idx * 101, count=n_ctn)
        res = compare_baseline_vs_optimized(
            slots, containers, time_limit_sec=time_limit, seed=seed, include_ablation=True
        )
        bm = res["baseline"]["metrics"]
        am = res["pure_alns"]["metrics"]
        om = res["optimized"]["metrics"]
        imp = res["improvements"]
        ab_gain = res["ablation_gains"]

        for label, m in (
            ("Baseline (Greedy)", bm),
            ("Pure ALNS/SA (无CP-SAT)", am),
            ("OR-Tools+ALNS/SA (完整)", om),
        ):
            print(
                f"{n_ctn:>4} | {label:<24} | {m['yard_dh']:>6} | {m['weight_inversions']:>5} | {m['pod_overstows']:>6} | "
                f"{m['gm']:>5.2f} | {abs(m['heel_deg']):>6.3f} | {abs(m['trim_m']):>6.3f} | "
                f"{m['crane_makespan']:>6} | {m['crane_balance_score']:>7.2f} | {m['objective_score']:>9.2f} | {m['solve_time_ms']:>8.1f}"
            )
        print(
            f"     -> vs Baseline: DH -{imp['yard_dh_reduction_pct']}% | 倒箱 -{imp['pod_overstows_reduction_pct']}% | "
            f"均衡 +{imp['crane_balance_gain_pts']}pts | 总目标 -{imp['objective_reduction_pct']}%  ||  "
            f"vs Pure ALNS (CP-SAT净增益): 岸桥峰值 -{ab_gain['crane_makespan_reduction']}箱 | 均衡 +{ab_gain['crane_balance_gain_pts']}pts | 总目标 -{ab_gain['obj_gain_over_pure_alns_pct']}%"
        )
        print("-" * 120)

        rows.append({
            "scale": n_ctn,
            "baseline": bm,
            "pure_alns": am,
            "optimized": om,
            "improvements": imp,
            "ablation_gains": ab_gain,
            "stage1_end_ms": res["stage1_end_ms"],
        })

    if export:
        out_dir = Path(__file__).resolve().parent
        json_path = out_dir / "benchmark_results.json"
        csv_path = out_dir / "benchmark_results.csv"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "scale", "method", "yard_dh", "weight_inversions", "pod_overstows",
                "floating", "reefer_violations", "kg_m", "gm_m", "abs_heel_deg",
                "abs_trim_m", "hold_avg_t", "deck_avg_t", "crane_makespan",
                "crane_balance_score", "objective_score", "solve_time_ms"
            ])
            for r in rows:
                for method, m in (
                    ("Baseline_Greedy", r["baseline"]),
                    ("Pure_ALNS_SA", r["pure_alns"]),
                    ("ORTools_CPSAT_ALNS_SA", r["optimized"]),
                ):
                    writer.writerow([
                        r["scale"], method, m["yard_dh"], m["weight_inversions"], m["pod_overstows"],
                        m["floating"], m["reefer_violations"], m["kg"], m["gm"], abs(m["heel_deg"]),
                        abs(m["trim_m"]), m["hold_avg_t"], m["deck_avg_t"], m["crane_makespan"],
                        m["crane_balance_score"], m["objective_score"], m["solve_time_ms"],
                    ])
        print(f"已导出三方消融实验结果至:\n  - {json_path}\n  - {csv_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PortStow 3-Way Ablation & Multi-Scale Benchmark")
    parser.add_argument("--time-limit", type=float, default=2.5, help="单次优化时间上限（秒），默认 2.5")
    parser.add_argument("--seed", type=int, default=42, help="随机种子，默认 42")
    parser.add_argument("--export", action="store_true", help="导出 benchmark_results.json 与 .csv")
    args = parser.parse_args()
    run_benchmark(time_limit=args.time_limit, seed=args.seed, export=args.export)
