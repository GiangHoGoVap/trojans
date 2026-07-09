from __future__ import annotations

import random
from collections import defaultdict
from copy import deepcopy

from header.track2_instance import SLOTS_PER_WEEK, Track2Instance
from vnd_pgp.evaluation_track2 import evaluate_solution
from vnd_pgp.utils_track2 import (
    assign_rooms_for_slot,
    build_event_conflict_graph,
    find_connected_components,
    repair_rooms_for_slots,
)


def _period_events(assign: dict[int, tuple[int, int]]) -> dict[int, list[int]]:
    pe: dict[int, list[int]] = defaultdict(list)
    for e, (slot, _) in assign.items():
        if slot >= 0:
            pe[slot].append(e)
    return pe


def _first_free_suitable_room(
    instance: Track2Instance,
    assign: dict[int, tuple[int, int]],
    event: int,
    slot: int,
) -> int | None:
    occupied = {room for e2, (s2, room) in assign.items() if e2 != event and s2 == slot}
    for room in range(instance.norooms):
        if room in occupied:
            continue
        if instance.room_suitable(event, room):
            return room
    return None


def _repair_slot_with_ejection(
    instance: Track2Instance,
    cand: dict[int, tuple[int, int]],
    slot: int,
    protected_event: int,
) -> bool:
    events_in_slot = [e for e, (p, _) in cand.items() if p == slot]
    if not events_in_slot:
        return True

    while True:
        matched = assign_rooms_for_slot(instance, slot, events_in_slot)
        if matched.success:
            for e in events_in_slot:
                cand[e] = (slot, matched.assignment[e])
            return True

        removable = [e for e in events_in_slot if e != protected_event]
        if not removable:
            return False

        # Eject low-impact events first (few students, fewer precedence links).
        victim = min(
            removable,
            key=lambda e: (
                len(instance.students_of_event[e]),
                len(instance.predecessors[e]) + len(instance.successors[e]),
            ),
        )
        cand[victim] = (-1, -1)
        events_in_slot.remove(victim)


def _has_precedence_edge(instance: Track2Instance, a: int, b: int) -> bool:
    return (b in instance.predecessors[a]) or (a in instance.predecessors[b])


def _pick_h_block(
    instance: Track2Instance,
    assign: dict[int, tuple[int, int]],
    max_events: int,
) -> list[int]:
    slot_load: dict[int, int] = defaultdict(int)
    for _, (slot, _) in assign.items():
        if slot >= 0:
            slot_load[slot] += 1

    def score(e: int) -> tuple[int, int, int]:
        slot, _ = assign[e]
        unplaced = 1 if slot < 0 else 0
        crowd = slot_load.get(slot, 0) if slot >= 0 else 0
        return (
            unplaced,
            crowd,
            len(instance.predecessors[e]) + len(instance.successors[e]),
        )

    ordered = sorted(assign.keys(), key=score, reverse=True)

    chosen: list[int] = []
    used_slots: set[int] = set()
    for e in ordered:
        slot, _ = assign[e]
        if slot >= 0 and slot in used_slots:
            continue

        ok = True
        for x in chosen:
            if _has_precedence_edge(instance, e, x):
                ok = False
                break
        if not ok:
            continue

        chosen.append(e)
        if slot >= 0:
            used_slots.add(slot)
        if len(chosen) >= max_events:
            break

    return chosen


def best_improving_N1(
    instance: Track2Instance,
    feasible_pairs: dict[int, list[tuple[int, int]]],
    assign: dict[int, tuple[int, int]],
    current_cost: int,
    max_move_trials: int = 1200,
    max_swap_trials: int = 1000,
):
    best_cost = current_cost
    best_candidate = None

    events = list(assign.keys())
    random.shuffle(events)

    # Single-event move.
    trials = 0
    for e in events:
        if trials >= max_move_trials:
            break
        old_slot, old_room = assign[e]

        candidates = feasible_pairs[e]
        random.shuffle(candidates)
        for slot, _ in candidates:
            if trials >= max_move_trials:
                break
            trials += 1

            if slot == old_slot:
                continue

            room = _first_free_suitable_room(instance, assign, e, slot)
            if room is None:
                continue

            cand = dict(assign)
            cand[e] = (slot, room)

            cand_cost, _, _ = evaluate_solution(instance, cand)
            if cand_cost < best_cost:
                best_cost = cand_cost
                best_candidate = cand

    # Swap two events slots with room repair.
    all_pairs = [(events[i], events[j]) for i in range(len(events)) for j in range(i + 1, len(events))]
    random.shuffle(all_pairs)
    for idx, (a, b) in enumerate(all_pairs):
        if idx >= max_swap_trials:
            break

        sa, _ = assign[a]
        sb, _ = assign[b]
        if sa == sb:
            continue
        if not instance.event_available(a, sb) or not instance.event_available(b, sa):
            continue

        cand = dict(assign)
        cand[a] = (sb, cand[a][1])
        cand[b] = (sa, cand[b][1])

        repaired = repair_rooms_for_slots(instance, cand, [sa, sb])
        if repaired is None:
            continue

        cand_cost, _, _ = evaluate_solution(instance, repaired)
        if cand_cost < best_cost:
            best_cost = cand_cost
            best_candidate = repaired

    if best_candidate is None:
        return assign, current_cost
    return best_candidate, best_cost


