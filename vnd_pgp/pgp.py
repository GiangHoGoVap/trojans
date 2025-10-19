from copy import deepcopy
import random
from vnd_pgp.evaluation import (evaluate_solution, check_feasible_all)
from vnd_pgp.neighborhoods import (best_improving_N1, best_improving_N2)

def compute_event_penalties(faculty, events, feasible_pairs, assign):
    """Compute a per-event penalty score by attributing contributions of S1..S4 to events.
    Returns dict[eid] = penalty_value (higher means more desirable to perturb).
    """
    total_cost, (S1, S2, S3, S4) = evaluate_solution(faculty, events, assign)
    # base per-event S1 contribution
    penalties = {eid: 0.0 for eid, _, _ in events}
    ppd = faculty.PeriodsPerDay()
    P = faculty.Periods()
    G = faculty.Curricula()

    # S1: overflow — assign to events that overflow
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        students = faculty.CourseVector(c).students
        cap = faculty.RoomVector(r).capacity
        ov = max(0, students - cap)
        penalties[eid] += ov * getattr(faculty, "ROOM_CAPACITY_COST", 1)

    # S2: room stability — course-level. Distribute to events of course proportionally
    course_events_map = {}
    for eid, c, li in events:
        course_events_map.setdefault(c, []).append(eid)
    for c in range(faculty.Courses()):
        rooms_used = set(assign[eid][1] for eid in course_events_map[c])
        extra = max(0, len(rooms_used) - 1)
        if extra > 0:
            per_event = extra * getattr(faculty, "ROOM_STABILITY_COST", 1) / max(1, len(course_events_map[c]))
            for eid in course_events_map[c]:
                penalties[eid] += per_event

    # S3: min working days — if lacking days, distribute penalty to that course's events
    for c in range(faculty.Courses()):
        min_days = faculty.CourseVector(c).min_working_days
        days_used = set(assign[eid][0] // ppd for eid in course_events_map[c])
        lack = max(0, min_days - len(days_used))
        if lack > 0:
            per_event = lack * getattr(faculty, "MIN_WORKING_DAYS_COST", 5) / max(1, len(course_events_map[c]))
            for eid in course_events_map[c]:
                penalties[eid] += per_event

    # S4: isolated curriculum periods — identify isolated events per curriculum, add penalty to those events
    curriculum_events = {g: [] for g in range(G)}
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        for g in range(G):
            if faculty.curriculum_member(c, g):
                curriculum_events[g].append(eid)
    for g in range(G):
        # build u[g,p]
        u = {}
        for eid in curriculum_events[g]:
            p = assign[eid][0]
            u.setdefault(p, 0)
            u[p] = 1
        for eid in curriculum_events[g]:
            p = assign[eid][0]
            day = p // ppd; ds = day * ppd; de = ds + ppd - 1
            left = u.get(p-1, 0) if p > ds else 0
            right = u.get(p+1, 0) if p < de else 0
            if u.get(p,0) and left == 0 and right == 0:
                penalties[eid] += getattr(faculty, "CURRICULUM_COMPACTNESS_COST", 2)

    return penalties

def penalty_guided_perturbation(faculty, events, feasible_pairs, assign, current_cost, q=30, eta=6, phi=4.0, verbose=False):
    """
    Penalty-Guided Perturbation (PGP).

    - Select η events among the top-q penalized lectures (prob ∝ rank^-φ)
    - For each, apply a feasible move (SimpleSwap or KempeSwap)
    - Accept only if feasible and improving
    """
    penalties = compute_event_penalties(faculty, events, feasible_pairs, assign)
    ranked = sorted(penalties.items(), key=lambda x: -x[1])
    if not ranked:
        return assign, current_cost

    # select η events probabilistically among top-q
    top_q = ranked[:min(q, len(ranked))]
    weights = [1.0 / ((rank + 1) ** phi) for rank in range(len(top_q))]
    total_w = sum(weights)
    weights = [w / total_w for w in weights]
    eids_top = [eid for eid, _ in top_q]
    selected_eids = random.choices(eids_top, weights=weights, k=min(eta, len(eids_top)))

    cand = deepcopy(assign)
    best_cost = current_cost
    improved = False

    if verbose:
        print(f"[PGP] Perturbing {len(selected_eids)} penalized events among top {q}")

    # For each selected event, attempt either N1 or N2 type move
    for eid in selected_eids:
        move_type = "N1" if random.random() < 0.5 else "N2"
        if move_type == "N1":
            cand2, cost2 = best_improving_N1(faculty, events, feasible_pairs, cand, best_cost)
        else:
            cand2, cost2 = best_improving_N2(faculty, events, feasible_pairs, cand, best_cost)

        if check_feasible_all(faculty, events, cand2) and cost2 < best_cost:
            cand = cand2
            best_cost = cost2
            improved = True

    if verbose:
        print(f"[PGP] Perturb done → new cost {best_cost} (Δ={best_cost - current_cost:+})")

    # If no improvement, return original
    if not improved:
        return assign, current_cost
    return cand, best_cost
