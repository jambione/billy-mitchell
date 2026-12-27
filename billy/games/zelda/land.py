"""The lie of the land: where Link can walk, and about how long it takes.

The game looks only at the ground at his feet, the lower half of him. Going up or down there are two tiles in his way, and
of those the one with the higher number decides. A tile below a certain number can be walked on, and so can a few of the
others (measured on 45 screens, `tests/test_zelda_land.py`). With the ladder he crosses water that isn't wider than it is
long, straight on, and with the raft he sails north from a dock and back.

A place is a room, the row his feet are in and the left column he is in, in one number.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator

from ...skills.strolling import Plane
from .memory import OPENED
from .rom import ABOVE, ACROSS, EAST, HIGH, LOST_HILLS, LOST_WOODS, NORTH, ROOMS, SIDES, SOUTH, WEST, WIDE, Rom

SOLID = 0x89, 0x78                         # the first tile nobody can walk on, above ground and in a dungeon
SOFT = {0x8D, 0x91, 0x9C, 0xAC, 0xAD, 0xCC, 0xD2, 0xD5, 0xDF}      # ... apart from these
STAIRS = {0x70, 0x71, 0x72, 0x73}
WAYS_IN = STAIRS | {0x24}, STAIRS          # above ground a dark doorway takes him in, too

WATER = frozenset(range(0x8D, 0x99)), frozenset({0xF4})
A_LADDER = 3                               # tiles it bridges, from one that carries him to the next
DOCKS = {0x55: 16, 0x3F: 12}               # the screens to sail from, and in which column
NO_ROCK = 0x1F, 16                         # a screen and a column in its northern wall where there is only a picture of rock
ASHORE, ABOARD, A_CROSSING = 11, 10, 170.0             # the rows where a crossing ends and begins, and frames it takes

A_TILE = 8 / 1.5                           # frames
A_DOOR = {WEST: 130.0, EAST: 130.0, NORTH: 100.0, SOUTH: 100.0}      # until he can walk on in the next room
LEAVES_BY = {LOST_WOODS: EAST, LOST_HILLS: WEST}       # out of a maze there is one way, unless he knows the other
TOP, BOTTOM, LAST = 1, HIGH - 1, WIDE - 2  # the rows and the column from which he walks out of a screen
AT_THE_DOOR = {NORTH: (15, 5), SOUTH: (15, 17), WEST: (4, 11), EAST: (26, 11)}       # in a dungeon: column and row
OPPOSITE = {NORTH: SOUTH, SOUTH: NORTH, EAST: WEST, WEST: EAST}


def place(room: int, column: int, row: int) -> int:
    return room << 10 | row << 5 | column


def where(place: int) -> tuple[int, int, int]:
    """The room, the column and the row."""
    return place >> 10, place & 31, place >> 5 & 31


class Land(Plane):
    """A level as he finds it: rooms that he isn't in as the cartridge has them, his own as it looks now."""

    size = ROOMS << 10

    def __init__(self, rom: Rom, level: int, room: int, tiles: bytes, notes: bytes, through: frozenset[str] = frozenset(),
                 ladder: bool = False, raft: bool = False, barred: frozenset[int] = frozenset()) -> None:
        """`through`: the doors of this dungeon room he may go by. `barred`: screens to stay away from."""
        self.rom, self.level, self.room, self.tiles, self.notes = rom, level, room, tiles, notes
        self.through, self.barred, self.ladder, self.raft = through, barred, ladder, raft
        self._water = WATER[level != ABOVE]
        # When he has played to a lake and it has run dry it is still drawn with the same tiles, only the stairs are new.
        self._dry = WATER[0] if level == ABOVE and room in rom.by_flute and not STAIRS.isdisjoint(tiles) else frozenset()
        self._solid, self._ways_in = SOLID[level != ABOVE], WAYS_IN[level != ABOVE]
        self._clear: dict[int, bool] = {}

    def tile(self, room: int, column: int, row: int) -> int:
        if room == self.room:
            return self.tiles[HIGH * column + row]
        if self.level != ABOVE:
            return 0
        return self.rom.tiles(ABOVE, room)[row][column]

    def is_clear(self, at: int) -> bool:
        """Can he stand there? A way in isn't a place to stand: it takes him in."""
        known = self._clear.get(at)
        if known is None:
            room, column, row = where(at)
            known = self.level == ABOVE and room not in self.barred and (room, column) == NO_ROCK and TOP <= row <= 4
            if not known and 0 <= column <= LAST and TOP <= row <= BOTTOM and room not in self.barred:
                tiles = self.tile(room, column, row), self.tile(room, column + 1, row)
                highest = max(tiles)
                known = (highest < self._solid or highest in SOFT or highest in self._dry) and (
                    not self._ways_in.issuperset(tiles))
            self._clear[at] = known
        return known

    def carries(self, room: int, column: int, row: int, dx: int, dy: int) -> bool:
        """Can he be there while he goes that way or the opposite one?"""
        if not (0 <= column <= LAST and TOP <= row <= BOTTOM):
            return False
        return self.is_clear(place(room, column, row)) or self.ladder and self._bridged(room, column, row, dx, dy)

    def is_wet(self, room: int, column: int, row: int) -> bool:
        """Does it take the ladder to be there?"""
        return self.ladder and not self.is_clear(place(room, column, row)) and not self._water.isdisjoint(
            (self.tile(room, column, row), self.tile(room, column + 1, row)))

    def _takes_him_in(self, room: int, column: int, row: int) -> bool:
        return column < LAST and self._ways_in.issuperset((self.tile(room, column, row), self.tile(room, column + 1, row)))

    def _bridged(self, room: int, column: int, row: int, dx: int, dy: int) -> bool:
        """Is that water with firm ground before and behind, near enough for the ladder?"""
        gap = 1
        for way in 1, -1:
            for n in range(A_LADDER + 1):
                x, y = column + way * n * dx, row + way * n * dy
                if not (0 <= x <= LAST and TOP <= y <= BOTTOM):
                    return False
                if self.is_clear(place(room, x, y)) or self._takes_him_in(room, x, y):
                    break
                if not (tiles := {self.tile(room, x, y), self.tile(room, x + 1, y)}) & self._water or any(
                        t >= self._solid and t not in self._water for t in tiles):
                    return False
                gap += n > 0
            else:
                return False
        return gap <= A_LADDER

    def ways_to(self, at: int) -> Iterator[tuple[int, float]]:
        room, column, row = where(at)
        for dx, dy in (1, 0), (-1, 0), (0, 1), (0, -1):
            if self.carries(room, column + dx, row + dy, dx, dy) and (
                    not self.is_wet(room, column, row) or self.carries(room, column, row, dx, dy)):
                yield place(room, column + dx, row + dy), A_TILE
        if self.raft and self.level == ABOVE:
            if DOCKS.get(room + ACROSS) == column and row == BOTTOM:
                yield place(room + ACROSS, column, ABOARD), A_CROSSING
            elif DOCKS.get(room) == column and row == ASHORE:
                yield place(room - ACROSS, column, BOTTOM), A_CROSSING
        yield from self._from_the_next(room, column, row)

    def _from_the_next(self, room: int, column: int, row: int) -> Iterator[tuple[int, float]]:
        if self.level != ABOVE:                              # only out of the room he is in
            for side in self.through:
                if room == self.room + SIDES[side] and (column, row) == AT_THE_DOOR[OPPOSITE[side]]:
                    yield place(self.room, *AT_THE_DOOR[side]), A_DOOR[side]
            return
        across, down = room % ACROSS, room // ACROSS
        for comes, going, before in (
                (column == 0 and across > 0, EAST, (room - 1, LAST, row)),
                (column == LAST and across < ACROSS - 1, WEST, (room + 1, 0, row)),
                (row == TOP and down > 0, SOUTH, (room - ACROSS, column, BOTTOM)),
                (row == BOTTOM and down < ROOMS // ACROSS - 1, NORTH, (room + ACROSS, column, TOP))):
            if comes and LEAVES_BY.get(before[0], going) == going and self.is_clear(there := place(*before)):
                yield there, A_DOOR[going]

    def ways_in(self, room: int) -> list[int]:
        """Where his feet are when a dark doorway or a staircase on this screen takes him in."""
        return [place(room, column, row) for column in range(LAST + 1) for row in range(TOP, BOTTOM + 1)
                if self.tile(room, column, row) in self._ways_in and self.tile(room, column + 1, row) in self._ways_in]

    def beside(self, room: int, column: int, row: int, reach: int = 1) -> Iterable[int]:
        """Places from which he touches what lies in this column and row."""
        return [at for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                if self.is_clear(at := place(room, column + dx, row + dy))]


def is_open(notes: bytes, room: int) -> bool:
    """Has what is hidden on this screen come to light?"""
    return bool(notes[room] & OPENED)
