"""Zebes in tiles of 8x8 pixels: what carries Samus, where she fits, and which doors lead where.

Rooms are joined in two ways. In a corridor the picture moves sideways and she walks from room to room; in a shaft it
moves up and down. Doors always lead to the room beside. Most lead from one kind to the other: whoever comes from a
corridor finds the picture moving up and down behind the door, and the other way round. But some lead to a corridor in
any case; the tiles in the doorway tell. So a place is a tile and which of the two it is ("across").
"""
from __future__ import annotations

from collections.abc import Iterator
from functools import cache

from ...skills.footing import ROLLED, Footing, Lie
from .memory import HAS_BALL, HAS_BOMBS, HAS_HIGH_JUMP, KRAIDS_STATUE, RIDLEYS_STATUE, THE_BRAIN
from .rom import AIR, BLUE, HIGH, LEFT, PIPE, RED, RIGHT, STRONG, UNBREAKABLE, WAY_UP, WIDE, WORLD, Rom, Room, Tile

Place = tuple[int, int, bool]              # across and down in tiles, and: does the picture move sideways there?

A_DOOR = 80.0                              # frames to get through a door ...
MISSILES_FOR = {RED: 5, STRONG: 10}        # ... if it doesn't take missiles ...
A_MISSILE = 25.0                           # ... and for each of them
A_SHOT, A_BOMB = 30.0, 90.0                # frames to get something out of the way
IN_LAVA, LAVA = 60.0, 28                   # it is slow and hurts. In a corridor, everything from this row down is lava
UPRIGHT, ROLLED_UP = 4, 2                  # how many tiles high she is
GUN, IN_LINE = (2, 3), 6                   # how many tiles above her feet she shoots, and how far it matters
SOLID, OPEN, BREAKS = 0, 1, 2
A_LIFT = range(16, 18), range(14, 18)      # the rows and columns its platform takes up: it closes the shaft it is in
BRIDGE = range(16, 18), range(10, 26)      # ... and the bridge to Tourian, once both statues are up
RUINS = range(10, 18), range(20)           # ... and what becomes empty when Mother Brain is no more, with a door behind it
CHANGES = frozenset((KRAIDS_STATUE, RIDLEYS_STATUE, THE_BRAIN))            # whoever, once beaten, makes the map another one
TO_A_CORRIDOR = 0xA1                       # in a doorway: behind it the picture moves sideways, whatever it did here
ABOVE, HERE = "above", "here"
UNHURT = 200                               # so many hits, and it can't be shot


