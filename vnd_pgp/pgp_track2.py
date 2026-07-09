from __future__ import annotations

import random
from copy import deepcopy

from header.track2_instance import DAYS, END_OF_DAY_SLOTS, SLOTS_PER_DAY, Track2Instance
from vnd_pgp.evaluation_track2 import evaluate_solution
from vnd_pgp.incremental_state_track2 import IncrementalTrack2State
from vnd_pgp.neighborhoods_track2 import (
    best_improving_H,
    best_improving_N1,
    best_improving_N2,
    best_improving_ST,
    best_improving_TM,
)


def _student_day_soft(occupied: list[bool]) -> tuple[int, int]:
    # Returns (longintensive, single)
    consecutive = 0
    longintensive = 0
    count = 0
    for x in occupied:
        if x:
            count += 1
            consecutive += 1
            if consecutive >= 3:
                longintensive += 1
        else:
            consecutive = 0
    single = 1 if count == 1 else 0
    return longintensive, single


def _build_student_occupancy(instance: Track2Instance, assign: dict[int, tuple[int, int]]):
    occ = [[False] * instance.nostudents for _ in range(DAYS * SLOTS_PER_DAY)]
    for e, (slot, _) in assign.items():
        if slot < 0:
            continue
        for s in instance.students_of_event[e]:
            occ[slot][s] = True
    return occ


def compute_event_penalties(instance: Track2Instance, assign: dict[int, tuple[int, int]]) -> dict[int, float]:
    penalties = {e: 0.0 for e in assign.keys()}
    occupancy = _build_student_occupancy(instance, assign)

    for e, (slot, _) in assign.items():
        if slot < 0:
            penalties[e] += 100.0
            continue

        # End-of-day pressure
        if slot in END_OF_DAY_SLOTS:
            penalties[e] += 1.0

        day = slot // SLOTS_PER_DAY
        ds = day * SLOTS_PER_DAY

        # Contribution to student soft penalties by removal delta.
        delta_soft = 0.0
        for s in instance.students_of_event[e]:
            before = [occupancy[ds + t][s] for t in range(SLOTS_PER_DAY)]
            b_long, b_single = _student_day_soft(before)

            after = before[:]
            after[slot - ds] = False
            a_long, a_single = _student_day_soft(after)
            delta_soft += (b_long + b_single) - (a_long + a_single)

        penalties[e] += delta_soft

        # Precedence pressure: tight chains are expensive to keep fixed.
        for pred in instance.predecessors[e]:
            sp = assign[pred][0]
            if sp >= 0:
                gap = slot - sp
                if gap <= 1:
                    penalties[e] += 2.0
        for suc in instance.successors[e]:
            ss = assign[suc][0]
            if ss >= 0:
                gap = ss - slot
                if gap <= 1:
                    penalties[e] += 2.0

    return penalties


def _phase_penalties(
    instance: Track2Instance,
    assign: dict[int, tuple[int, int]],
    phase: str,
) -> dict[int, float]:
    penalties = compute_event_penalties(instance, assign)

    if phase == "distance":
        for e, (slot, _) in assign.items():
            if slot < 0:
                penalties[e] += 40.0 + 2.0 * len(instance.students_of_event[e])
            else:
                penalties[e] += 0.1 * len(instance.students_of_event[e])
    else:
        for e, (slot, _) in assign.items():
            if slot < 0:
                penalties[e] += 2.0
            if slot in END_OF_DAY_SLOTS:
                penalties[e] += 1.5

    return penalties


def penalty_guided_perturbation(
    instance: Track2Instance,
    feasible_pairs: dict[int, list[tuple[int, int]]],
    assign: dict[int, tuple[int, int]],
    current_cost: int,
    q: int = 30,
    eta: int = 8,
    phi: float = 3.0,
    phase: str = "distance",
    iteration: int = 0,
    tabu_until: dict[tuple[int, int], int] | None = None,
    tabu_tenure: int = 6,
    lock_distance: int | None = None,
    enable_h: bool = True,
):
    penalties = _phase_penalties(instance, assign, phase)
    ranked = sorted(penalties.items(), key=lambda kv: -kv[1])
    if not ranked:
        return assign, current_cost

    top = ranked[: min(q, len(ranked))]
    if not top:
        return assign, current_cost

    eids = [e for e, _ in top]

    weights = [1.0 / ((i + 1) ** phi) for i in range(len(eids))]
    total_w = sum(weights)
    weights = [w / total_w for w in weights]

    selected = random.choices(eids, weights=weights, k=min(eta, len(eids)))

    cand = deepcopy(assign)
    state = IncrementalTrack2State(instance, cand)
    moved_pairs: list[tuple[int, int]] = []
    for e in selected:
        choices = feasible_pairs[e]
        if not choices:
            continue

        old = cand[e]
        random.shuffle(choices)
        moved = False
        best_choice = None
        best_key = None
        for slot, room in choices:
            if cand[e] == (slot, room):
                continue

            if tabu_until is not None and iteration < tabu_until.get((e, slot), -1):
                continue

            # Keep room occupancy valid immediately for speed.
            occupied = {(s, r) for ee, (s, r) in cand.items() if ee != e and s >= 0 and r >= 0}
            if (slot, room) in occupied:
                continue

            key = state.simulate_move_key(e, slot, room)
            if best_key is None or (key.invalid_violations, key.distance_to_feasibility) < (
                best_key.invalid_violations,
                best_key.distance_to_feasibility,
            ):
                best_key = key
                best_choice = (slot, room)

        if best_choice is not None:
            slot, room = best_choice
            cand[e] = (slot, room)
            state.apply_move(e, slot, room)
            moved = True
            moved_pairs.append((e, slot))

        if not moved:
            cand[e] = old

    # Phase-aware local recovery after perturbation.
    cand, cand_cost = best_improving_N1(instance, feasible_pairs, cand, current_cost, max_move_trials=300, max_swap_trials=200)
    cand, cand_cost = best_improving_TM(instance, feasible_pairs, cand, cand_cost, max_trials=500)
    cand, cand_cost = best_improving_ST(instance, cand, cand_cost, max_trials=90)
    if phase == "distance" and enable_h:
        cand, cand_cost = best_improving_H(instance, feasible_pairs, cand, cand_cost, k_sets=4, block_size=12)
    cand, cand_cost = best_improving_N2(instance, feasible_pairs, cand, cand_cost, iterations=80)

    if lock_distance is not None:
        _, cand_hs, _ = evaluate_solution(instance, cand)
        if cand_hs.distance_to_feasibility > lock_distance:
            return assign, current_cost

    if cand_cost < current_cost:
        if tabu_until is not None:
            for key in moved_pairs:
                tabu_until[key] = iteration + tabu_tenure
        return cand, cand_cost
    return assign, current_cost
