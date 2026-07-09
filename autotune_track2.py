from __future__ import annotations

import argparse
import csv
import itertools
import json
import random
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

from header.track2_instance import Track2Instance
from main_track2 import run_solver
from vnd_pgp.evaluation_track2 import evaluate_solution


@dataclass
class RunResult:
    instance: str
    seed: int
    config_id: int
    invalid: int
    distance: int
    soft: int
    total: int
    feasible: bool
    elapsed_sec: float


@dataclass
class ConfigSummary:
    config_id: int
    params: dict
    runs: int
    mean_invalid: float
    mean_distance: float
    mean_soft: float
    mean_total: float
    feasible_rate: float


def parse_csv_values(raw: str, cast):
    values = []
    for token in raw.split(","):
        token = token.strip()
        if token:
            values.append(cast(token))
    return values


def build_config_grid(args) -> list[dict]:
    grid = list(
        itertools.product(
            parse_csv_values(args.vnd_rounds, int),
            parse_csv_values(args.phase_split, float),
            parse_csv_values(args.tabu_tenure, int),
            parse_csv_values(args.h_trigger_interval, int),
            parse_csv_values(args.sideways_limit, int),
            parse_csv_values(args.sideways_prob, float),
            parse_csv_values(args.sa_alpha, float),
            parse_csv_values(args.sa_t0, float),
        )
    )

    configs: list[dict] = []
    for vals in grid:
        (
            vnd_rounds,
            phase_split,
            tabu_tenure,
            h_trigger_interval,
            sideways_limit,
            sideways_prob,
            sa_alpha,
            sa_t0,
        ) = vals
        configs.append(
            {
                "vnd_rounds": vnd_rounds,
                "phase_split": phase_split,
                "tabu_tenure": tabu_tenure,
                "h_trigger_interval": h_trigger_interval,
                "sideways_limit": sideways_limit,
                "sideways_prob": sideways_prob,
                "sa_alpha": sa_alpha,
                "sa_t0": sa_t0,
            }
        )

    if args.max_configs > 0 and len(configs) > args.max_configs:
        rng = random.Random(args.grid_seed)
        rng.shuffle(configs)
        configs = configs[: args.max_configs]

    return configs


def collect_instances(instance_args: list[str]) -> list[Path]:
    files: list[Path] = []
    for item in instance_args:
        p = Path(item)
        if p.exists() and p.is_file() and p.suffix == ".tim":
            files.append(p)
            continue

        matches = sorted(Path(".").glob(item))
        files.extend([m for m in matches if m.is_file() and m.suffix == ".tim"])

    unique = sorted({f.resolve() for f in files})
    return [Path(x) for x in unique]


