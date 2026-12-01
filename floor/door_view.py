from dataclasses import dataclass

from floor.doors import DoorDirectory


@dataclass(frozen=True)
class DoorSnapshot:
    registered: frozenset[str]
    open_doors: frozenset[str]


def read_door_snapshot(directory: DoorDirectory) -> DoorSnapshot:
    doors = directory.list_doors()
    return DoorSnapshot(frozenset(door.id for door in doors),
                        frozenset(door.id for door in doors if door.is_open))
