from copy import deepcopy
import time
from vnd_pgp.evaluation import (evaluate_solution, check_hard_feasible)
from vnd_pgp.utils import (build_conflict_graph, find_connected_components, estimate_period_cost_diff, reassign_rooms_with_mcmf)

def best_improving_N1(faculty, events, feasible_pairs, assign, current_cost):
    """Basic Neighborhood N1 (SimpleSwap)"""
    best_delta = 0
    best_candidate = None
    
    eids = list(assign.keys())
    P = faculty.Periods()
    R = range(1, faculty.Rooms() + 1)
    
    # Pre-compute occupied slots and period->courses mapping
    occupied = {assign[eid] for eid in eids}
    period_courses = {}  # period -> set of courses
    for eid in eids:
        p, r = assign[eid]
        c = events[eid][1]
        period_courses.setdefault(p, set()).add(c)

    # Try swaps between different courses
    for i in range(len(eids)):
        eid1 = eids[i]
        c1 = events[eid1][1]
        p1, r1 = assign[eid1]
        
        for j in range(i + 1, len(eids)):
            eid2 = eids[j]
            c2 = events[eid2][1]
            p2, r2 = assign[eid2]
            
            # Skip same course (can't swap lectures of same course)
            if c1 == c2:
                continue
            
            # Quick pre-check before building candidate
            if not faculty.Available(c1, p2) or not faculty.Available(c2, p1):
                continue
            
            # Check if swap would create same-course-same-period
            # After swap: c1 goes to p2, c2 goes to p1
            # Check p2: would have c1 (instead of c2)
            if c1 in period_courses.get(p2, set()) and c1 != c2:
                # c1 already has another lecture at p2
                continue
            # Check p1: would have c2 (instead of c1)
            if c2 in period_courses.get(p1, set()) and c2 != c1:
                # c2 already has another lecture at p1
                continue
            
            # Build candidate
            cand = dict(assign)
            cand[eid1] = (p2, r2)
            cand[eid2] = (p1, r1)
            
            # Full feasibility check
            if not check_hard_feasible(faculty, events, cand):
                continue
            
            # Evaluate
            cand_cost, _ = evaluate_solution(faculty, events, cand)
            delta = cand_cost - current_cost
            if delta < best_delta:
                best_delta = delta
                best_candidate = cand
    
    # Try moves to empty or different slots
    for eid in eids:
        c = events[eid][1]
        p_old, r_old = assign[eid]
        
        for p in range(P):
            # CRITICAL CHECK: Does this course already have a lecture at period p?
            if c in period_courses.get(p, set()):
                # Yes - this would create duplicate. Skip unless it's the same event moving
                if p != p_old:
                    continue
            
            if not faculty.Available(c, p):
                continue
            
            for r in R:
                if (p, r) in occupied and (p, r) != (p_old, r_old):
                    continue
                
                if (p, r) == (p_old, r_old):
                    continue
                
                # Build candidate
                cand = dict(assign)
                cand[eid] = (p, r)
                
                # Full check
                if not check_hard_feasible(faculty, events, cand):
                    continue
                
                cand_cost, _ = evaluate_solution(faculty, events, cand)
                delta = cand_cost - current_cost
                if delta < best_delta:
                    best_delta = delta
                    best_candidate = cand
    
    if best_candidate is not None:
        return best_candidate, current_cost + best_delta
    else:
        return assign, current_cost

def best_improving_N2(faculty, events, feasible_pairs, assign, current_cost, tau=2):
    """Advanced Neighborhood N2 (KempeSwap)"""
    conflict_graph = build_conflict_graph(faculty)
    P = faculty.Periods()
    best_assign, best_cost = None, current_cost

    for ti in range(P):
        for tj in range(ti + 1, P):
            # collect courses appearing in these periods
            courses_ti = {events[eid][1] for eid, (p, _) in assign.items() if p == ti}
            courses_tj = {events[eid][1] for eid, (p, _) in assign.items() if p == tj}
            courses_union = courses_ti | courses_tj
            if not courses_union:
                continue

            # induce subgraph, get Kempe chains
            subgraph = {c: [n for n in conflict_graph[c] if n in courses_union] for c in courses_union}
            kempe_chains = find_connected_components(subgraph)

            for idx1 in range(len(kempe_chains)):
                for idx2 in range(idx1, len(kempe_chains)):
                    K1 = kempe_chains[idx1]
                    K2 = kempe_chains[idx2] if idx1 != idx2 else set()
                    if len(K1) + len(K2) < 3:
                        continue

                    # perform swap
                    cand = deepcopy(assign)
                    for eid, (p, r) in assign.items():
                        c = events[eid][1]
                        if p == ti and c in K1:
                            cand[eid] = (tj, r)
                        elif p == tj and c in K2:
                            cand[eid] = (ti, r)

                    # feasibility: period capacities & conflicts
                    if not check_hard_feasible(faculty, events, cand):
                        continue

                    # estimate Δfp
                    delta_fp = estimate_period_cost_diff(faculty, events, assign, cand, [ti, tj])
                    if delta_fp > tau:
                        continue

                    # reassign rooms (MCMF)
                    cand_mcmf = reassign_rooms_with_mcmf(faculty, events, feasible_pairs, cand, [ti, tj])
                    if cand_mcmf is None:
                        continue

                    cand_cost, _ = evaluate_solution(faculty, events, cand_mcmf)
                    if cand_cost < best_cost:
                        best_cost = cand_cost
                        best_assign = cand_mcmf

    if best_assign is not None:
        return best_assign, best_cost
    return assign, current_cost

# ---------------- VND intensification wrapper ----------------
def intensify_vnd_once(faculty, events, feasible_pairs, start_assign, vnd_time=30, verbose=False):
    """Run VND (N1 -> N2) starting from start_assign. Return best_assign, best_cost."""
    start_time = time.time()
    best_assign = deepcopy(start_assign)
    best_cost, _ = evaluate_solution(faculty, events, best_assign)
    neighborhood = 1  # 1 = N1, 2 = N2
    iter_no_improve = 0
    while time.time() - start_time < vnd_time:
        if neighborhood == 1:
            candidate, cand_cost = best_improving_N1(faculty, events, feasible_pairs, best_assign, best_cost)
        else:
            candidate, cand_cost = best_improving_N2(faculty, events, feasible_pairs, best_assign, best_cost)
        if cand_cost < best_cost:
            best_assign = deepcopy(candidate)
            best_cost = cand_cost
            neighborhood = 1
            iter_no_improve = 0
            if verbose:
                print(f"[VND] improved -> cost {best_cost:.1f}")
        else:
            neighborhood += 1
            if neighborhood > 2:
                break
        iter_no_improve += 1
    return best_assign, best_cost