def summarize_config(config_id: int, params: dict, runs: Iterable[RunResult]) -> ConfigSummary:
    rows = list(runs)
    n = len(rows)
    if n == 0:
        return ConfigSummary(
            config_id=config_id,
            params=params,
            runs=0,
            mean_invalid=1e9,
            mean_distance=1e9,
            mean_soft=1e9,
            mean_total=1e18,
            feasible_rate=0.0,
        )

    mean_invalid = sum(r.invalid for r in rows) / n
    mean_distance = sum(r.distance for r in rows) / n
    mean_soft = sum(r.soft for r in rows) / n
    mean_total = sum(r.total for r in rows) / n
    feasible_rate = sum(1 for r in rows if r.feasible) / n

    return ConfigSummary(
        config_id=config_id,
        params=params,
        runs=n,
        mean_invalid=mean_invalid,
        mean_distance=mean_distance,
        mean_soft=mean_soft,
        mean_total=mean_total,
        feasible_rate=feasible_rate,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-tune ITC-2007 Track 2 solver parameters")
    parser.add_argument(
        "--instances",
        nargs="+",
        default=["data/itc2007_track2/comp-2007-2-1.tim"],
        help="List of .tim paths or glob patterns",
    )
    parser.add_argument("--per_run_time", type=int, default=30, help="Seconds per run")
    parser.add_argument("--cp_init_limit", type=int, default=5, help="CP-SAT init seconds")
    parser.add_argument("--seeds", default="11,22", help="Comma-separated seeds")

    parser.add_argument("--vnd_rounds", default="3,4")
    parser.add_argument("--phase_split", default="0.45,0.55")
    parser.add_argument("--tabu_tenure", default="8,12")
    parser.add_argument("--h_trigger_interval", default="5,8")
    parser.add_argument("--sideways_limit", default="12,20")
    parser.add_argument("--sideways_prob", default="0.25,0.35")
    parser.add_argument("--sa_alpha", default="0.97,0.98")
    parser.add_argument("--sa_t0", default="4.0,6.0")

    parser.add_argument("--max_configs", type=int, default=24, help="Sample cap from full Cartesian grid")
    parser.add_argument("--grid_seed", type=int, default=123, help="Sampling seed for config subsampling")
    parser.add_argument("--output_dir", default="output/tuning", help="Directory for tuning outputs")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    instances = collect_instances(args.instances)
    if not instances:
        raise FileNotFoundError("No .tim instances found from --instances patterns")

    seeds = parse_csv_values(args.seeds, int)
    if not seeds:
        raise ValueError("No seeds parsed from --seeds")

    configs = build_config_grid(args)
    if not configs:
        raise ValueError("No configs generated from parameter grid")

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    all_run_rows: list[RunResult] = []
    summaries: list[ConfigSummary] = []

    print(f"[TUNE] instances={len(instances)} seeds={len(seeds)} configs={len(configs)}")

    for i, cfg in enumerate(configs):
        cfg_rows: list[RunResult] = []
        print(f"[CFG] {i + 1}/{len(configs)} params={cfg}")

        for inst_path in instances:
            instance = Track2Instance.from_tim(str(inst_path))

            for seed in seeds:
                best_assign, best_cost, feasible, meta = run_solver(
                    instance=instance,
                    time_limit=args.per_run_time,
                    cp_init_limit=args.cp_init_limit,
                    vnd_rounds=cfg["vnd_rounds"],
                    q=30,
                    eta_min=4,
                    eta_max=16,
                    phi=3.0,
                    phase_split=cfg["phase_split"],
                    tabu_tenure=cfg["tabu_tenure"],
                    h_trigger_interval=cfg["h_trigger_interval"],
                    sideways_limit=cfg["sideways_limit"],
                    sideways_prob=cfg["sideways_prob"],
                    sa_alpha=cfg["sa_alpha"],
                    sa_t0=cfg["sa_t0"],
                    use_coloring_bootstrap=True,
                    seed=seed,
                    verbose=False,
                )

                _, hs, ss = evaluate_solution(instance, best_assign)
                row = RunResult(
                    instance=str(inst_path),
                    seed=seed,
                    config_id=i,
                    invalid=hs.invalid_violations,
                    distance=hs.distance_to_feasibility,
                    soft=ss.total,
                    total=best_cost,
                    feasible=feasible,
                    elapsed_sec=meta["elapsed_sec"],
                )
                cfg_rows.append(row)
                all_run_rows.append(row)

                if args.verbose:
                    print(
                        f"  [RUN] instance={inst_path.name} seed={seed} "
                        f"invalid={row.invalid} dist={row.distance} soft={row.soft}"
                    )

        summary = summarize_config(i, cfg, cfg_rows)
        summaries.append(summary)

        print(
            f"  [CFG-RES] mean_invalid={summary.mean_invalid:.2f} "
            f"mean_distance={summary.mean_distance:.2f} mean_soft={summary.mean_soft:.2f} "
            f"feasible_rate={summary.feasible_rate:.2%}"
        )

    summaries.sort(key=lambda s: (s.mean_invalid, s.mean_distance, s.mean_soft, s.mean_total))

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = out_dir / f"autotune_runs_{stamp}.csv"
    json_path = out_dir / f"autotune_summary_{stamp}.json"

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "instance",
                "seed",
                "config_id",
                "invalid",
                "distance",
                "soft",
                "total",
                "feasible",
                "elapsed_sec",
            ],
        )
        writer.writeheader()
        for row in all_run_rows:
            writer.writerow(asdict(row))

    payload = {
        "instances": [str(p) for p in instances],
        "seeds": seeds,
        "configs_tested": len(configs),
        "top_configs": [
            {
                "rank": idx + 1,
                "config_id": s.config_id,
                "params": s.params,
                "runs": s.runs,
                "mean_invalid": s.mean_invalid,
                "mean_distance": s.mean_distance,
                "mean_soft": s.mean_soft,
                "mean_total": s.mean_total,
                "feasible_rate": s.feasible_rate,
            }
            for idx, s in enumerate(summaries[:10])
        ],
    }
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print("\n=== Top 5 Configs ===")
    for idx, s in enumerate(summaries[:5]):
        print(
            f"#{idx + 1} cfg={s.config_id} invalid={s.mean_invalid:.2f} "
            f"distance={s.mean_distance:.2f} soft={s.mean_soft:.2f} params={s.params}"
        )

    print(f"\n[TUNE] Run-level CSV: {csv_path}")
    print(f"[TUNE] Summary JSON: {json_path}")


if __name__ == "__main__":
    main()
