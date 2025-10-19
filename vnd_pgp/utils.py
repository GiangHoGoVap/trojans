import heapq
from copy import deepcopy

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
                    day = p // ppd; ds = day * ppd; de = ds + ppd - 1
                    left = u[g][p-1] if p > ds else 0
                    right = u[g][p+1] if p < de else 0
                    if left == 0 and right == 0:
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
