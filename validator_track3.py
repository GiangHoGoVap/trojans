import sys
from header.faculty import Faculty
from header.timetable import Timetable


class Validator:
    def __init__(self, faculty: Faculty, timetable: Timetable):
        self.in_ = faculty
        self.out = timetable

    # ---------------- COSTS ----------------
    def costs_on_lectures(self):
        cost = 0
        for c in range(self.in_.Courses()):
            lectures = sum(1 for p in range(self.in_.Periods()) if self.out(c, p) != 0)
            expected = self.in_.CourseVector(c).lectures
            if lectures < expected:
                cost += expected - lectures
            elif lectures > expected:
                cost += lectures - expected
        return cost

    def costs_on_conflicts(self):
        cost = 0
        for c1 in range(self.in_.Courses()):
            for c2 in range(c1 + 1, self.in_.Courses()):
                if self.in_.Conflict(c1, c2):
                    for p in range(self.in_.Periods()):
                        if self.out(c1, p) != 0 and self.out(c2, p) != 0:
                            cost += 1
        return cost

    def costs_on_availability(self):
        cost = 0
        for c in range(self.in_.Courses()):
            for p in range(self.in_.Periods()):
                if self.out(c, p) != 0 and not self.in_.Available(c, p):
                    cost += 1
        return cost

    def costs_on_room_occupation(self):
        cost = 0
        for p in range(self.in_.Periods()):
            for r in range(1, self.in_.Rooms() + 1):
                if self.out.RoomLectures(r, p) > 1:
                    cost += self.out.RoomLectures(r, p) - 1
        return cost

    def costs_on_room_capacity(self):
        cost = 0
        for c in range(self.in_.Courses()):
            for p in range(self.in_.Periods()):
                r = self.out(c, p)
                if r != 0 and self.in_.RoomVector(r).capacity < self.in_.CourseVector(c).students:
                    cost += self.in_.CourseVector(c).students - self.in_.RoomVector(r).capacity
        return cost

    def costs_on_min_working_days(self):
        cost = 0
        for c in range(self.in_.Courses()):
            if self.out.WorkingDays(c) < self.in_.CourseVector(c).min_working_days:
                cost += self.in_.CourseVector(c).min_working_days - self.out.WorkingDays(c)
        return cost

    def costs_on_curriculum_compactness(self):
        cost = 0
        ppd = self.in_.PeriodsPerDay()
        for g in range(self.in_.Curricula()):
            for p in range(self.in_.Periods()):
                if self.out.CurriculumPeriodLectures(g, p) > 0:
                    left = self.out.CurriculumPeriodLectures(g, p - 1) if p > 0 else 0
                    right = self.out.CurriculumPeriodLectures(g, p + 1) if p < self.in_.Periods() - 1 else 0

                    if p % ppd == 0 and right == 0:
                        cost += self.out.CurriculumPeriodLectures(g, p)
                    elif p % ppd == ppd - 1 and left == 0:
                        cost += self.out.CurriculumPeriodLectures(g, p)
                    elif left == 0 and right == 0:
                        cost += self.out.CurriculumPeriodLectures(g, p)
        return cost

    def costs_on_room_stability(self):
        cost = 0
        for c in range(self.in_.Courses()):
            if self.out.UsedRoomsNo(c) > 1:
                cost += self.out.UsedRoomsNo(c) - 1
        return cost

    # ---------------- VIOLATION PRINTS ----------------
    def print_violations_on_lectures(self):
        for c in range(self.in_.Courses()):
            lectures = sum(1 for p in range(self.in_.Periods()) if self.out(c, p) != 0)
            expected = self.in_.CourseVector(c).lectures
            if lectures < expected:
                print(f"[H] Too few lectures for course {self.in_.CourseVector(c).name}")
            elif lectures > expected:
                print(f"[H] Too many lectures for course {self.in_.CourseVector(c).name}")

    def print_violations_on_conflicts(self):
        for c1 in range(self.in_.Courses()):
            for c2 in range(c1 + 1, self.in_.Courses()):
                if self.in_.Conflict(c1, c2):
                    for p in range(self.in_.Periods()):
                        if self.out(c1, p) != 0 and self.out(c2, p) != 0:
                            print(f"[H] Courses {self.in_.CourseVector(c1).name} and {self.in_.CourseVector(c2).name} "
                                  f"have both a lecture at period {p} "
                                  f"(day {p // self.in_.PeriodsPerDay()}, timeslot {p % self.in_.PeriodsPerDay()})")

    def print_violations_on_availability(self):
        for c in range(self.in_.Courses()):
            for p in range(self.in_.Periods()):
                if self.out(c, p) != 0 and not self.in_.Available(c, p):
                    print(f"[H] Course {self.in_.CourseVector(c).name} has a lecture at unavailable period {p} "
                          f"(day {p // self.in_.PeriodsPerDay()}, timeslot {p % self.in_.PeriodsPerDay()})")

    def print_violations_on_room_occupation(self):
        for p in range(self.in_.Periods()):
            for r in range(1, self.in_.Rooms() + 1):
                if self.out.RoomLectures(r, p) > 1:
                    msg = (f"[H] {self.out.RoomLectures(r, p)} lectures in room {self.in_.RoomVector(r).name} "
                           f"the period {p} (day {p // self.in_.PeriodsPerDay()}, timeslot {p % self.in_.PeriodsPerDay()})")
                    if self.out.RoomLectures(r, p) > 2:
                        msg += f" [{self.out.RoomLectures(r, p) - 1} violations]"
                    print(msg)

    def print_violations_on_room_capacity(self):
        for c in range(self.in_.Courses()):
            for p in range(self.in_.Periods()):
                r = self.out(c, p)
                if r != 0 and self.in_.RoomVector(r).capacity < self.in_.CourseVector(c).students:
                    print(f"[S({self.in_.CourseVector(c).students - self.in_.RoomVector(r).capacity})] "
                          f"Room {self.in_.RoomVector(r).name} too small for course {self.in_.CourseVector(c).name} "
                          f"the period {p} (day {p // self.in_.PeriodsPerDay()}, timeslot {p % self.in_.PeriodsPerDay()})")

    def print_violations_on_min_working_days(self):
        for c in range(self.in_.Courses()):
            if self.out.WorkingDays(c) < self.in_.CourseVector(c).min_working_days:
                print(f"[S({self.in_.MIN_WORKING_DAYS_COST})] The course {self.in_.CourseVector(c).name} "
                      f"has only {self.out.WorkingDays(c)} days of lecture")

    def print_violations_on_curriculum_compactness(self):
        ppd = self.in_.PeriodsPerDay()
        for g in range(self.in_.Curricula()):
            for p in range(self.in_.Periods()):
                if self.out.CurriculumPeriodLectures(g, p) > 0:
                    if self.out.CurriculumPeriodLectures(g, p) > 0:
                        left = self.out.CurriculumPeriodLectures(g, p - 1) if p > 0 else 0
                        right = self.out.CurriculumPeriodLectures(g, p + 1) if p < self.in_.Periods() - 1 else 0

                        if (p % ppd == 0 and right == 0) or (p % ppd == ppd - 1 and left == 0) or (left == 0 and right == 0):
                            print(f"[S({self.in_.CURRICULUM_COMPACTNESS_COST})] Curriculum {self.in_.CurriculaVector(g).name} "
                                  f"has an isolated lecture at period {p} "
                                  f"(day {p // self.in_.PeriodsPerDay()}, timeslot {p % self.in_.PeriodsPerDay()})")
 
    def print_violations_on_room_stability(self):
        for c in range(self.in_.Courses()):
            if self.out.UsedRoomsNo(c) > 1:
                print(f"[S({(self.out.UsedRoomsNo(c) - 1) * self.in_.ROOM_STABILITY_COST})] "
                      f"Course {self.in_.CourseVector(c).name} uses {self.out.UsedRoomsNo(c)} different rooms")

    # ---------------- PUBLIC API ----------------
    def print_costs(self):
        print("Violations of Lectures (hard) :", self.costs_on_lectures())
        print("Violations of Conflicts (hard) :", self.costs_on_conflicts())
        print("Violations of Availability (hard) :", self.costs_on_availability())
        print("Violations of RoomOccupation (hard) :", self.costs_on_room_occupation())
        print("Cost of RoomCapacity (soft) :", self.costs_on_room_capacity())
        print("Cost of MinWorkingDays (soft) :", self.costs_on_min_working_days() * self.in_.MIN_WORKING_DAYS_COST)
        print("Cost of CurriculumCompactness (soft) :", self.costs_on_curriculum_compactness() * self.in_.CURRICULUM_COMPACTNESS_COST)
        print("Cost of RoomStability (soft) :", self.costs_on_room_stability() * self.in_.ROOM_STABILITY_COST)

    def print_violations(self):
        self.print_violations_on_lectures()
        self.print_violations_on_conflicts()
        self.print_violations_on_availability()
        self.print_violations_on_room_occupation()
        self.print_violations_on_room_capacity()
        self.print_violations_on_min_working_days()
        self.print_violations_on_curriculum_compactness()
        self.print_violations_on_room_stability()

    def print_total_cost(self):
        violations = (
            self.costs_on_lectures()
            + self.costs_on_conflicts()
            + self.costs_on_availability()
            + self.costs_on_room_occupation()
        )
        if violations > 0:
            print(f"Violations = {violations}, ", end="")
        total_cost = (
            self.costs_on_room_capacity()
            + self.costs_on_min_working_days() * self.in_.MIN_WORKING_DAYS_COST
            + self.costs_on_curriculum_compactness() * self.in_.CURRICULUM_COMPACTNESS_COST
            + self.costs_on_room_stability() * self.in_.ROOM_STABILITY_COST
        )
        print("Total Cost =", total_cost)


# ---------------- MAIN ----------------
def main():
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <input_file> <solution_file>")
        sys.exit(1)

    input_faculty = Faculty(sys.argv[1])
    output_tt = Timetable(input_faculty, sys.argv[2])
    validator = Validator(input_faculty, output_tt)

    validator.print_violations()
    print()
    validator.print_costs()
    print()
    if output_tt.Warnings() > 0:
        print(f"There are {output_tt.Warnings()} warnings!")
    print("Summary: ", end="")
    validator.print_total_cost()


if __name__ == "__main__":
    main()