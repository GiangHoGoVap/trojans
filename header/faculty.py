from typing import List
from header.course import Course
from header.room import Room
from header.curriculum import Curriculum


class Faculty:
    MIN_WORKING_DAYS_COST = 5
    CURRICULUM_COMPACTNESS_COST = 2
    ROOM_STABILITY_COST = 1

    def __init__(self, file_name: str):
        self.name: str = ""
        self.courses: int = 0
        self.rooms: int = 0
        self.curricula: int = 0
        self.periods: int = 0
        self.periods_per_day: int = 0

        self.course_vect: List[Course] = []
        self.room_vect: List[Room] = []
        self.curricula_vect: List[Curriculum] = []

        self.availability: List[List[bool]] = []
        self.conflict: List[List[bool]] = []

        try:
            with open(file_name, "r") as f:
                tokens = f.read().split()
        except FileNotFoundError:
            raise RuntimeError("Input file does not exist!")

        it = iter(tokens)
        next(it)  # skip "Name"
        self.name = next(it)

        next(it); self.courses = int(next(it))
        next(it); self.rooms = int(next(it))
        next(it); days = int(next(it))
        next(it); self.periods_per_day = int(next(it))
        next(it); self.curricula = int(next(it))
        next(it); constraints = int(next(it))

        self.periods = days * self.periods_per_day

        # Prepare storage
        self.course_vect = [None] * self.courses
        self.room_vect = [None] * (self.rooms + 1)  # index 0 = dummy
        self.curricula_vect = [Curriculum() for _ in range(self.curricula)]
        self.availability = [[True] * self.periods for _ in range(self.courses)]
        self.conflict = [[False] * self.courses for _ in range(self.courses)]

        # Read courses
        next(it)  # "COURSES"
        for i in range(self.courses):
            name, teacher, lectures, min_days, students = next(it), next(it), int(next(it)), int(next(it)), int(next(it))
            self.course_vect[i] = Course(name, teacher, lectures, min_days, students)

        # Read rooms
        next(it)  # "ROOMS"
        for i in range(1, self.rooms + 1):
            room_name, cap = next(it), int(next(it))
            self.room_vect[i] = Room(room_name, cap)

        # Read curricula
        next(it)  # "CURRICULA"
        for i in range(self.curricula):
            cur_name, cur_size = next(it), int(next(it))
            self.curricula_vect[i].name = cur_name
            members = []
            for j in range(cur_size):
                cname = next(it)
                c_idx = self.course_index(cname)
                self.curricula_vect[i].add_member(c_idx)
                # set conflicts with previous members
                for prev in members:
                    self.conflict[c_idx][prev] = True
                    self.conflict[prev][c_idx] = True
                members.append(c_idx)

        # Read constraints
        next(it)  # "UNAVAILABILITY"
        for _ in range(constraints):
            cname, day_idx, period_idx = next(it), int(next(it)), int(next(it))
            p = day_idx * self.periods_per_day + period_idx
            c = self.course_index(cname)
            self.availability[c][p] = False

        # Teacher conflicts
        for c1 in range(self.courses - 1):
            for c2 in range(c1 + 1, self.courses):
                if self.course_vect[c1].teacher == self.course_vect[c2].teacher:
                    self.conflict[c1][c2] = True
                    self.conflict[c2][c1] = True

    # -------------------
    # Accessor methods
    # -------------------
    def Courses(self): return self.courses
    def Rooms(self): return self.rooms
    def Curricula(self): return self.curricula
    def Periods(self): return self.periods
    def PeriodsPerDay(self): return self.periods_per_day
    def Days(self): return self.periods // self.periods_per_day
    def Available(self, c, p): return self.availability[c][p]
    def Conflict(self, c1, c2): return self.conflict[c1][c2]
    def CourseVector(self, i): return self.course_vect[i]
    def RoomVector(self, i): return self.room_vect[i]
    def CurriculaVector(self, i): return self.curricula_vect[i]
    def Name(self): return self.name

    # -------------------
    # Index helpers
    # -------------------
    def course_index(self, name: str) -> int:
        for i, c in enumerate(self.course_vect):
            if c.name == name:
                return i
        return -1

    def curriculum_index(self, name: str) -> int:
        for i, c in enumerate(self.curricula_vect):
            if c.name == name:
                return i
        return -1

    def room_index(self, name: str) -> int:
        for i, r in enumerate(self.room_vect):
            if r and r.name == name:
                return i
        return -1

    def curriculum_member(self, c: int, g: int) -> bool:
        return c in self.curricula_vect[g].members