def best_improving_N2(
    instance: Track2Instance,
    feasible_pairs: dict[int, list[tuple[int, int]]],
    assign: dict[int, tuple[int, int]],
    current_cost: int,
    iterations: int = 250,
):
    best_assign = None
    best_cost = current_cost
    graph = build_event_conflict_graph(instance)

    period_events = _period_events(assign)
    active_slots = [slot for slot, es in period_events.items() if es]
    if len(active_slots) < 2:
        return assign, current_cost

    for _ in range(iterations):
        s1, s2 = random.sample(active_slots, 2)
        nodes = set(period_events[s1]) | set(period_events[s2])
        if len(nodes) < 2:
            continue

        components = find_connected_components(graph, nodes)
        if not components:
            continue

        comp = random.choice(components)
        cand = dict(assign)

        for e in comp:
            slot, room = cand[e]
            if slot == s1:
                cand[e] = (s2, room)
            elif slot == s2:
                cand[e] = (s1, room)

        # Availability check before expensive repair.
        feasible = True
        for e in comp:
            slot, _ = cand[e]
            if not instance.event_available(e, slot):
                feasible = False
                break
        if not feasible:
            continue

        repaired = repair_rooms_for_slots(instance, cand, [s1, s2])
        if repaired is None:
            continue

        cand_cost, _, _ = evaluate_solution(instance, repaired)
        if cand_cost < best_cost:
            best_cost = cand_cost
            best_assign = repaired

    if best_assign is None:
        return assign, current_cost
    return best_assign, best_cost


def best_improving_TM(
    instance: Track2Instance,
    feasible_pairs: dict[int, list[tuple[int, int]]],
    assign: dict[int, tuple[int, int]],
    current_cost: int,
    max_trials: int = 1400,
):
    # T+M: translate one event to another timeslot, then repair rooms by matching.
    best_cost = current_cost
    best_candidate = None

    events = list(assign.keys())
    random.shuffle(events)

    trials = 0
    for e in events:
        if trials >= max_trials:
            break

        old_slot, old_room = assign[e]
        candidate_slots = sorted({slot for slot, _ in feasible_pairs[e]})
        random.shuffle(candidate_slots)

        for slot in candidate_slots:
            if trials >= max_trials:
                break
            trials += 1

            if slot == old_slot:
                continue

            cand = dict(assign)
            cand[e] = (slot, old_room)

            if not _repair_slot_with_ejection(instance, cand, slot, e):
                continue

            if old_slot >= 0:
                repaired_old = repair_rooms_for_slots(instance, cand, [old_slot])
                if repaired_old is None:
                    continue
                cand = repaired_old

            cand_cost, _, _ = evaluate_solution(instance, cand)
            if cand_cost < best_cost:
                best_cost = cand_cost
                best_candidate = cand

    if best_candidate is None:
        return assign, current_cost
    return best_candidate, best_cost


