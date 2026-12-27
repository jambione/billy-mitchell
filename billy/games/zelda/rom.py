"""What the cartridge itself says about Hyrule: every screen and dungeon room, their doors, secrets and treasures.

As with Metroid the user's own cartridge is the best map there is. Everything here is held against what the game builds in
its memory (`tests/test_zelda_rom.py`). Addresses are the console's, inside one of the cartridge's banks of 16 KB:

  a room         six tables of 128 bytes, a byte for each room: bank 6 $8400 above ground, $8700 the first six dungeons,
                 $8A00 the last three
  a layout       above ground 16 columns, bank 5 $9418; in a dungeon 12, bank 5 $A0DE: which column of which list
  a column       squares from top to bottom, 11 above ground, 7 in a dungeon; the first one has the highest bit set
  a square       2x2 tiles of 8 pixels: bank 5 $A97C and $A9B4 above ground, $A718 in a dungeon
  a dungeon      bank 6 $9300, 252 bytes each: where it begins, where its treasure is
  a cave         bank 6 $8600, three things each, and what they cost, 60 bytes on

There is a second quest, for whoever has rescued Zelda once: the same land with a few screens changed, and nine other
dungeons. The game writes those over what it has loaded of the first quest, and `in_quest` does the same here:

  its dungeons   the same six tables, bank 6 $8D00 and $9000, and what differs in the 252 bytes, by a list at $83A2
  its screens    eight by a list at $815F, seven more by the code before it
"""
from __future__ import annotations

from collections.abc import Iterator
from functools import cache, cached_property
from pathlib import Path
from typing import NamedTuple

from ... import config

ROM_FILE = config.ROMS_DIR / "zelda.nes"
HEADER, BANK_SIZE, SIZE = 16, 0x4000, 0x20000
ROOMS, ACROSS = 128, 16                    # rooms on a map, and how many of them side by side
WIDE, HIGH = 32, 22                        # a room in tiles
ABOVE = 0                                  # the level that isn't a dungeon
LEVELS = range(1, 10)

NORTH, SOUTH, EAST, WEST = "north", "south", "east", "west"
SIDES = {NORTH: -ACROSS, SOUTH: ACROSS, WEST: -1, EAST: 1}
# What is in a wall of a dungeon room. Two kinds of wall let whoever walks against them for long enough through.
OPEN, WALL, FALSE_WALL, FALSE_WALL_TOO, BOMBABLE, LOCKED, LOCKED_TOO, SHUTTER = range(8)

# Squares above ground that hide something, by number, and what it takes: they look like others until then.
BOMB, BURN, PUSH, ARMOS, PLAY = "bomb", "burn", "push", "touch", "play"
A_HEART_BY_THE_SEA, A_BRACELET_BELOW = 0x5F, 0x24      # nor of the two things that lie in the open
THE_LAKE = 0x42                            # where the flute opens something in the first quest
# Under a statue there may be something, too: which of them, says a table in bank 4 at $8CB2.
HIDDEN = {0x27: BOMB, 0x28: BURN, 0x26: PUSH, 0x29: PUSH}

# Things, by the numbers the game has for them. Some mean something else in a dungeon: 3 is an empty room.
(BOMBS, SWORD, WHITE_SWORD, MAGIC_SWORD, BAIT, FLUTE, BLUE_CANDLE, RED_CANDLE, ARROW, SILVER_ARROW, BOW, MAGIC_KEY, RAFT,
 LADDER) = range(14)
(FIVE_RUPEES, WAND, BOOK, BLUE_RING, RED_RING, BRACELET, LETTER, COMPASS, MAP, RUPEE, KEY, HEART_CONTAINER, TRIFORCE,
 MAGIC_SHIELD, BOOMERANG, MAGIC_BOOMERANG, BLUE_POTION, RED_POTION) = range(0x0F, 0x21)
NOTHING, NO_WARE = MAGIC_SWORD, 0x3F

# What it takes for the shutters of a dungeon room to open, for its treasure to turn up, or for its stairs to.
ALL_DEAD, LEADER_DEAD, LAST_BOSS, PUSH_FOR_DOORS, PUSH_FOR_STAIRS, HAND_OVER, DEAD_FOR_TREASURE = range(1, 8)
TUNNEL, CELLAR = 0x3E, 0x3F                # the layouts of what is below: from one room to another, or with a treasure
HEART_CAVE, SECRET_MONEY = 0x11, {0x21: 30, 0x22: 100, 0x23: 10}


