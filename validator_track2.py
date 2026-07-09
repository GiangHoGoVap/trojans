import argparse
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


class ValidatorTrack2:
    def __init__(self, instance: Track2Instance, eventslots: list[int], eventrooms: list[int]):
        self.inst = instance
        self.eventslots = eventslots
        self.eventrooms = eventrooms

    @staticmethod
    def _load_tokens(path: Path) -> list[int]:
        with path.open("r", encoding="utf-8") as f:
            return [int(tok) for tok in f.read().split()]

    @classmethod
    def from_files(cls, tim_path: Path, sln_path: Path) -> "ValidatorTrack2":
        tokens = cls._load_tokens(tim_path)
        idx = 0

        def take(n: int) -> list[int]:
            nonlocal idx
            chunk = tokens[idx:idx + n]
            idx += n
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

        eventevent = [[0] * noevents for _ in range(noevents)]
        for eventb in range(noevents):
            for eventa in range(noevents):
                eventevent[eventa][eventb] = take(1)[0]

        sln_tokens = cls._load_tokens(sln_path)
        expected = noevents * 2
        if len(sln_tokens) < expected:
            raise ValueError(
                f"Solution file has {len(sln_tokens)} integers, expected at least {expected}"
            )

        eventslots = [0] * noevents
        eventrooms = [0] * noevents
        j = 0
        for e in range(noevents):
            eventslots[e] = sln_tokens[j]
            eventrooms[e] = sln_tokens[j + 1]
            j += 2

        inst = Track2Instance(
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
        )
        return cls(instance=inst, eventslots=eventslots, eventrooms=eventrooms)

    def run(self) -> None:
        noevents = self.inst.noevents
        norooms = self.inst.norooms
        nofeatures = self.inst.nofeatures
        nostudents = self.inst.nostudents

        attends = self.inst.attends
        roomsizes = self.inst.roomsizes
        roomfeatures = self.inst.roomfeatures
        eventfeatures = self.inst.eventfeatures
        eventavailability = self.inst.eventavailability
        eventevent = self.inst.eventevent

        eventslots = self.eventslots
        eventrooms = self.eventrooms

        distancetofeasibility = 0
        unplaced = 0

        for e in range(noevents):
            if eventslots[e] == -1:
                print(f"Event {e} does not have a timeslot assigned")
            if eventrooms[e] == -1:
                print(f"Event {e} does not have a room assigned")
            if eventslots[e] == -1:
                unplaced += 1
                for s in range(nostudents):
                    if attends[e][s]:
                        distancetofeasibility += 1

        unsuitablerooms = 0
        unsuitableslots = 0

        for e in range(noevents):
            size = sum(1 for s in range(nostudents) if attends[e][s])
            badroom = False

            if eventrooms[e] != -1 and roomsizes[eventrooms[e]] < size:
                print(f"Event {e} requires a room of size {size}")
                print(
                    f"It has been assigned a room ({eventrooms[e]}) of size {roomsizes[eventrooms[e]]}"
                )
                badroom = True

            for f in range(nofeatures):
                if eventrooms[e] != -1:
                    if eventfeatures[e][f] and not roomfeatures[eventrooms[e]][f]:
                        print(f"Event {e} requires feature {f}")
                        print(
                            f"It has been assigned a room ({eventrooms[e]}) without feature {f}"
                        )
                        badroom = True
                    if badroom:
                        unsuitablerooms += 1

            if eventslots[e] != -1 and not eventavailability[eventslots[e]][e]:
                print(
                    f"Event {e} has been assigned slot {eventslots[e]} and is not available at that time"
                )
                unsuitableslots += 1

        orderclash = 0
        for eventa in range(noevents):
            for eventb in range(noevents):
                if eventevent[eventa][eventb] == 1:
                    if eventslots[eventa] != -1 and eventslots[eventb] != -1:
                        if eventslots[eventa] <= eventslots[eventb]:
                            print(
                                f"Event {eventa} (slot {eventslots[eventa]}) must take place after "
                                f"event {eventb} (slot {eventslots[eventb]}) but does not."
                            )
                            orderclash += 1

        studentavailability = [[True] * nostudents for _ in range(SLOTS_PER_WEEK)]

        studentclashes = 0
        for g in range(nostudents):
            for e in range(noevents):
                for f in range(e):
                    if (
                        eventslots[e] != -1
                        and eventslots[f] != -1
                        and attends[e][g]
                        and attends[f][g]
                        and eventslots[e] == eventslots[f]
                    ):
                        print(
                            f"Student {g} has to attend both event {e} and event {f} in slot {eventslots[e]}"
                        )
                        studentclashes += 1

                if eventslots[e] != -1 and attends[e][g]:
                    studentavailability[eventslots[e]][g] = False

        roomclashes = 0
        for e in range(noevents):
            for f in range(e):
                if (
                    eventslots[e] != -1
                    and eventslots[f] != -1
                    and eventrooms[e] != -1
                    and eventrooms[f] != -1
                    and eventslots[e] == eventslots[f]
                    and eventrooms[e] == eventrooms[f]
                ):
                    print(
                        f"Events {e} and event {f} both occur in slot {eventslots[e]} and room {eventrooms[e]}"
                    )
                    roomclashes += 1

        longintensive = 0
        for g in range(nostudents):
            for d in range(DAYS):
                count = 0
                for t in range(SLOTS_PER_DAY):
                    slot = d * SLOTS_PER_DAY + t
                    if not studentavailability[slot][g]:
                        count += 1
                    else:
                        count = 0
                    if count >= 3:
                        print(f"Student {g} has a set of three events up to slot {slot}")
                        longintensive += 1

        print("\n")

        single = 0
        for g in range(nostudents):
            for d in range(DAYS):
                count = 0
                badslot = -1
                for t in range(SLOTS_PER_DAY):
                    slot = d * SLOTS_PER_DAY + t
                    if not studentavailability[slot][g]:
                        count += 1
                        badslot = slot
                if count == 1:
                    print(
                        f"Student {g} has an event in slot {badslot} which is the only one on that day"
                    )
                    single += 1

        endofday = 0
        for g in range(nostudents):
            for slot in END_OF_DAY_SLOTS:
                if not studentavailability[slot][g]:
                    print(f"Student {g} has an event in slot {slot} which is at the end of a day")
                    endofday += 1

        print(f"\nNumber of unsuitable rooms = {unsuitablerooms}")
        print(f"Number of unsuitable slots = {unsuitableslots}")
        print(f"Number of ordering problems = {orderclash}")
        print(f"Number of student clashes = {studentclashes}")
        print(f"Number of room clashes = {roomclashes}\n")

        if orderclash + unsuitableslots + unsuitablerooms + studentclashes + roomclashes:
            print("***This solution file does not give a valid timetable***")

        print(f"\nNumber of unplaced events = {unplaced}")
        print(f"Distance to feasibility = {distancetofeasibility}\n")

        print(
            "Penalty for students having three or more events in a row = "
            f"{longintensive}"
        )
        print(f"Penalty for students having single events on a day = {single}")
        print(f"Penalty for students having end of day events = {endofday}")

        total_soft = longintensive + single + endofday
        print(f"\nTotal soft constraint penalty = {total_soft}\n")