class Terrain(Footing):
    """One area of the planet, for Samus with what she has."""

    def __init__(self, rom: Rom, area: str, gear: int = 0, missiles: int = 0, opened: frozenset[Room] = frozenset(),
                 beaten: frozenset[int] = frozenset()) -> None:
        """`missiles`: how many she can carry. `opened`: the rooms with a door on the right that took missiles, once.
        `beaten`: which of the big ones."""
        super().__init__()
        self.rom, self.area, self.missiles, self.opened = rom, rom.areas[area], missiles, opened
        self.bridge = beaten >= {KRAIDS_STATUE, RIDLEYS_STATUE}
        self.ruins = rom.brain if THE_BRAIN in beaten else None
        self.lifts = {lift.room: bool(lift.kind & WAY_UP) for lift in rom.elevators if lift.area == area}
        self.can_roll = self.can_unroll_in_the_air = bool(gear & HAS_BALL)
        self.has_bombs = self.can_roll and bool(gear & HAS_BOMBS)
        self.rise, self.throw = 13 if gear & HAS_HIGH_JUMP else 10, 4 * self.has_bombs
        self.ground, self.breakable, self.game = map(cache, (self._ground, self._breakable, self._game))

    def number(self, room: Room) -> int | None:
        x, y = room
        n = self.rom.world[y][x] if 0 <= x < WORLD and 0 <= y < WORLD else 0xFF
        return n if n < self.area.rooms else None

    def _ground(self, room: Room) -> tuple[tuple[int, ...], ...] | None:
        """A room's tiles, by what they mean for her: SOLID, OPEN or BREAKS. None where there is no room."""
        if (n := self.number(room)) is None:
            return None
        breakable = range(self.area.breakable, UNBREAKABLE)
        ground = [[OPEN if t >= AIR else BREAKS if t in breakable else SOLID for t in row] for row in self.area.tiles(n)]
        for changed, (down, across), to in ((room in self.lifts, A_LIFT, SOLID), (room == self.ruins, RUINS, OPEN),
                                            (self.bridge and n == self.area.statues, BRIDGE, SOLID)):
            for y in down if changed else ():
                for x in across:
                    ground[y][x] = to
        return tuple(map(tuple, ground))

    def at(self, tile: Tile) -> int:
        x, y = tile
        ground = self.ground((x // WIDE, y // HIGH))
        return ground[y % HIGH][x % WIDE] if ground else SOLID

    def tile(self, tile: Tile) -> int:
        x, y = tile
        return self.area.tiles(self.number((x // WIDE, y // HIGH)))[y % HIGH][x % WIDE]

    def missiles_for(self, room: Room, side: str) -> int | None:
        """What the door on this side takes to open. None if there is none."""
        kind = None if (n := self.number(room)) is None else self.area.doors(n, room).get(side)
        if room == self.ruins and side == LEFT:
            kind = BLUE
        if kind is None:
            return None
        beside = room if side == RIGHT else (room[0] - 1, room[1])
        return 0 if beside in self.opened else MISSILES_FOR.get(kind, 0)

    def door(self, room: Room, side: str) -> float | None:
        """The frames it takes to get through the door on this side. None if there is none; endless if it won't open."""
        if (missiles := self.missiles_for(room, side)) is None:
            return None
        return A_DOOR + missiles * A_MISSILE if missiles <= self.missiles else float("inf")

    def missile_doors(self, way: list[tuple[Place, int]]) -> list[tuple[int, int]]:
        """The doors on the way that take missiles: which step of the way is right behind each, and what it takes."""
        rooms = [(x // WIDE, y // HIGH) for (x, y, _), _ in way]
        return [(i, missiles) for i, (room, after) in enumerate(zip(rooms, rooms[1:]), 1) if room[0] != after[0]
                and (missiles := self.missiles_for(room, RIGHT if after[0] > room[0] else LEFT))]

    @staticmethod
    def lava_on(way: list[tuple[Place, int]]) -> int:
        """How many tiles of lava she has to wade through."""
        return sum(across and y % HIGH >= LAVA for (_, y, across), _ in way)

    def throws_on(self, way: list[tuple[Place, int]]) -> dict[Room, bool]:
        """The rooms on the way where a bomb has to throw her up, and whether she can stand up in the air there and jump.
        If not, she has to be thrown into some opening the way she is."""
        found: dict[Room, bool] = {}
        for ((x, y, _), level), ((_, then, _), _), (_, after) in zip(way, way[1:], [*way[2:], (None, ROLLED)]):
            if level == ROLLED and then < y:
                room = x // WIDE, y // HIGH
                found[room] = after != ROLLED and found.get(room, True)
        return found

    def _game(self, room: Room) -> tuple[Place, ...]:
        """Where somebody is that can be shot: the ground below each of them, and below the pipes they come out of."""
        if (n := self.number(room)) is None:
            return ()
        left, top, spots = room[0] * WIDE, room[1] * HIGH, []
        for kind, x, y in (*self.area.foes(n), *self.area.foes(n, PIPE)):
            while y < HIGH - 1 and self.at((left + x, top + y + 1)) == OPEN:
                y += 1
            if self.area.hits(kind) < UNHURT:
                spots += [(left + x, top + y, across) for across in (True, False)]
        return tuple(spots)

    def in_line(self, spot: Tile, half: int, reach: int) -> list[Place]:
        """The places from where a shot to the side gets to somebody who is there and takes up so many tiles to the left
        and to the right: `reach` tiles away at the most."""
        (x, y), places = spot, []
        for row in (y - 1, y, y + 1):
            for way in 1, -1:
                for column in range(x + way * half, x + way * reach, way):
                    if self.at((column, row)) != OPEN:
                        break
                    places += [(column, row + up, across) for up in GUN for across in (True, False)]
        return places

    def _breakable(self, tile: Tile) -> frozenset[str]:
        """Where a shot from here, or a bomb laid here (HERE), would find something to break."""
        x, y = tile
        lines = {RIGHT: [(x + n, y - up) for n in range(1, IN_LINE) for up in GUN],
                 LEFT: [(x - n, y - up) for n in range(1, IN_LINE) for up in GUN],
                 ABOVE: [(x, y - up) for up in range(UPRIGHT, UPRIGHT + IN_LINE)],
                 HERE: [(x + n, y - up) for n in range(-2, 3) for up in range(-2, 3)]}
        return frozenset(where for where, line in lines.items() if any(self.at(spot) == BREAKS for spot in line))

    def lie(self, place: Place) -> Lie | None:
        x, y, across = place
        column = [self.at((x, y - up)) for up in range(UPRIGHT) if not across or up <= y % HIGH]
        low = column[:ROLLED_UP]
        if SOLID in low:
            return None
        blocked, low_blocked = BREAKS in column, BREAKS in low
        bomb = A_BOMB if self.has_bombs else None
        standing = None if SOLID in column else A_SHOT if blocked else 0.0
        rolled = None if not self.can_roll else bomb if low_blocked else 0.0
        dropping = bomb if column[0] == BREAKS else standing if standing is not None else rolled
        if standing is None and rolled is None:
            return None
        if across:                                                            # she isn't as deep in it upright
            standing, rolled, dropping = (
                frames if frames is None or y % HIGH < LAVA - low else frames + IN_LAVA
                for frames, low in ((standing, 0), (rolled, 1), (dropping, 0)))
        below = self.at((x, y + 1))                                           # blocks are two tiles high, and from inside
        gone = below == column[0] == BREAKS and y % 2 == 0                    # one there is no standing on the rest of it
        floor = None if below == OPEN or gone else 0.0
        return Lie(floor, standing, rolled, dropping, (
            self._from_the_side(x - 1, x, y, across), self._from_the_side(x + 1, x, y, across),
            self._up_or_down(x, y + 1, y, across), self._up_or_down(x, y - 1, y, across)))

    def _from_the_side(self, from_x: int, x: int, y: int, across: bool) -> tuple[tuple[Place, float], ...]:
        """Where she was if she came to x from the side."""
        if from_x // WIDE == x // WIDE:
            return (((from_x, y, across), 0.0),)
        room = from_x // WIDE, y // HIGH
        if (through := self.door(room, RIGHT if x > from_x else LEFT)) is None:
            return (((from_x, y, across), 0.0),) if across else ()            # a shaft has walls
        if through == float("inf"):
            return ()
        if self.tile((from_x, y)) == TO_A_CORRIDOR:
            return tuple(((from_x, y, was), through) for was in (True, False)) if across else ()
        return (((from_x, y, not across), through),)

    @staticmethod
    def _up_or_down(x: int, from_y: int, y: int, across: bool) -> tuple[tuple[Place, float], ...]:
        if from_y // HIGH != y // HIGH and across:
            return ()                                                         # a corridor has a ceiling and a floor
        return (((x, from_y, across), 0.0),)

    def pipes(self, room: Room) -> bool:
        """Does somebody always come out of a pipe here?"""
        n = self.number(room)
        return n is not None and any(self.area.hits(kind) < UNHURT for kind, _, _ in self.area.foes(n, PIPE))

    def rooms_around(self, room: Room) -> Iterator[tuple[Room, int]]:
        """The rooms, nearest first, and how many away each is. Whether she can get there is another matter."""
        away = {room: 0}
        for at in (queue := [room]):
            yield at, away[at]
            for to in self._joined(at):
                if to not in away:
                    away[to] = away[at] + 1
                    queue.append(to)

    def _joined(self, room: Room) -> Iterator[Room]:
        """The rooms beside this one with an opening or a door between them. Where a lift goes another area begins: what
        the map has there means something else."""
        (x, y), here = room, self.ground(room)
        for beside, side, ours, theirs in (((x + 1, y), RIGHT, WIDE - 1, 0), ((x - 1, y), LEFT, 0, WIDE - 1)):
            if (there := self.ground(beside)) and (self.door(room, side) is not None or any(
                    a[ours] != SOLID and b[theirs] != SOLID for a, b in zip(here, there))):
                yield beside
        for beside, ours, theirs, up in ((x, y + 1), HIGH - 1, 0, False), ((x, y - 1), 0, HIGH - 1, True):
            if self.lifts.get(room) != up and (there := self.ground(beside)) and any(
                    a != SOLID and b != SOLID for a, b in zip(here[ours], there[theirs])):
                yield beside
