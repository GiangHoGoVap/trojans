from __future__ import annotations

import argparse
import random
import time
import math
from copy import deepcopy
from collections import defaultdict

from header.track2_instance import Track2Instance
from vnd_pgp.cp_sat_track2 import CPSATTrack2Solver
from vnd_pgp.evaluation_track2 import check_feasible_all, evaluate_solution, objective_key
from vnd_pgp.neighborhoods_track2 import intensify_vnd_once
from vnd_pgp.pgp_track2 import penalty_guided_perturbation
from vnd_pgp.utils_track2 import assign_rooms_for_slot


def write_solution_sln(assign: dict[int, tuple[int, int]], out_path: str) -> None:
    with open(out_path, "w", encoding="utf-8") as f:
        for e in range(len(assign)):
            slot, room = assign[e]
            f.write(f"{slot} {room}\n")


def print_summary_like_validator(instance: Track2Instance, assign: dict[int, tuple[int, int]]) -> None:
    _, hs, ss = evaluate_solution(instance, assign, hard_penalty_weight=1_000_000)

    print("\n=== Validator-like Summary ===")
    print(f"Number of unsuitable rooms = {hs.unsuitable_rooms}")
    print(f"Number of unsuitable slots = {hs.unsuitable_slots}")
    print(f"Number of ordering problems = {hs.ordering_problems}")
    print(f"Number of student clashes = {hs.student_clashes}")
    print(f"Number of room clashes = {hs.room_clashes}")
    if hs.unsuitable_rooms + hs.unsuitable_slots + hs.ordering_problems + hs.student_clashes + hs.room_clashes > 0:
        print("***This solution file does not give a valid timetable***")

    print(f"\nNumber of unplaced events = {hs.unplaced}")
    print(f"Distance to feasibility = {hs.distance_to_feasibility}")

    print(f"\nPenalty for students having three or more events in a row = {ss.longintensive}")
    print(f"Penalty for students having single events on a day = {ss.single}")
    print(f"Penalty for students having end of day events = {ss.endofday}")
    print(f"\nTotal soft constraint penalty = {ss.total}\n")


def greedy_initial_assignment(instance: Track2Instance, feasible_pairs: dict[int, list[tuple[int, int]]]) -> dict[int, tuple[int, int]]:
    assign: dict[int, tuple[int, int]] = {e: (-1, -1) for e in range(instance.noevents)}
    occupied_rooms: set[tuple[int, int]] = set()
    occupied_student_slot: set[tuple[int, int]] = set()

    # Most constrained events first.
    events = sorted(range(instance.noevents), key=lambda e: len(feasible_pairs[e]))

    for e in events:
        placed = False
        candidates = feasible_pairs[e][:]
        random.shuffle(candidates)
        for slot, room in candidates:
            if (slot, room) in occupied_rooms:
                continue

            clash = False
            for s in instance.students_of_event[e]:
                if (slot, s) in occupied_student_slot:
                    clash = True
                    break
            if clash:
                continue

            # Fast precedence filter against already placed neighbors.
            ok = True
            for pred in instance.predecessors[e]:
                sp, _ = assign[pred]
                if sp >= 0 and slot <= sp:
                    ok = False
                    break
            if not ok:
                continue
            for suc in instance.successors[e]:
                ss, _ = assign[suc]
                if ss >= 0 and slot >= ss:
                    ok = False
                    break
            if not ok:
                continue

            assign[e] = (slot, room)
            occupied_rooms.add((slot, room))
            for s in instance.students_of_event[e]:
                occupied_student_slot.add((slot, s))
            placed = True
            break

        if not placed:
            assign[e] = (-1, -1)

    return assign


