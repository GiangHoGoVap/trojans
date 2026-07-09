from __future__ import annotations

from dataclasses import dataclass

from header.track2_instance import Track2Instance


@dataclass
class HardKey:
    invalid_violations: int
    distance_to_feasibility: int


class IncrementalTrack2State:
    """Incremental hard-constraint tracker for fast move screening."""

    def __init__(self, instance: Track2Instance, assign: dict[int, tuple[int, int]]):
        self.instance = instance
        self.slot_of_event = [assign[e][0] for e in range(instance.noevents)]
        self.room_of_event = [assign[e][1] for e in range(instance.noevents)]

        self.room_count: dict[tuple[int, int], int] = {}
        self.student_count: dict[tuple[int, int], int] = {}

        self.unsuitable_rooms = 0
        self.unsuitable_slots = 0
        self.ordering_problems = 0
        self.room_clashes = 0
        self.student_clashes = 0
        self.unplaced = 0
        self.distance_to_feasibility = 0

        for e in range(instance.noevents):
            slot = self.slot_of_event[e]
            room = self.room_of_event[e]
            if slot < 0 or room < 0:
                self.unplaced += 1
                self.distance_to_feasibility += len(instance.students_of_event[e])
                continue

            if not instance.event_available(e, slot):
                self.unsuitable_slots += 1
            if not instance.room_suitable(e, room):
                self.unsuitable_rooms += 1

            rk = (slot, room)
            old = self.room_count.get(rk, 0)
            self.room_count[rk] = old + 1
            self.room_clashes += max(0, old)

            for s in instance.students_of_event[e]:
                sk = (slot, s)
                sold = self.student_count.get(sk, 0)
                self.student_count[sk] = sold + 1
                self.student_clashes += max(0, sold)

        for a in range(instance.noevents):
            sa = self.slot_of_event[a]
            if sa < 0:
                continue
            for b in instance.predecessors[a]:
                sb = self.slot_of_event[b]
                if sb >= 0 and sa <= sb:
                    self.ordering_problems += 1

    def key(self) -> HardKey:
        return HardKey(
            invalid_violations=(
                self.unsuitable_rooms
                + self.unsuitable_slots
                + self.ordering_problems
                + self.student_clashes
                + self.room_clashes
            ),
            distance_to_feasibility=self.distance_to_feasibility,
        )

    def _precedence_delta_on_change(self, e: int, old_slot: int, new_slot: int) -> int:
        if old_slot == new_slot:
            return 0

        delta = 0

        for p in self.instance.predecessors[e]:
            sp = self.slot_of_event[p]
            if sp < 0:
                continue
            old_bad = old_slot >= 0 and old_slot <= sp
            new_bad = new_slot >= 0 and new_slot <= sp
            delta += int(new_bad) - int(old_bad)

        for s in self.instance.successors[e]:
            ss = self.slot_of_event[s]
            if ss < 0:
                continue
            old_bad = ss <= old_slot if old_slot >= 0 else False
            new_bad = ss <= new_slot if new_slot >= 0 else False
            delta += int(new_bad) - int(old_bad)

        return delta

    def _remove_event(self, e: int) -> None:
        slot = self.slot_of_event[e]
        room = self.room_of_event[e]
        if slot < 0 or room < 0:
            self.unplaced -= 1
            self.distance_to_feasibility -= len(self.instance.students_of_event[e])
            return

        if not self.instance.event_available(e, slot):
            self.unsuitable_slots -= 1
        if not self.instance.room_suitable(e, room):
            self.unsuitable_rooms -= 1

        self.ordering_problems += self._precedence_delta_on_change(e, slot, -1)

        rk = (slot, room)
        c = self.room_count.get(rk, 0)
        self.room_clashes += max(0, c - 2) - max(0, c - 1)
        if c <= 1:
            self.room_count.pop(rk, None)
        else:
            self.room_count[rk] = c - 1

        for s in self.instance.students_of_event[e]:
            sk = (slot, s)
            sc = self.student_count.get(sk, 0)
            self.student_clashes += max(0, sc - 2) - max(0, sc - 1)
            if sc <= 1:
                self.student_count.pop(sk, None)
            else:
                self.student_count[sk] = sc - 1

    def _add_event(self, e: int, slot: int, room: int) -> None:
        if slot < 0 or room < 0:
            self.unplaced += 1
            self.distance_to_feasibility += len(self.instance.students_of_event[e])
            return

        if not self.instance.event_available(e, slot):
            self.unsuitable_slots += 1
        if not self.instance.room_suitable(e, room):
            self.unsuitable_rooms += 1

        self.ordering_problems += self._precedence_delta_on_change(e, -1, slot)

        rk = (slot, room)
        c = self.room_count.get(rk, 0)
        self.room_clashes += max(0, c) - max(0, c - 1)
        self.room_count[rk] = c + 1

        for s in self.instance.students_of_event[e]:
            sk = (slot, s)
            sc = self.student_count.get(sk, 0)
            self.student_clashes += max(0, sc) - max(0, sc - 1)
            self.student_count[sk] = sc + 1

    def apply_move(self, e: int, new_slot: int, new_room: int) -> tuple[int, int]:
        old_slot = self.slot_of_event[e]
        old_room = self.room_of_event[e]

        if old_slot == new_slot and old_room == new_room:
            return old_slot, old_room

        self._remove_event(e)
        self.slot_of_event[e] = -1
        self.room_of_event[e] = -1

        self._add_event(e, new_slot, new_room)
        self.slot_of_event[e] = new_slot
        self.room_of_event[e] = new_room

        return old_slot, old_room

    def simulate_move_key(self, e: int, new_slot: int, new_room: int) -> HardKey:
        old_slot, old_room = self.apply_move(e, new_slot, new_room)
        k = self.key()
        self.apply_move(e, old_slot, old_room)
        return k
