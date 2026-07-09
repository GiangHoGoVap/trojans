from __future__ import annotations

from dataclasses import dataclass

from header.track2_instance import DAYS, END_OF_DAY_SLOTS, SLOTS_PER_DAY, SLOTS_PER_WEEK, Track2Instance


@dataclass
class HardStats:
    unsuitable_rooms: int
    unsuitable_slots: int
    ordering_problems: int
    student_clashes: int
    room_clashes: int
    unplaced: int
    distance_to_feasibility: int

    @property
    def hard_violations(self) -> int:
        return (
            self.unsuitable_rooms
            + self.unsuitable_slots
            + self.ordering_problems
            + self.student_clashes
            + self.room_clashes
            + self.unplaced
        )

    @property
    def invalid_violations(self) -> int:
        # Track 2 allows unplaced events; only these five make a timetable invalid.
        return (
            self.unsuitable_rooms
            + self.unsuitable_slots
            + self.ordering_problems
            + self.student_clashes
            + self.room_clashes
        )


@dataclass
class SoftStats:
    longintensive: int
    single: int
    endofday: int

    @property
    def total(self) -> int:
        return self.longintensive + self.single + self.endofday


def _student_occupied_matrix(instance: Track2Instance, assign: dict[int, tuple[int, int]]) -> list[list[bool]]:
    occupied = [[False] * instance.nostudents for _ in range(SLOTS_PER_WEEK)]
    for e, (slot, _) in assign.items():
        if slot < 0:
            continue
        for s in instance.students_of_event[e]:
            occupied[slot][s] = True
    return occupied


def hard_stats(instance: Track2Instance, assign: dict[int, tuple[int, int]]) -> HardStats:
    unsuitable_rooms = 0
    unsuitable_slots = 0
    ordering_problems = 0
    student_clashes = 0
    room_clashes = 0
    unplaced = 0
    distance_to_feasibility = 0

    for e in range(instance.noevents):
        slot, room = assign.get(e, (-1, -1))

        if slot == -1 or room == -1:
            unplaced += 1
            distance_to_feasibility += len(instance.students_of_event[e])
            continue

        if not instance.event_available(e, slot):
            unsuitable_slots += 1

        if not instance.room_suitable(e, room):
            unsuitable_rooms += 1

    for a in range(instance.noevents):
        sa, _ = assign.get(a, (-1, -1))
        if sa == -1:
            continue
        for b in instance.predecessors[a]:
            sb, _ = assign.get(b, (-1, -1))
            if sb == -1:
                continue
            if sa <= sb:
                ordering_problems += 1

    room_period_seen: set[tuple[int, int]] = set()
    student_period_seen: set[tuple[int, int]] = set()

    for e in range(instance.noevents):
        slot, room = assign.get(e, (-1, -1))
        if slot == -1 or room == -1:
            continue

        rp = (slot, room)
        if rp in room_period_seen:
            room_clashes += 1
        else:
            room_period_seen.add(rp)

        for s in instance.students_of_event[e]:
            sp = (slot, s)
            if sp in student_period_seen:
                student_clashes += 1
            else:
                student_period_seen.add(sp)

    return HardStats(
        unsuitable_rooms=unsuitable_rooms,
        unsuitable_slots=unsuitable_slots,
        ordering_problems=ordering_problems,
        student_clashes=student_clashes,
        room_clashes=room_clashes,
        unplaced=unplaced,
        distance_to_feasibility=distance_to_feasibility,
    )


def soft_stats(instance: Track2Instance, assign: dict[int, tuple[int, int]]) -> SoftStats:
    occupied = _student_occupied_matrix(instance, assign)

    longintensive = 0
    single = 0
    endofday = 0

    for s in range(instance.nostudents):
        for d in range(DAYS):
            consecutive = 0
            day_count = 0
            for t in range(SLOTS_PER_DAY):
                slot = d * SLOTS_PER_DAY + t
                if occupied[slot][s]:
                    consecutive += 1
                    day_count += 1
                    if consecutive >= 3:
                        longintensive += 1
                else:
                    consecutive = 0
            if day_count == 1:
                single += 1

        for slot in END_OF_DAY_SLOTS:
            if occupied[slot][s]:
                endofday += 1

    return SoftStats(longintensive=longintensive, single=single, endofday=endofday)


def check_feasible_all(instance: Track2Instance, assign: dict[int, tuple[int, int]]) -> bool:
    hs = hard_stats(instance, assign)
    return hs.invalid_violations == 0


def objective_key(instance: Track2Instance, assign: dict[int, tuple[int, int]]) -> tuple[int, int, int]:
    hs = hard_stats(instance, assign)
    ss = soft_stats(instance, assign)
    # Official Track 2 comparison: validity first, then distance to feasibility, then soft cost.
    return (hs.invalid_violations, hs.distance_to_feasibility, ss.total)


def evaluate_solution(
    instance: Track2Instance,
    assign: dict[int, tuple[int, int]],
    hard_penalty_weight: int = 1_000_000,
) -> tuple[int, HardStats, SoftStats]:
    hs = hard_stats(instance, assign)
    ss = soft_stats(instance, assign)
    # Preserve official lexicographic ordering with a scalar surrogate.
    total = (
        hard_penalty_weight * hard_penalty_weight * hs.invalid_violations
        + hard_penalty_weight * hs.distance_to_feasibility
        + ss.total
    )
    return total, hs, ss
