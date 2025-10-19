"""
vnd_with_pgp.py

VND intensifier (N1/N2) + Penalty-Guided Perturbation (PGP) diversification.
Uses your OR-Tools TimetablingSolver (main.py) to get the initial feasible solution.

Usage:
    python vnd_with_pgp.py input.itc output.sol --time_limit 900 --vnd_time 60 --pgp_attempts 200 --perturb_k 8 --verbose
"""

import argparse
import time
import random
from copy import deepcopy
import heapq

from main import TimetablingSolver, write_solution_file
from header.faculty import Faculty

def check_hard_feasible(faculty, events, assign):
    """
    Fixed version that properly checks for same-course-same-period violations
    """
    # H1: All events must be assigned
    all_event_ids = {eid for eid, _, _ in events}
    if set(assign.keys()) != all_event_ids:
        return False
    
    # H1: All must have valid assignments
    for eid, (p, r) in assign.items():
        if p < 0 or r < 1:
            return False
    
    # H1: Course lecture counts
    course_lecture_count = {}
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        course_lecture_count.setdefault(c, 0)
        course_lecture_count[c] += 1
    
    for c in range(faculty.Courses()):
        if course_lecture_count.get(c, 0) != faculty.CourseVector(c).lectures:
            return False
    
    # H2: Room occupation - no two events in same (period, room)
    room_occupation = set()
    for eid, (p, r) in assign.items():
        key = (p, r)
        if key in room_occupation:
            return False
        room_occupation.add(key)
    
    # H3: CRITICAL FIX - Check same course AND conflicts
    period_courses = {}  # period -> list of (course, event_id)
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        period_courses.setdefault(p, []).append((c, eid))
    
    for p, course_event_list in period_courses.items():
        # Extract just courses for easier checking
        courses = [c for c, _ in course_event_list]
        
        # Check 1: No duplicate courses (same course, different lectures)
        if len(courses) != len(set(courses)):
            # Same course appears multiple times in this period!
            return False
        
        # Check 2: No conflicting courses (teacher/curriculum conflicts)
        for i in range(len(courses)):
            for j in range(i + 1, len(courses)):
                if faculty.Conflict(courses[i], courses[j]):
                    return False
    
    # H4: Availability
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        if not faculty.Available(c, p):
            return False
    
    return True