def coloring_bootstrap_assignment(instance: Track2Instance) -> dict[int, tuple[int, int]]:
    assign: dict[int, tuple[int, int]] = {e: (-1, -1) for e in range(instance.noevents)}
    events = sorted(
        range(instance.noevents),
        key=lambda e: (
            len(instance.students_of_event[e]),
            len(instance.predecessors[e]) + len(instance.successors[e]),
        ),
        reverse=True,
    )

    slot_events: dict[int, list[int]] = defaultdict(list)

    for e in events:
        candidate_slots = [slot for slot in range(45) if instance.event_available(e, slot)]
        if not candidate_slots:
            assign[e] = (-1, -1)
            continue

        best_slot = None
        best_score = None

        for slot in candidate_slots:
            student_conflicts = 0
            for other in slot_events[slot]:
                if set(instance.students_of_event[e]).intersection(instance.students_of_event[other]):
                    student_conflicts += 1

            precedence_viol = 0
            for p in instance.predecessors[e]:
                sp = assign[p][0]
                if sp >= 0 and slot <= sp:
                    precedence_viol += 1
            for s in instance.successors[e]:
                ss = assign[s][0]
                if ss >= 0 and slot >= ss:
                    precedence_viol += 1

            crowd = len(slot_events[slot])
            score = (student_conflicts, precedence_viol, crowd)
            if best_score is None or score < best_score:
                best_score = score
                best_slot = slot

        if best_slot is None:
            assign[e] = (-1, -1)
            continue

        assign[e] = (best_slot, -1)
        slot_events[best_slot].append(e)

    # Room completion from coloring by repeated matching + ejection.
    for slot in range(45):
        events_in_slot = [e for e, (s, _) in assign.items() if s == slot]
        if not events_in_slot:
            continue

        work = events_in_slot[:]
        while work:
            matched = assign_rooms_for_slot(instance, slot, work)
            if matched.success:
                for e in work:
                    assign[e] = (slot, matched.assignment[e])
                break

            victim = min(
                work,
                key=lambda e: (
                    len(instance.students_of_event[e]),
                    len(instance.predecessors[e]) + len(instance.successors[e]),
                ),
            )
            assign[victim] = (-1, -1)
            work.remove(victim)

    return assign