def best_improving_ST(
    instance: Track2Instance,
    assign: dict[int, tuple[int, int]],
    current_cost: int,
    max_trials: int = 220,
):
    # ST: swap two timeslots, then repair both slots by matching.
    best_cost = current_cost
    best_candidate = None

    period_events = _period_events(assign)
    active_slots = [slot for slot, es in period_events.items() if es]
    if len(active_slots) < 2:
        return assign, current_cost

    pairs = [(active_slots[i], active_slots[j]) for i in range(len(active_slots)) for j in range(i + 1, len(active_slots))]
    random.shuffle(pairs)

    for idx, (s1, s2) in enumerate(pairs):
        if idx >= max_trials:
            break

        cand = dict(assign)
        e1 = period_events.get(s1, [])
        e2 = period_events.get(s2, [])

        feasible = True
        for e in e1:
            if not instance.event_available(e, s2):
                feasible = False
                break
        if not feasible:
            continue
        for e in e2:
            if not instance.event_available(e, s1):
                feasible = False
                break
        if not feasible:
            continue

        for e in e1:
            cand[e] = (s2, cand[e][1])
        for e in e2:
            cand[e] = (s1, cand[e][1])

        repaired = repair_rooms_for_slots(instance, cand, [s1, s2])
        if repaired is None:
            continue

        cand_cost, _, _ = evaluate_solution(instance, repaired)
        if cand_cost < best_cost:
            best_cost = cand_cost
            best_candidate = repaired

    if best_candidate is None:
        return assign, current_cost
    return best_candidate, best_cost


def best_improving_H(
    instance: Track2Instance,
    feasible_pairs: dict[int, list[tuple[int, int]]],
    assign: dict[int, tuple[int, int]],
    current_cost: int,
    k_sets: int = 10,
    block_size: int = 16,
):
    # H-like restricted large move: reassign a precedence-independent event block.
    best_cost = current_cost
    best_candidate = None

    for _ in range(k_sets):
        block = _pick_h_block(instance, assign, max_events=block_size)
        if len(block) < 4:
            continue

        base = dict(assign)
        old_slots: set[int] = set()
        for e in block:
            slot, _ = base[e]
            if slot >= 0:
                old_slots.add(slot)
            base[e] = (-1, -1)

        order = sorted(block, key=lambda e: len(instance.students_of_event[e]), reverse=True)
        for e in order:
            candidate_slots = sorted({slot for slot, _ in feasible_pairs[e]})
            random.shuffle(candidate_slots)
            candidate_slots = candidate_slots[: min(24, len(candidate_slots))]

            local_best = None
            local_best_cost = None

            for slot in candidate_slots:
                cand = dict(base)
                cand[e] = (slot, -1)

                if not _repair_slot_with_ejection(instance, cand, slot, e):
                    continue

                cand_cost, _, _ = evaluate_solution(instance, cand)
                if local_best_cost is None or cand_cost < local_best_cost:
                    local_best = cand
                    local_best_cost = cand_cost

            if local_best is not None:
                base = local_best

        if old_slots:
            repaired_old = repair_rooms_for_slots(instance, base, sorted(old_slots))
            if repaired_old is not None:
                base = repaired_old

        cand_cost, _, _ = evaluate_solution(instance, base)
        if cand_cost < best_cost:
            best_cost = cand_cost
            best_candidate = base

    if best_candidate is None:
        return assign, current_cost
    return best_candidate, best_cost


def intensify_vnd_once(
    instance: Track2Instance,
    feasible_pairs: dict[int, list[tuple[int, int]]],
    start_assign: dict[int, tuple[int, int]],
    max_rounds: int = 8,
    phase: str = "distance",
    enable_h: bool = True,
):
    best_assign = deepcopy(start_assign)
    best_cost, _, _ = evaluate_solution(instance, best_assign)

    if phase == "soft":
        portfolio = ["N1", "ST", "TM", "N2"]
    else:
        portfolio = ["TM", "ST", "N1", "N2"]

    if enable_h:
        if phase == "soft":
            portfolio.append("H")
        else:
            portfolio.insert(3, "H")

    neighborhood = 0
    rounds = 0
    while rounds < max_rounds:
        rounds += 1
        op = portfolio[neighborhood]

        if op == "N1":
            cand, cand_cost = best_improving_N1(instance, feasible_pairs, best_assign, best_cost)
        elif op == "TM":
            cand, cand_cost = best_improving_TM(instance, feasible_pairs, best_assign, best_cost)
        elif op == "ST":
            cand, cand_cost = best_improving_ST(instance, best_assign, best_cost)
        elif op == "H":
            if phase == "soft" and rounds % 2 == 0:
                cand, cand_cost = best_assign, best_cost
            else:
                cand, cand_cost = best_improving_H(instance, feasible_pairs, best_assign, best_cost)
        else:
            cand, cand_cost = best_improving_N2(instance, feasible_pairs, best_assign, best_cost)

        if cand_cost < best_cost:
            best_assign = cand
            best_cost = cand_cost
            neighborhood = 0
        else:
            neighborhood += 1
            if neighborhood >= len(portfolio):
                break

    return best_assign, best_cost