# --- Reuse evaluation & feasibility helpers from earlier VND file ----------------
def evaluate_solution(faculty, events, assign):
    ppd = faculty.PeriodsPerDay()
    P = faculty.Periods()
    G = faculty.Curricula()
    S1 = S2 = S3 = S4 = 0
    course_room_count = [set() for _ in range(faculty.Courses())]
    course_day_count = [set() for _ in range(faculty.Courses())]
    u = [[0]*P for _ in range(G)]

    for eid, (p, r) in assign.items():
        c = events[eid][1]
        students = faculty.CourseVector(c).students
        cap = faculty.RoomVector(r).capacity
        S1 += max(0, students - cap)
        course_room_count[c].add(r)
        course_day_count[c].add(p // ppd)
        for g in range(G):
            if faculty.curriculum_member(c, g):
                u[g][p] = 1

    S2 = sum(max(0, len(cr) - 1) for cr in course_room_count)

    for c in range(faculty.Courses()):
        min_days = faculty.CourseVector(c).min_working_days
        S3 += max(0, min_days - len(course_day_count[c]))

    for g in range(G):
        for p in range(P):
            if u[g][p]:
                day = p // ppd
                ds, de = day*ppd, day*ppd + ppd - 1
                left = u[g][p-1] if p > ds else 0
                right = u[g][p+1] if p < de else 0
                if not left and not right:
                    S4 += 1

    # weights from faculty (fall back to typical ITC values)
    W1 = getattr(faculty, "ROOM_CAPACITY_COST", 1)
    W2 = getattr(faculty, "ROOM_STABILITY_COST", 1)
    W3 = getattr(faculty, "MIN_WORKING_DAYS_COST", 5)
    W4 = getattr(faculty, "CURRICULUM_COMPACTNESS_COST", 2)
    total = W1*S1 + W2*S2 + W3*S3 + W4*S4
    return total, (S1, S2, S3, S4)

def check_feasible_all(faculty, events, assign):
    occ = set()
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        if not faculty.Available(c, p): return False
        if (p, r) in occ: return False
        occ.add((p, r))
    # conflicts (teacher + curricula)
    for e1, (p1, _) in assign.items():
        c1 = events[e1][1]
        for e2, (p2, _) in assign.items():
            if e1 == e2: continue
            c2 = events[e2][1]
            if p1 == p2 and faculty.Conflict(c1, c2):
                return False
    return True

def hard_feasible_for_event(faculty, events, assign, eid):
    """Check only constraints affected by a change to eid."""
    p, r = assign[eid]
    c = events[eid][1]
    if not faculty.Available(c, p): return False
    # room occupancy
    for e2, (p2, r2) in assign.items():
        if e2 == eid: continue
        if (p2, r2) == (p, r): return False
    # same course at same period
    for e2, (p2, r2) in assign.items():
        if e2 == eid: continue
        if events[e2][1] == c and p2 == p: return False
    # conflict courses at same period
    for e2, (p2, _) in assign.items():
        if e2 == eid: continue
        if p2 == p and faculty.Conflict(c, events[e2][1]):
            return False
    return True

# ---------------- N1 neighborhood: single-event reassignment ----------------
def best_improving_N1(faculty, events, feasible_pairs, assign, current_cost):
    """
    Fixed N1 with proper same-course checking
    """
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

# ---------------- N2 neighborhood: Kempe-like period swap + MCMF for room assignment ----------------
# For VND we use a conservative Kempe attempt: choose two periods p1,p2, choose a subset of courses
# whose events in p1/p2 will be swapped. Use MCMF to reassign rooms for only affected period groups.
# If MCMF cannot match (capacity issues), discard candidate.
class MinCostMaxFlow:
    class Edge:
        __slots__ = ("v", "cap", "cost", "rev")
        def __init__(self, v, cap, cost, rev):
            self.v = v; self.cap = cap; self.cost = cost; self.rev = rev
    def __init__(self, n):
        self.n = n
        self.g = [[] for _ in range(n)]
    def add_edge(self, u, v, cap, cost):
        self.g[u].append(MinCostMaxFlow.Edge(v, cap, cost, len(self.g[v])))
        self.g[v].append(MinCostMaxFlow.Edge(u, 0, -cost, len(self.g[u]) - 1))
    def min_cost_flow(self, s, t, maxf):
        INF = 10**12
        n = self.n; g = self.g
        prevv = [0]*n; preve = [0]*n
        h = [0]*n; dist = [0]*n
        flow = 0; cost = 0
        import heapq
        while flow < maxf:
            for i in range(n): dist[i] = INF
            dist[s] = 0
            pq = [(0, s)]
            while pq:
                d, v = heapq.heappop(pq)
                if d > dist[v]: continue
                for ei, e in enumerate(g[v]):
                    if e.cap > 0 and dist[e.v] > dist[v] + e.cost + h[v] - h[e.v]:
                        dist[e.v] = dist[v] + e.cost + h[v] - h[e.v]
                        prevv[e.v] = v; preve[e.v] = ei
                        heapq.heappush(pq, (dist[e.v], e.v))
            if dist[t] == INF:
                break
            for v in range(n):
                if dist[v] < INF: h[v] += dist[v]
            d = maxf - flow; v = t
            while v != s:
                d = min(d, g[prevv[v]][preve[v]].cap)
                v = prevv[v]
            flow += d; cost += d * h[t]
            v = t
            while v != s:
                e = g[prevv[v]][preve[v]]; e.cap -= d
                g[v][e.rev].cap += d; v = prevv[v]
        return flow, cost

# ----------------------------------------------------------
# Lu & Hao-style KempeSwap (N2) with Δfp prefilter + MCMF
# ----------------------------------------------------------
def build_conflict_graph(faculty):
    G = {c: set() for c in range(faculty.Courses())}
    for i in range(faculty.Courses()):
        for j in range(i + 1, faculty.Courses()):
            if faculty.Conflict(i, j):
                G[i].add(j)
                G[j].add(i)
    return G

def find_connected_components(subgraph):
    visited, comps = set(), []
    for node in subgraph:
        if node not in visited:
            stack = [node]; comp = set()
            while stack:
                u = stack.pop()
                if u in visited: 
                    continue
                visited.add(u)
                comp.add(u)
                for v in subgraph.get(u, []):
                    if v not in visited:
                        stack.append(v)
            comps.append(comp)
    return comps

def estimate_period_cost_diff(faculty, events, assign, cand_assign, periods):
    """Estimate Δfp: difference in period-related costs (ignore room overflow)."""
    ppd = faculty.PeriodsPerDay()
    P = faculty.Periods()
    G = faculty.Curricula()

    def period_cost(assign):
        # compute compactness (S4-like) only for these periods
        u = [[0]*P for _ in range(G)]
        for eid, (p, r) in assign.items():
            if p not in periods:
                continue
            c = events[eid][1]
            for g in range(G):
                if faculty.curriculum_member(c, g):
                    u[g][p] = 1
        S4 = 0
        for g in range(G):
            for p in periods:
                if u[g][p]:
                    day = p // ppd; ds = day*ppd; de = ds + ppd - 1
                    left = u[g][p-1] if p>ds else 0
                    right = u[g][p+1] if p<de else 0
                    if left==0 and right==0:
                        S4 += 1
        return S4
    return period_cost(cand_assign) - period_cost(assign)

def match_eids_to_rooms(faculty, events, feasible_pairs, eids_list, period):
    """Assign given eids to rooms minimizing overflow using MCMF."""
    m = len(eids_list); Rcnt = faculty.Rooms()
    src = 0; off_e = 1; off_r = off_e + m; sink = off_r + Rcnt; N = sink + 1
    mcmf = MinCostMaxFlow(N)
    for i in range(m):
        mcmf.add_edge(src, off_e + i, 1, 0)
    for j in range(Rcnt):
        mcmf.add_edge(off_r + j, sink, 1, 0)
    for i, eid in enumerate(eids_list):
        c = events[eid][1]
        students = faculty.CourseVector(c).students
        for j in range(Rcnt):
            r = j + 1
            if (period, r) not in feasible_pairs[eid]:
                continue
            cap = faculty.RoomVector(r).capacity
            overflow = max(0, students - cap)
            mcmf.add_edge(off_e + i, off_r + j, 1, overflow)
    flow, cost = mcmf.min_cost_flow(src, sink, m)
    if flow < m:
        return None, None
    mapping = {}
    for i, eid in enumerate(eids_list):
        for e in mcmf.g[off_e + i]:
            if off_r <= e.v < off_r + Rcnt and e.cap == 0:
                mapping[eid] = e.v - off_r + 1
                break
    return mapping, cost

def reassign_rooms_with_mcmf(faculty, events, feasible_pairs, assign, periods):
    """Reassign only the two affected periods with MCMF."""
    cand = deepcopy(assign)
    for period in periods:
        eids = [eid for eid, (p, r) in cand.items() if p == period]
        mapping, _ = match_eids_to_rooms(faculty, events, feasible_pairs, eids, period)
        if mapping is None:
            return None
        for eid, r in mapping.items():
            cand[eid] = (period, r)
    return cand

def best_improving_N2(faculty, events, feasible_pairs, assign, current_cost, tau=2):
    """Lu & Hao Advanced Neighborhood N2 (KempeSwap)"""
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
    """Run VND (N1->N2) starting from start_assign. Return best_assign, best_cost."""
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

# ---------------- Penalty-Guided Perturbation (PGP) ----------------
def compute_event_penalties(faculty, events, feasible_pairs, assign):
    """Compute a per-event penalty score by attributing contributions of S1..S4 to events.
    This is heuristic: we distribute S1 directly to offending events, S2,S3,S4 distributed among
    events of the affected course or curriculum.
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
            day = p // ppd; ds = day*ppd; de = ds + ppd - 1
            left = u.get(p-1, 0) if p>ds else 0
            right = u.get(p+1, 0) if p<de else 0
            if u.get(p,0) and left==0 and right==0:
                penalties[eid] += getattr(faculty, "CURRICULUM_COMPACTNESS_COST", 2)

    return penalties

def penalty_guided_perturbation(
    faculty,
    events,
    feasible_pairs,
    assign,
    current_cost,
    q=30,
    eta=6,
    phi=4.0,
    verbose=False
):
    """
    Penalty-Guided Perturbation (PGP) adapted from Lu & Hao (2010).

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

# ---------------- High-level loop combining VND + PGP ----------------
def vnd_with_pgp_main(
    faculty,
    time_limit=1800,
    vnd_time=60,
    eta_min=4,
    eta_max=20,
    q=30,
    phi=4.0,
    verbose=False
):
    """
    Main metaheuristic loop combining:
      - Initialization (feasible sol by OR-Tools)
      - Intensification (Variable Neighborhood Descent: N1↔N2)
      - Diversification (Penalty-Guided Perturbation, adaptive strength)

    Matches Lu & Hao (2010): phases 1–3 unified.
    """

    # ---- Phase 1: Initialization via OR-Tools ----
    solver = TimetablingSolver(faculty)
    init_assignments, cp_solver, status = solver.solve(time_limit_sec=120, verbose=False)
    if not init_assignments:
        raise RuntimeError("OR-Tools failed to find feasible initial solution")

    events = solver.events
    feasible_pairs = solver.feasible_pairs
    assign = {eid: (p, r) for eid, c, li, p, r in init_assignments if p >= 0 and r >= 1}

    best_assign = deepcopy(assign)
    best_cost, _ = evaluate_solution(faculty, events, best_assign)

    if verbose:
        print(f"[INIT] Feasible initial solution with cost = {best_cost}")

    # ---- Phase 2: Intensification (VND loop) ----
    cur_assign, cur_cost = intensify_vnd_once(
        faculty, events, feasible_pairs, assign, vnd_time=vnd_time, verbose=verbose
    )
    if cur_cost < best_cost:
        best_cost, best_assign = cur_cost, deepcopy(cur_assign)
        if verbose:
            print(f"[GLOBAL] Improved after first VND: {best_cost}")

    # ---- Phase 3: Iterative Diversification (PGP + Intensify) ----
    start_time = time.time()
    perturb_count = 0
    stagnation = 0
    eta = eta_min

    while time.time() - start_time < time_limit:
        perturb_count += 1

        # Penalty-guided perturbation (always on best solution so far)
        perturbed_assign, perturbed_cost = penalty_guided_perturbation(
            faculty,
            events,
            feasible_pairs,
            best_assign,
            best_cost,
            q=q,
            eta=eta,
            phi=phi,
            verbose=verbose
        )

        # Local intensification (short VND)
        local_assign, local_cost = intensify_vnd_once(
            faculty, events, feasible_pairs, perturbed_assign, vnd_time=vnd_time, verbose=verbose
        )

        # Acceptance rule: strong exploitation (accept only if improved)
        if local_cost < best_cost:
            best_assign = deepcopy(local_assign)
            best_cost = local_cost
            stagnation = 0
            eta = eta_min  # reset perturb strength
            if verbose:
                print(f"[GLOBAL] New best solution found: {best_cost} (perturb #{perturb_count})")
        else:
            stagnation += 1
            if stagnation > 5:
                eta = min(eta + 2, eta_max)
                if verbose:
                    print(f"[PGP] Increasing perturbation strength η → {eta}")

        # Optional occasional diversification (accept slightly worse)
        if random.random() < 0.02 and local_cost < best_cost * 1.02:
            if verbose:
                print(f"[ACCEPT] Slightly worse solution accepted ({local_cost:.2f} > {best_cost:.2f})")
            best_assign, best_cost = deepcopy(local_assign), local_cost

        # Stopping conditions
        if best_cost == 0:
            if verbose:
                print("[TERMINATE] Zero-cost solution found.")
            break
        if perturb_count > 200:
            if verbose:
                print("[TERMINATE] Reached max perturbation cycles.")
            break

    if verbose:
        print(f"[END] Best cost={best_cost} after {perturb_count} perturbations "
              f"({time.time() - start_time:.1f}s elapsed)")

    return best_assign, best_cost, events

# ---------------- CLI ----------------
def main():
    parser = argparse.ArgumentParser(
        description="Lu & Hao (2010) – VND Intensification + Penalty-Guided Perturbation (ITC-2007 Track 3)"
    )
    parser.add_argument("input_file", help="ITC input file")
    parser.add_argument("output_file", help="Output .sol file")
    parser.add_argument("--time_limit", type=int, default=1800,
                        help="Global time limit (seconds)")
    parser.add_argument("--vnd_time", type=int, default=60,
                        help="Seconds per VND intensification phase")
    parser.add_argument("--eta_min", type=int, default=4,
                        help="Minimum perturbation strength η_min")
    parser.add_argument("--eta_max", type=int, default=20,
                        help="Maximum perturbation strength η_max")
    parser.add_argument("--q", type=int, default=30,
                        help="Number of top penalized lectures to consider (q)")
    parser.add_argument("--phi", type=float, default=4.0,
                        help="Exponent φ for selection probability P(k) ∝ k^-φ")
    parser.add_argument("--verbose", action="store_true",
                        help="Enable detailed logs")
    args = parser.parse_args()

    faculty = Faculty(args.input_file)

    best_assign, best_cost, events = vnd_with_pgp_main(
        faculty=faculty,
        time_limit=args.time_limit,
        vnd_time=args.vnd_time,
        eta_min=args.eta_min,
        eta_max=args.eta_max,
        q=args.q,
        phi=args.phi,
        verbose=args.verbose
    )

    # Convert assign dict → output tuples (eid, course, lecture, period, room)
    out_tuples = []
    for eid, (p, r) in best_assign.items():
        c, li = events[eid][1], events[eid][2]
        out_tuples.append((eid, c, li, p, r))

    write_solution_file(out_tuples, faculty, args.output_file)
    print(f"[MAIN] Finished. Best cost = {best_cost}")

if __name__ == "__main__":
    main()