def resolve_paths(base_or_tim: str, sln_path: str | None) -> tuple[Path, Path]:
    p = Path(base_or_tim)

    if p.suffix == ".tim":
        tim_path = p
        if sln_path is not None:
            solution_path = Path(sln_path)
        else:
            solution_path = p.with_suffix(".sln")
    else:
        tim_path = p.with_suffix(".tim")
        solution_path = Path(sln_path) if sln_path is not None else p.with_suffix(".sln")

    return tim_path, solution_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ITC-2007 Track 2 validator (Python port of validator_track2.cpp)"
    )
    parser.add_argument(
        "instance",
        help="Instance stem or .tim path. Example: data/itc2007_track2/comp-2007-2-1",
    )
    parser.add_argument(
        "--solution",
        help="Optional .sln path. If omitted, inferred from instance stem/path.",
        default=None,
    )
    args = parser.parse_args()

    tim_path, sln_path = resolve_paths(args.instance, args.solution)

    if not tim_path.exists():
        raise FileNotFoundError(f"Could not open instance file: {tim_path}")
    if not sln_path.exists():
        raise FileNotFoundError(f"Could not open solution file: {sln_path}")

    validator = ValidatorTrack2.from_files(tim_path, sln_path)
    validator.run()


if __name__ == "__main__":
    main()
