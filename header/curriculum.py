class Curriculum:
    def __init__(self, name: str = ""):
        self._name = name
        self._members: list[int] = []

    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, n: str):
        self._name = n

    @property
    def members(self) -> list[int]:
        return self._members  

    def size(self) -> int:
        return len(self._members)

    def add_member(self, e: int):
        self._members.append(e)

    def __getitem__(self, i: int) -> int:
        return self._members[i]

    def __repr__(self):
        return f"Curriculum(name={self._name}, members={self._members})"
