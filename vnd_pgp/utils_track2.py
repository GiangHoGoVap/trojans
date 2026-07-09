from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from header.track2_instance import Track2Instance


@dataclass
class MatchingResult:
    success: bool
    assignment: dict[int, int]


def build_event_conflict_graph(instance: Track2Instance) -> dict[int, set[int]]:
    n = instance.noevents
    graph: dict[int, set[int]] = {e: set() for e in range(n)}

    for s in range(instance.nostudents):
        es = instance.events_of_student[s]
        for i in range(len(es)):
            for j in range(i + 1, len(es)):
                a, b = es[i], es[j]
                graph[a].add(b)
                graph[b].add(a)

    return graph


def find_connected_components(graph: dict[int, set[int]], nodes: set[int]) -> list[set[int]]:
    visited: set[int] = set()
    components: list[set[int]] = []

    for root in nodes:
        if root in visited:
            continue

        comp: set[int] = set()
        q: deque[int] = deque([root])
        visited.add(root)

        while q:
            u = q.popleft()
            comp.add(u)
            for v in graph.get(u, set()):
                if v in nodes and v not in visited:
                    visited.add(v)
                    q.append(v)

        components.append(comp)

    return components


def assign_rooms_for_slot(
    instance: Track2Instance,
    slot: int,
    events_in_slot: list[int],
) -> MatchingResult:
    if not events_in_slot:
        return MatchingResult(success=True, assignment={})

    room_candidates: dict[int, list[int]] = {}
    for e in events_in_slot:
        room_candidates[e] = [r for r in range(instance.norooms) if instance.room_suitable(e, r)]
        if not room_candidates[e]:
            return MatchingResult(success=False, assignment={})

    # Order events by fewest room choices first to reduce backtracking.
    ordered_events = sorted(events_in_slot, key=lambda e: len(room_candidates[e]))
    room_of_event: dict[int, int] = {}
    event_of_room: dict[int, int] = {}

    def dfs(e: int, seen: set[int]) -> bool:
        for r in room_candidates[e]:
            if r in seen:
                continue
            seen.add(r)
            owner = event_of_room.get(r)
            if owner is None or dfs(owner, seen):
                event_of_room[r] = e
                room_of_event[e] = r
                return True
        return False

    for e in ordered_events:
        if not dfs(e, set()):
            return MatchingResult(success=False, assignment={})

    return MatchingResult(success=True, assignment=room_of_event)


def repair_rooms_for_slots(
    instance: Track2Instance,
    assign: dict[int, tuple[int, int]],
    slots: list[int],
) -> dict[int, tuple[int, int]] | None:
    cand = dict(assign)

    for slot in slots:
        events_in_slot = [e for e, (p, _) in cand.items() if p == slot]
        matched = assign_rooms_for_slot(instance, slot, events_in_slot)
        if not matched.success:
            return None
        for e in events_in_slot:
            cand[e] = (slot, matched.assignment[e])

    return cand
