from typing import List
from header.faculty import Faculty
import sys


class Timetable:
    """
    Python port of the C++ Timetable class.
    - 'in_fac' is a Faculty instance (kept as a reference)
    - tt[c][p] == 0 means course c not scheduled at period p
      room indices follow the same convention as in Faculty (1..R)
    """

    def __init__(self, in_fac: Faculty, file_name: str):
        self.in_fac: Faculty = in_fac
        self.warnings: int = 0

        # timetable matrix: courses x periods, 0 means not scheduled (same as C++)
        self.tt: List[List[int]] = [
            [0 for _ in range(self.in_fac.Periods())] for _ in range(self.in_fac.Courses())
        ]

        # redundant data
        self.room_lectures: List[List[int]] = [
            [0 for _ in range(self.in_fac.Periods())] for _ in range(self.in_fac.Rooms() + 1)
        ]
        self.curriculum_period_lectures: List[List[int]] = [
            [0 for _ in range(self.in_fac.Periods())] for _ in range(self.in_fac.Curricula())
        ]
        self.course_daily_lectures: List[List[int]] = [
            [0 for _ in range(self.in_fac.Days())] for _ in range(self.in_fac.Courses())
        ]
        self.working_days: List[int] = [0 for _ in range(self.in_fac.Courses())]
        self.used_rooms: List[List[int]] = [[] for _ in range(self.in_fac.Courses())]

        # Read file and populate tt
        try:
            with open(file_name, "r") as f:
                # each line: course_name room_name day period
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    parts = line.split()
                    if len(parts) < 4:
                        # skip malformed lines
                        continue
                    course_name, room_name, day_str, period_str = parts[0], parts[1], parts[2], parts[3]

                    try:
                        day = int(day_str)
                        period = int(period_str)
                    except ValueError:
                        # malformed day/period
                        self.warnings += 1
                        print(f"WARNING: Malformed day/period in line: {line}", file=sys.stderr)
                        continue

                    c = self.in_fac.course_index(course_name)
                    if c == -1:
                        print(f"WARNING: Nonexisting course {course_name} (entry skipped)", file=sys.stderr)
                        self.warnings += 1
                        continue

                    r = self.in_fac.room_index(room_name)
                    if r == -1:
                        print(f"WARNING: Nonexisting room {room_name} (entry skipped)", file=sys.stderr)
                        self.warnings += 1
                        continue

                    if day >= self.in_fac.Days():
                        print(f"WARNING: Nonexisting day {day} (entry skipped)", file=sys.stderr)
                        self.warnings += 1
                        continue

                    if period >= self.in_fac.PeriodsPerDay():
                        print(f"WARNING: Nonexisting period {period} (entry skipped)", file=sys.stderr)
                        self.warnings += 1
                        continue

                    p = day * self.in_fac.PeriodsPerDay() + period
                    if self.tt[c][p] != 0:
                        print(f"WARNING: Course {course_name} already scheduled at period {p} (entry skipped)", file=sys.stderr)
                        self.warnings += 1
                        continue

                    self.tt[c][p] = r
        except FileNotFoundError:
            print("Output file does not exist!", file=sys.stderr)
            raise

        # Build redundant bookkeeping
        self.UpdateRedundantData()

    # Accessors
    def __call__(self, i: int, j: int) -> int:
        return self.tt[i][j]

    def set_entry(self, i: int, j: int, value: int) -> None:
        self.tt[i][j] = value

    def RoomLectures(self, i: int, j: int) -> int:
        return self.room_lectures[i][j]

    def CurriculumPeriodLectures(self, i: int, j: int) -> int:
        return self.curriculum_period_lectures[i][j]

    def CourseDailyLectures(self, i: int, j: int) -> int:
        return self.course_daily_lectures[i][j]

    def WorkingDays(self, i: int) -> int:
        return self.working_days[i]

    def UsedRoomsNo(self, i: int) -> int:
        return len(self.used_rooms[i])

    def UsedRooms(self, i: int, j: int) -> int:
        return self.used_rooms[i][j]

    def InsertUsedRoom(self, i: int, j: int) -> None:
        self.used_rooms[i].append(j)

    def Warnings(self) -> int:
        return self.warnings

    def UpdateRedundantData(self) -> None:
        # Clear arrays
        for r in range(1, self.in_fac.Rooms() + 1):
            for p in range(self.in_fac.Periods()):
                self.room_lectures[r][p] = 0

        for g in range(self.in_fac.Curricula()):
            for p in range(self.in_fac.Periods()):
                self.curriculum_period_lectures[g][p] = 0

        # Count room lectures
        for c in range(self.in_fac.Courses()):
            for p in range(self.in_fac.Periods()):
                r = self.tt[c][p]
                if r != 0:
                    self.room_lectures[r][p] += 1

        # Curriculum period lectures
        for c in range(self.in_fac.Courses()):
            for g in range(self.in_fac.Curricula()):
                if self.in_fac.curriculum_member(c, g):
                    for p in range(self.in_fac.Periods()):
                        if self.tt[c][p] != 0:
                            self.curriculum_period_lectures[g][p] += 1

        # Course daily lectures and working days
        for c in range(self.in_fac.Courses()):
            self.working_days[c] = 0
            for d in range(self.in_fac.Days()):
                cnt = 0
                start = d * self.in_fac.PeriodsPerDay()
                end = (d + 1) * self.in_fac.PeriodsPerDay()
                for p in range(start, end):
                    if self.tt[c][p] != 0:
                        cnt += 1
                self.course_daily_lectures[c][d] = cnt
                if cnt >= 1:
                    self.working_days[c] += 1

        # Used rooms per course
        for c in range(self.in_fac.Courses()):
            self.used_rooms[c].clear()
            for p in range(self.in_fac.Periods()):
                r = self.tt[c][p]
                if r != 0:
                    if r not in self.used_rooms[c]:
                        self.used_rooms[c].append(r)
