class Course:
    def __init__(self, name: str, teacher: str, lectures: int, min_working_days: int, students: int):
        self._name = name
        self._teacher = teacher
        self._lectures = lectures
        self._min_working_days = min_working_days
        self._students = students

    @property
    def name(self) -> str:
        return self._name

    @property
    def teacher(self) -> str:
        return self._teacher

    @property
    def lectures(self) -> int:
        return self._lectures

    @property
    def students(self) -> int:
        return self._students

    @property
    def min_working_days(self) -> int:
        return self._min_working_days

    def __repr__(self):
        return (f"Course(name={self._name}, teacher={self._teacher}, "
                f"lectures={self._lectures}, min_working_days={self._min_working_days}, "
                f"students={self._students})")

    @staticmethod
    def from_string(s: str) -> "Course":
        parts = s.split()
        if len(parts) != 5:
            raise ValueError("Expected 5 fields: name teacher lectures min_working_days students")
        name, teacher, lectures, min_working_days, students = parts
        return Course(name, teacher, int(lectures), int(min_working_days), int(students))
