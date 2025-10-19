class Room:
    def __init__(self, name: str = "", capacity: int = 0):
        self._name = name
        self._capacity = capacity

    @property
    def name(self) -> str:
        return self._name

    @property
    def capacity(self) -> int:
        return self._capacity

    def __repr__(self):
        return f"Room(name={self._name}, capacity={self._capacity})"

    @staticmethod
    def from_input(line: str) -> "Room":
        name, cap = line.split()
        return Room(name, int(cap))