def run_solver(
    instance: Track2Instance,
    time_limit: int = 600,
    cp_init_limit: int = 120,
    vnd_rounds: int = 8,
    q: int = 30,
    eta_min: int = 4,
    eta_max: int = 16,
    phi: float = 3.0,
    phase_split: float = 0.65,
    tabu_tenure: int = 6,
    h_trigger_interval: int = 4,
    sideways_limit: int = 14,
    sideways_prob: float = 0.35,
    sa_alpha: float = 0.97,
    sa_t0: float = 6.0,
    use_coloring_bootstrap: bool = True,
    seed: int = 42,
    verbose: bool = False,
):
    random.seed(seed)

    cpsat = CPSATTrack2Solver(instance)
    cp_stage = "cp-sat"

    if verbose:
        print("[STAGE] CP-SAT initialization")

    assign, _, status = cpsat.solve(time_limit_sec=cp_init_limit, allow_unplaced=False, verbose=verbose)
    if assign is None:
        # Robust fallback for very hard/unsat cases.
        cp_stage = "cp-sat-with-unplaced"
        assign, _, status = cpsat.solve(time_limit_sec=cp_init_limit, allow_unplaced=True, verbose=verbose)
        if assign is None:
            cp_stage = "greedy-fallback"
            if verbose:
                print("[WARN] CP-SAT failed; falling back to greedy initialization")
            assign = greedy_initial_assignment(instance, cpsat.feasible_pairs)

    if use_coloring_bootstrap:
        color_assign = coloring_bootstrap_assignment(instance)
        if objective_key(instance, color_assign) < objective_key(instance, assign):
            assign = color_assign
            cp_stage = f"{cp_stage}+coloring"

    init_total, init_hs, init_ss = evaluate_solution(instance, assign)
    init_feasible = check_feasible_all(instance, assign)
    print(
        f"[INIT] stage={cp_stage} total={init_total} feasible={init_feasible} "
        f"invalid_hard={init_hs.invalid_violations} unplaced={init_hs.unplaced} "
        f"distance={init_hs.distance_to_feasibility} soft={init_ss.total}"
    )

    best_assign = deepcopy(assign)
    best_cost, best_hs, best_ss = evaluate_solution(instance, best_assign)

    # Initial intensification.
    if verbose:
        print("[STAGE] Initial VND intensification")

    cur_assign, cur_cost = intensify_vnd_once(
        instance,
        cpsat.feasible_pairs,
        best_assign,
        max_rounds=vnd_rounds,
        phase="distance",
        enable_h=True,
    )
    if cur_cost < best_cost:
        best_assign = deepcopy(cur_assign)
        best_cost, best_hs, best_ss = evaluate_solution(instance, best_assign)
        print(f"[IMPROVE] stage=initial-vnd total={best_cost} delta={best_cost - init_total:+}")

    if verbose:
        print(f"[POST-VND] total={best_cost}")

    start = time.time()
    stagnation = 0
    eta = eta_min
    iters = 0
    improve_count = 0
    phase_changes = 0
    tabu_until: dict[tuple[int, int], int] = {}
    current_phase = "distance"
    non_improving = 0
    sideways_count = 0
    current_assign = deepcopy(best_assign)
    current_cost = best_cost
    _, current_hs, current_ss = evaluate_solution(instance, current_assign)
    tau = sa_t0

    while time.time() - start < time_limit:
        iters += 1
        elapsed_ratio = (time.time() - start) / max(1.0, float(time_limit))
        prev_phase = current_phase
        if best_hs.invalid_violations > 0:
            current_phase = "distance"
        elif best_hs.distance_to_feasibility > 0 and elapsed_ratio < phase_split:
            current_phase = "distance"
        else:
            current_phase = "soft"

        if current_phase != prev_phase:
            phase_changes += 1
            if verbose:
                print(
                    f"[PHASE] iter={iters} switched_to={current_phase} "
                    f"distance={best_hs.distance_to_feasibility} soft={best_ss.total}"
                )

        phase_q = q + 10 if current_phase == "distance" else max(12, q - 8)
        phase_eta = min(eta_max, eta + 2) if current_phase == "distance" else max(eta_min, eta - 1)
        lock_distance = best_hs.distance_to_feasibility if current_phase == "soft" else None
        enable_h = non_improving >= h_trigger_interval

        pert_assign, pert_cost = penalty_guided_perturbation(
            instance,
            cpsat.feasible_pairs,
            current_assign,
            current_cost,
            q=phase_q,
            eta=phase_eta,
            phi=phi,
            phase=current_phase,
            iteration=iters,
            tabu_until=tabu_until,
            tabu_tenure=tabu_tenure,
            lock_distance=lock_distance,
            enable_h=enable_h,
        )

        if verbose and pert_cost < best_cost:
            print(f"[PERTURB] iter={iters} improved_to={pert_cost} delta={pert_cost - best_cost:+}")

        cand_assign, cand_cost = intensify_vnd_once(
            instance,
            cpsat.feasible_pairs,
            pert_assign,
            max_rounds=max(4, vnd_rounds // 2),
            phase=current_phase,
            enable_h=enable_h,
        )

        cand_total, cand_hs, cand_ss = evaluate_solution(instance, cand_assign)

        accepted_current = False
        if cand_total < current_cost:
            accepted_current = True
            sideways_count = 0
        elif current_phase == "distance" and cand_total == current_cost and sideways_count < sideways_limit:
            if random.random() < sideways_prob:
                accepted_current = True
                sideways_count += 1
        elif current_phase == "soft" and cand_hs.distance_to_feasibility <= best_hs.distance_to_feasibility:
            delta_soft = cand_ss.total - current_ss.total
            if delta_soft <= 0:
                accepted_current = True
            else:
                prob = math.exp(-float(delta_soft) / max(0.01, tau))
                if random.random() < prob:
                    accepted_current = True

        if accepted_current:
            current_assign = deepcopy(cand_assign)
            current_cost = cand_total
            current_hs = cand_hs
            current_ss = cand_ss
            if current_phase == "soft":
                tau = max(0.05, tau * sa_alpha)

        if cand_total < best_cost:
            prev = best_cost
            best_assign = deepcopy(cand_assign)
            best_cost = cand_total
            best_hs = cand_hs
            best_ss = cand_ss
            stagnation = 0
            eta = eta_min
            improve_count += 1
            non_improving = 0
            print(
                f"[IMPROVE] iter={iters} total={best_cost} delta={best_cost - prev:+} "
                f"improvements={improve_count} phase={current_phase} "
                f"distance={best_hs.distance_to_feasibility} soft={best_ss.total}"
            )
        else:
            non_improving += 1
            stagnation += 1
            if stagnation >= 4:
                eta = min(eta + 2, eta_max)
                if verbose:
                    print(f"[ADAPT] iter={iters} stagnation={stagnation} eta={eta}")

        if best_cost == 0:
            break

    feasible = check_feasible_all(instance, best_assign)
    elapsed = time.time() - start
    return best_assign, best_cost, feasible, {
        "iterations": iters,
        "improvements": improve_count,
        "elapsed_sec": elapsed,
        "phase_changes": phase_changes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ITC 2007 Track 2 solver: CP-SAT initialization + VND + Penalty-Guided Perturbation"
    )
    parser.add_argument("input_file", help="Path to Track 2 .tim instance")
    parser.add_argument("output_file", help="Path to output .sln solution")
    parser.add_argument("--time_limit", type=int, default=600, help="Total search time in seconds")
    parser.add_argument("--cp_init_limit", type=int, default=120, help="CP-SAT initialization time in seconds")
    parser.add_argument("--vnd_rounds", type=int, default=8, help="VND rounds per intensification phase")
    parser.add_argument("--q", type=int, default=30, help="Top penalized events considered by PGP")
    parser.add_argument("--eta_min", type=int, default=4, help="Minimum perturbation strength")
    parser.add_argument("--eta_max", type=int, default=16, help="Maximum perturbation strength")
    parser.add_argument("--phi", type=float, default=3.0, help="Rank exponent for PGP sampling")
    parser.add_argument(
        "--phase_split",
        type=float,
        default=0.65,
        help="Fraction of time for distance-focused phase before soft-focused phase",
    )
    parser.add_argument("--tabu_tenure", type=int, default=6, help="Tabu tenure in perturbation iterations")
    parser.add_argument("--h_trigger_interval", type=int, default=4, help="Trigger H-like move after this many non-improving iterations")
    parser.add_argument("--sideways_limit", type=int, default=14, help="Max consecutive sideways accepts in distance phase")
    parser.add_argument("--sideways_prob", type=float, default=0.35, help="Acceptance probability for sideways moves in distance phase")
    parser.add_argument("--sa_alpha", type=float, default=0.97, help="Geometric cooling factor for phase-2 SA")
    parser.add_argument("--sa_t0", type=float, default=6.0, help="Initial SA temperature for phase 2")
    parser.add_argument("--no_coloring_bootstrap", action="store_true", help="Disable coloring-relaxation bootstrap initializer")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--verbose", action="store_true", help="Enable detailed logs")
    args = parser.parse_args()

    instance = Track2Instance.from_tim(args.input_file)
    if instance.parse_warning:
        print(f"[WARN] {instance.parse_warning}")
    best_assign, best_cost, feasible, meta = run_solver(
        instance=instance,
        time_limit=args.time_limit,
        cp_init_limit=args.cp_init_limit,
        vnd_rounds=args.vnd_rounds,
        q=args.q,
        eta_min=args.eta_min,
        eta_max=args.eta_max,
        phi=args.phi,
        phase_split=args.phase_split,
        tabu_tenure=args.tabu_tenure,
        h_trigger_interval=args.h_trigger_interval,
        sideways_limit=args.sideways_limit,
        sideways_prob=args.sideways_prob,
        sa_alpha=args.sa_alpha,
        sa_t0=args.sa_t0,
        use_coloring_bootstrap=(not args.no_coloring_bootstrap),
        seed=args.seed,
        verbose=args.verbose,
    )

    write_solution_sln(best_assign, args.output_file)
    print(f"Best cost: {best_cost}")
    print(f"Feasible: {feasible}")
    print(
        f"Search summary: iterations={meta['iterations']}, improvements={meta['improvements']}, "
        f"phase_changes={meta['phase_changes']}, elapsed={meta['elapsed_sec']:.2f}s"
    )
    print_summary_like_validator(instance, best_assign)


if __name__ == "__main__":
    main()