FIRST, SECOND = 1, 2                       # quests
A_MIXTURE, MIXTURES = 0x62, 0x73F           # creatures from this number on are groups of several; where to look them up
LOST_WOODS, LOST_HILLS = 0x61, 0x1B        # screens that lead back to themselves, unless he knows the way


class Secret(NamedTuple):
    deed: str                              # what it takes
    room: int
    at: tuple[int, int]                    # across and down in tiles, in its room


class Ware(NamedTuple):
    """Something to be had in a cave, and what it costs."""
    what: int
    price: int
    place: int                             # on the left, in the middle, on the right


class Stairs(NamedTuple):
    """What a staircase in a dungeon leads to."""
    room: int                              # the one below
    leads_to: int | None                   # the room at the other end, if it is a tunnel
    treasure: int | None                   # what lies there if it isn't


class Rom:
    def __init__(self, data: bytes, quest: int = FIRST) -> None:
        if len(data) != HEADER + SIZE:
            raise ValueError("that isn't a Zelda cartridge")
        self.data, self.quest = data, quest
        self._first, self._under, self._shapes, self._rooms = (
            data[HEADER + n * BANK_SIZE:HEADER + (n + 1) * BANK_SIZE] for n in (1, 4, 5, 6))
        self._last = data[HEADER + 7 * BANK_SIZE:]
        if quest == SECOND:
            self._rooms = _as_changed(self._rooms)

    @classmethod
    @cache
    def load(cls, path: Path = ROM_FILE, quest: int = FIRST) -> Rom:
        if not Path(path).exists():
            raise FileNotFoundError(f"Billy needs your Zelda cartridge at {path}")
        return cls(Path(path).read_bytes(), quest)

    def in_quest(self, quest: int) -> Rom:
        """What the cartridge says about that one."""
        return self if quest == self.quest else self._the_other

    @cached_property
    def _the_other(self) -> Rom:
        return Rom(self.data, SECOND if self.quest == FIRST else FIRST)

    def note(self, level: int, table: int, room: int) -> int:
        """What one of the six tables says about a room."""
        return self._rooms[(0x400 if level == ABOVE else 0x700 if level < 7 else 0xA00) + ROOMS * table + room]

    # --- what a room is built of ------------------------------------------------------------------------
    def _columns(self, layout: int, count: int, lists: tuple[int, ...]) -> Iterator[int]:
        """Where each of its columns begins."""
        for which in self._shapes[layout:layout + count]:
            at, skip = lists[which >> 4], which & 15
            while True:
                if self._shapes[at] & 0x80:
                    if not skip:
                        break
                    skip -= 1
                at += 1
            yield at

    @cache
    def squares(self, level: int, room: int) -> tuple[tuple[int, ...], ...]:
        """Column by column: 16 of 11 above ground, 12 of 7 inside the walls of a dungeon room."""
        above, layout, found = level == ABOVE, self.note(level, 3, room), []
        rows = 11 if above else 7
        for at in (self._columns(0x1418 + 16 * (layout & 0x7F), 16, self._lists_above) if above else
                   self._columns(0x20DE + 12 * (layout & 0x3F), 12, self._lists_below)):
            column: list[int] = []
            while len(column) < rows:
                b = self._shapes[at]
                column += [b & 0x3F] * (1 + (b >> 6 & 1)) if above else [b & 7] * (1 + (b >> 4 & 7))
                at += 1
            found.append(tuple(column[:rows]))
        return tuple(found)

    @cached_property
    def _lists_above(self) -> tuple[int, ...]:
        return tuple((self._rooms[0x1D0F + 2 * i] | self._rooms[0x1D10 + 2 * i] << 8) - 0x8000 for i in range(16))

    @cached_property
    def _lists_below(self) -> tuple[int, ...]:
        return tuple((self._shapes[0x2704 + 2 * i] | self._shapes[0x2705 + 2 * i] << 8) - 0x8000 for i in range(10))

    def _drawn(self, level: int, square: int) -> tuple[int, int, int, int]:
        """Its tiles: upper left, lower left, upper right, lower right."""
        if level == ABOVE:
            if square < 16:
                at = 0x29B4 + 4 * square
                return tuple(self._shapes[at:at + 4])
            first = self._shapes[0x297C + square]
            return first, first + 1, first + 2, first + 3
        first = self._shapes[0x2718 + square]
        return (first, first + 1, first + 2, first + 3) if 0x70 <= first < 0xF0 else (first,) * 4

    @cache
    def tiles(self, level: int, room: int) -> tuple[tuple[int, ...], ...]:
        """Rows of tiles, as the game draws them. In a dungeon only what is within the walls: 24 across and 14 down."""
        squares = self.squares(level, room)
        drawn = [[0] * 2 * len(squares) for _ in range(2 * len(squares[0]))]
        for x, column in enumerate(squares):
            for y, square in enumerate(column):
                (drawn[2 * y][2 * x], drawn[2 * y + 1][2 * x], drawn[2 * y][2 * x + 1],
                 drawn[2 * y + 1][2 * x + 1]) = self._drawn(level, square)
        return tuple(map(tuple, drawn))

    # --- above ground -----------------------------------------------------------------------------------
    def counts(self, room: int) -> bool:
        """Is what is hidden on this screen, or the way in, there in this quest?"""
        return self.note(ABOVE, 5, room) >> 6 in (0, self.quest) and (room != THE_LAKE or self.quest == FIRST)

    @cached_property
    def disguised(self) -> tuple[Secret, ...]:
        """Everything above ground that looks like something else until he does the right thing to it, in either quest."""
        return tuple(Secret(HIDDEN[square], room, (2 * x, 2 * y)) for room in range(ROOMS)
                     for x, column in enumerate(self.squares(ABOVE, room)) for y, square in enumerate(column)
                     if square in HIDDEN)

    @cached_property
    def by_flute(self) -> tuple[int, ...]:
        """Where a tune opens something."""
        return (THE_LAKE,) if self.quest == FIRST else tuple(self._last[0x2F67:0x2F71])

    @cached_property
    def secrets(self) -> tuple[Secret, ...]:
        """What of that opens something in this quest."""
        statues = (Secret(ARMOS, self._under[0xCB2 + i], (self._under[0xCB9 + i] // 8, 8)) for i in range(7))
        return tuple(s for s in (*(Secret(PLAY, room, (12, 11)) for room in self.by_flute), *self.disguised, *statues)
                     if self.counts(s.room))

    @cached_property
    def mazes(self) -> dict[int, tuple[str, ...]]:
        """The two screens that lead back to themselves, and the way through each."""
        ways = {8: NORTH, 4: SOUTH, 2: WEST, 1: EAST}
        return {room: tuple(ways[b] for b in self._first[at:at + 4])
                for room, at in ((LOST_WOODS, 0x2D97), (LOST_HILLS, 0x2D9B))}

    def cave(self, room: int) -> int:
        """What is behind the way in on this screen: 1 to 9 a dungeon, from 16 on somebody with something to give, sell
        or say; 0 nothing."""
        return self.note(ABOVE, 1, room) >> 2

    def wares(self, cave: int) -> tuple[Ware, ...]:
        """What there is to be had from whoever lives there."""
        at = 0x600 + 3 * (cave - 16)
        return tuple(Ware(what, self._rooms[at + 60 + i], i) for i in range(3)
                     if (what := self._rooms[at + i] & 0x3F) != NO_WARE) if cave >= 16 else ()

    @cached_property
    def entrances(self) -> dict[int, int]:
        """The screen with the way into each dungeon."""
        return {self.cave(room): room for room in range(ROOMS)
                if self.cave(room) in LEVELS and self.counts(room)}

    # --- in the dungeons --------------------------------------------------------------------------------
    def dungeon(self, shown: int) -> int:
        """The number the game goes by for the dungeon that says it is LEVEL-so-many. In the second quest some differ."""
        return next(level for level in LEVELS if self._rooms[0x1300 + 0xFC * level + 0x33] == shown)

    def begins(self, level: int) -> int:
        """The room he comes into first."""
        return self._rooms[0x1300 + 0xFC * level + 0x2F]

    def ends(self, level: int) -> int:
        """The room with the piece of the Triforce; in the last dungeon, the one with Ganon."""
        return self._rooms[0x1300 + 0xFC * level + 0x30]

    def lair(self, level: int) -> int:
        """The room of whoever guards the last one."""
        return self._rooms[0x1300 + 0xFC * level + 0x3E]

    def doors(self, level: int, room: int) -> dict[str, int]:
        """What is in each of its walls."""
        up_down, left_right = self.note(level, 0, room), self.note(level, 1, room)
        return {NORTH: up_down >> 5, SOUTH: up_down >> 2 & 7, WEST: left_right >> 5, EAST: left_right >> 2 & 7}

    def treasure(self, level: int, room: int) -> int:
        """What is to be had there."""
        return self.note(level, 4, room) & 0x1F

    def dark(self, level: int, room: int) -> bool:
        return bool(self.note(level, 4, room) & 0x80)

    def has_a_block(self, level: int, room: int) -> bool:
        """Is one of its blocks there to be pushed?"""
        return bool(self.note(level, 3, room) & 0x40)

    def secret(self, level: int, room: int) -> int:
        """What opens its shutters or brings out what it has to give: ALL_DEAD and so on; 0: nothing."""
        return self.note(level, 5, room) & 7

    def who(self, level: int, room: int) -> int:
        """Which creatures are there: from 0x62 on a mixture."""
        return self.note(level, 2, room) & 0x3F | (self.note(level, 3, room) & 0x80) >> 1

    def kinds_in(self, level: int, room: int) -> frozenset[int]:
        """Every kind of creature that may be there."""
        who = self.who(level, room)
        if who < A_MIXTURE:
            return frozenset({who})
        at, end = (int.from_bytes(self._shapes[i:i + 2], "little") - 0x8000 for i in
                   (MIXTURES + 2 * (who - A_MIXTURE), MIXTURES + 2 * (who + 1 - A_MIXTURE)))
        return frozenset(self._shapes[at:min(at + 8, end) if end > at else at + 8])

    def treasure_at(self, level: int, room: int) -> tuple[int, int]:
        """Where its treasure lies, in pixels."""
        at = self._rooms[0x1300 + 0xFC * level + 0x29 + (self.note(level, 5, room) >> 4 & 3)]
        return at & 0xF0, (at & 0x0F) << 4

    def stairs(self, level: int) -> dict[int, Stairs]:
        """Where the staircases are, and where each leads. The game has a list of them, but not of all."""
        return self._ground(level)[1]

    def around(self, level: int) -> tuple[int, ...]:
        """All its rooms but those below."""
        return self._ground(level)[0]

    @cache
    def _ground(self, level: int) -> tuple[tuple[int, ...], dict[int, Stairs]]:
        below = {}
        for room in range(ROOMS):
            if (kind := self.note(level, 3, room) & 0x3F) in (TUNNEL, CELLAR):
                left, right = self.note(level, 0, room), self.note(level, 1, room)
                if kind == CELLAR and left == right:
                    below[left] = Stairs(room, None, self.treasure(level, room))
                elif kind == TUNNEL:
                    below[left], below[right] = Stairs(room, right, None), Stairs(room, left, None)
        found = [self.begins(level)]
        for room in found:
            if room in below and (other := below[room].leads_to) is not None and other not in found:
                found.append(other)
            for side, door in self.doors(level, room).items():
                if door != WALL and 0 <= (beside := room + SIDES[side]) < ROOMS and beside not in found:
                    found.append(beside)
        return tuple(found), {room: stairs for room, stairs in below.items() if room in found}


def _as_changed(rooms: bytes) -> bytes:
    """The bank with the rooms, as it would be if it held the second quest where it holds the first."""
    new = bytearray(rooms)
    for room, note in zip(rooms[0x15F:0x167], rooms[0x167:0x16F]):
        new[0x400 + ROOMS + room] = note
    at = 0x13B                             # LDA #note, STA address, seven times over: the game's copy lies at $687E
    while rooms[at] == 0xA9:
        new[0x400 + (rooms[at + 3] | rooms[at + 4] << 8) - 0x687E] = rooms[at + 1]
        at += 5
    new[0x700:0xD00] = rooms[0xD00:0x1300]
    for level in LEVELS:
        lies = (rooms[0x3A2 + 2 * level] | rooms[0x3A3 + 2 * level] << 8) - 0x8000
        begins, size = 0x1300 + 0xFC * level + 0x29, rooms[0x3B5 + level] + 1
        new[begins:begins + size] = rooms[lies:lies + size]
    return bytes(new)
