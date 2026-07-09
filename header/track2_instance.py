from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


SLOTS_PER_WEEK = 45
DAYS = 5
SLOTS_PER_DAY = 9
END_OF_DAY_SLOTS = [8, 17, 26, 35, 44]


@dataclass
class Track2Instance:
    noevents: int
    norooms: int
    nofeatures: int
    nostudents: int
    roomsizes: list[int]
    attends: list[list[bool]]
    roomfeatures: list[list[bool]]
    eventfeatures: list[list[bool]]
    eventavailability: list[list[bool]]
    eventevent: list[list[int]]
    students_of_event: list[list[int]]
    events_of_student: list[list[int]]
    predecessors: list[list[int]]
    successors: list[list[int]]
    parse_warning: str = ""

    @staticmethod
    def _load_int_tokens(path: Path) -> list[int]:
        with path.open("r", encoding="utf-8") as f:
            return [int(tok) for tok in f.read().split()]

    @classmethod
    def from_tim(cls, tim_path: str | Path) -> "Track2Instance":
        path = Path(tim_path)
        if not path.exists():
            raise FileNotFoundError(f"Track 2 instance file not found: {path}")

        tokens = cls._load_int_tokens(path)
        idx = 0

        parser_short = False

        def take(n: int) -> list[int]:
            nonlocal idx
            nonlocal parser_short
            end = min(idx + n, len(tokens))
            chunk = tokens[idx:end]
            idx = end
            if len(chunk) < n:
                parser_short = True
                chunk.extend([0] * (n - len(chunk)))
            return chunk

        noevents, norooms, nofeatures, nostudents = take(4)
        roomsizes = take(norooms)

        attends = [[False] * nostudents for _ in range(noevents)]
        for s in range(nostudents):
            for e in range(noevents):
                attends[e][s] = bool(take(1)[0])

        roomfeatures = [[False] * nofeatures for _ in range(norooms)]
        for r in range(norooms):
            for f in range(nofeatures):
                roomfeatures[r][f] = bool(take(1)[0])

        eventfeatures = [[False] * nofeatures for _ in range(noevents)]
        for e in range(noevents):
            for f in range(nofeatures):
                eventfeatures[e][f] = bool(take(1)[0])

        eventavailability = [[False] * noevents for _ in range(SLOTS_PER_WEEK)]
        for e in range(noevents):
            for slot in range(SLOTS_PER_WEEK):
                eventavailability[slot][e] = bool(take(1)[0])

        # If availability section is missing/compact, keep events schedulable.
        for e in range(noevents):
            if not any(eventavailability[slot][e] for slot in range(SLOTS_PER_WEEK)):
                for slot in range(SLOTS_PER_WEEK):
                    eventavailability[slot][e] = True

        eventevent = [[0] * noevents for _ in range(noevents)]
        for eventb in range(noevents):
            for eventa in range(noevents):
                eventevent[eventa][eventb] = take(1)[0]

        students_of_event = [[] for _ in range(noevents)]
        events_of_student = [[] for _ in range(nostudents)]
        for e in range(noevents):
            for s in range(nostudents):
                if attends[e][s]:
                    students_of_event[e].append(s)
                    events_of_student[s].append(e)

        predecessors = [[] for _ in range(noevents)]
        successors = [[] for _ in range(noevents)]
        for a in range(noevents):
            for b in range(noevents):
                if eventevent[a][b] == 1:
                    predecessors[a].append(b)
                    successors[b].append(a)

        return cls(
            noevents=noevents,
            norooms=norooms,
            nofeatures=nofeatures,
            nostudents=nostudents,
            roomsizes=roomsizes,
            attends=attends,
            roomfeatures=roomfeatures,
            eventfeatures=eventfeatures,
            eventavailability=eventavailability,
            eventevent=eventevent,
            students_of_event=students_of_event,
            events_of_student=events_of_student,
            predecessors=predecessors,
            successors=successors,
            parse_warning=(
                f"Input {path} appears to use a compact/partial format; "
                "missing sections were zero-padded for compatibility."
                if parser_short
                else ""
            ),
        )

    def room_suitable(self, event: int, room: int) -> bool:
        if room < 0 or room >= self.norooms:
            return False

        if self.roomsizes[room] < len(self.students_of_event[event]):
            return False

        for f in range(self.nofeatures):
            if self.eventfeatures[event][f] and not self.roomfeatures[room][f]:
                return False

        return True

    def event_available(self, event: int, slot: int) -> bool:
        return 0 <= slot < SLOTS_PER_WEEK and self.eventavailability[slot][event]

    def feasible_pairs_for_event(self, event: int) -> list[tuple[int, int]]:
        pairs: list[tuple[int, int]] = []
        for slot in range(SLOTS_PER_WEEK):
            if not self.event_available(event, slot):
                continue
            for room in range(self.norooms):
                if self.room_suitable(event, room):
                    pairs.append((slot, room))
        if not pairs:
            # Fallback for malformed/partial instance files.
            for slot in range(SLOTS_PER_WEEK):
                for room in range(self.norooms):
                    if self.room_suitable(event, room):
                        pairs.append((slot, room))
        return pairs
