"""Link in the dungeons: which way through, what every door takes, and what there is to be had."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import cache
from typing import NamedTuple

from ...skills import Stuck, TheEnd
from ...skills.clearing import LIMIT
from ...skills.strolling import Nearness
from ...skills.unlocking import Door, Find, Locked, Unlocking
from ...systems.nes.controller import B, DOWN, UP
from . import memory
from .land import AT_THE_DOOR, LAST, OPPOSITE, Land, place, where
from .link import PUSH, WAYS, InRoom, around
from .memory import (BLUE_BUBBLE, DIGDOGGERS, DODONGOS, DOORS, GANON, GOHMAS, GRUMBLE, HIS_PRICE, MONEY_OR_LIFE, TAKEN,
                     THE_END, THE_GUARD, THREE_DODONGOS, UNDER_THE_GROUND, WALKING, ZELDA, Now)
from .rom import (ABOVE, ARROW, BAIT, BOMBABLE, BOMBS, BOW, DEAD_FOR_TREASURE, FALSE_WALL, FALSE_WALL_TOO, FLUTE, HIGH, KEY,
                  LADDER, LOCKED, LOCKED_TOO, MAGIC_KEY, NORTH, PUSH_FOR_DOORS, PUSH_FOR_STAIRS, ROOMS, SHUTTER, SIDES,
                  SOUTH, WALL, WIDE, Rom)
from .travels import NEAR, Standing, Traveller

A_BLOCK = 0x68                             # what can be pushed, among whoever is in the room
STAIRS = "stairs"
A_WALL = 0xF6                              # a tile
ACROSS_A_ROOM, A_FIGHT, A_PUSH, A_BOMBING, TO_TAKE = 250.0, 500.0, 150.0, 300.0, 100.0     # frames, for planning
WITHOUT_A_SWORD = 20 * A_FIGHT             # a door that only opens after a fight
ENOUGH_KEYS = 5                            # to have saved up
ITS_ROW = 10                               # the first block from the left in this row is the one that can be pushed
THEY_APPEAR = 26, 4                        # the stairs that it opens, in whatever room
THE_BLOCK, THE_FLOOR = (0xB0, 0xB1, 0xB2, 0xB3), (0x74, 0x75, 0x76, 0x77)
FAR_UP = 2                                 # the row at the top of a ladder


class Part(NamedTuple):
    """Of a room what can be reached without leaving it, as a rule all of it."""
    room: int
    ways: frozenset[str]                   # the walls whose doors he gets to from there, and STAIRS
    has: bool = True                       # does its treasure lie in this part?
    comes_by: frozenset[str] = frozenset()  # where he gets into it, if that isn't the same: a block he can push only one way

    def is_behind(self, way: str) -> bool:
        return way in (self.comes_by or self.ways)


class NoSword(Stuck):
    """A red bubble has taken it from him."""


class Delver(Traveller, Unlocking):
    """Link, below."""

    _going_for_the_sword = False

    # --- the plan --------------------------------------------------------------------------------------
    def _parts(self, now: Now, room: int) -> tuple[Part, ...]:
        """What the blocks and the water in it make of a room."""
        return parts(self.rom, now.level, room, now.has(LADDER))

    def _by(self, now: Now, room: int, way: str) -> Part:
        """The part he comes into by this door."""
        some = self._parts(now, room)
        return next((part for part in some if part.is_behind(way)), some[0])

    def here(self, now: Now) -> Part:
        """The part he is in, or more of them if he has cleared something out of the way."""
        known, land = self._parts(now, now.room), self.terrain(now)
        if len(known) == 1:
            return known[0]
        far = land.distances([at for at, _, _ in self.spots(now) if land.is_clear(at)])
        gets_to = {way for way in SIDES if far.get(place(now.room, *AT_THE_DOOR[way])) is not None}
        if any(foe.kind == A_BLOCK and foe.state for foe in now.foes) and STAIRS not in known[0].ways:
            return Part(now.room, frozenset(gets_to))        # pushed already: that is all he gets out of it
        mine = [part for part in known if any(map(part.is_behind, gets_to))] or known
        return Part(now.room, frozenset().union(*(part.ways for part in mine)), any(part.has for part in mine))

    def doors_of(self, part: Part) -> Iterator[Door]:
        now, level, room = self.look(), self.look().level, part.room
        inside = self.rom.around(level)
        for side, kind in self.rom.doors(level, room).items():
            beside = room + SIDES[side]
            if kind == WALL or beside not in inside or side not in part.ways or kind == SHUTTER and stays_shut(
                    self.rom, level, room):
                continue
            opened = bool(now.notes[room] & DOORS[side] or now.notes[beside] & DOORS[OPPOSITE[side]])
            uses = {LOCKED: "key", LOCKED_TOO: "key", BOMBABLE: "bomb"}.get(kind)
            if opened or uses == "key" and now.has(MAGIC_KEY):
                uses = None
            cost = ACROSS_A_ROOM + (A_BOMBING if uses == "bomb" else 0)
            if kind == SHUTTER:
                cost += WITHOUT_A_SWORD if now.swordless else A_FIGHT
                cost += A_PUSH * (self.rom.secret(level, room) == PUSH_FOR_DOORS)
            yield Door(self._by(now, beside, OPPOSITE[side]), side, cost, uses)
        if STAIRS in part.ways and goes_down(self.rom, level, room) and (to := self.rom.stairs(level)[room].leads_to) is not None:
            yield Door(self._by(now, to, STAIRS), STAIRS,
                       2 * ACROSS_A_ROOM + A_PUSH + (WITHOUT_A_SWORD if now.swordless else A_FIGHT))

    def find_in(self, part: Part) -> Find | None:
        now, room = self.look(), part.room
        what = self.rom.treasure(now.level, room)
        if what not in (KEY, BOMBS) or not part.has or now.notes[room] & TAKEN:
            return None
        guarded = self.rom.secret(now.level, room) == DEAD_FOR_TREASURE
        if guarded and self.rom.who(now.level, room) in GOHMAS and not (now.has(BOW) and now.has(ARROW)):
            return None                                      # nobody gets it without
        cost = TO_TAKE + A_FIGHT * guarded
        return Find("key", 1, cost) if what == KEY else Find("bomb", 4, cost)

    def go_through_to(self, there: Callable[[Part], bool]) -> None:
        """To a room like that, by whatever way it takes."""
        in_vain = 0
        while not there(here := self.here(now := self.look())):
            if now.swordless and not self._going_for_the_sword:
                self.get_the_sword_back()
                continue
            if self._saves_up(now, here):
                self.take_what_is_here()
                continue
            move = self.plan(here, there, {"key": now.keys, "bomb": now.bombs},
                             {"bomb": now.bag[memory.MOST_BOMBS]})[0]
            try:
                if move.door is None:
                    self.take_what_is_here()
                elif move.door.by == STAIRS:
                    self.go_below()
                else:
                    self.go_by(move.door.by)
                in_vain = 0
            except Stuck as e:
                in_vain += 1
                if in_vain > 2:
                    raise
                self.say(f"      {e}; once more")
            self.milestone()

    def get_the_sword_back(self) -> None:
        """From a blue bubble, if there is one here."""
        now = self.look()
        if now.level == ABOVE:
            return super().get_the_sword_back()
        self.say("      he has no sword any more")
        rooms = [room for room in self.rom.around(now.level) if BLUE_BUBBLE in self.rom.kinds_in(now.level, room)]
        self._going_for_the_sword = True
        try:
            self.go_through_to(lambda part: part.room in rooms)
        except Locked as e:
            raise NoSword("nobody here can give him his sword back") from e
        else:
            self.reach(self.anywhere(self.look().room), HasASword(), "to a blue bubble")
        finally:
            self._going_for_the_sword = False
        self.milestone()

    def clear(self, what: str = "to clear the room", limit: int = LIMIT) -> Now:
        if (now := self.look()).swordless and now.level != ABOVE:
            if not self._going_for_the_sword:
                raise NoSword("he has no sword")
            limit //= 10                                     # hardly ever is there a way
        return super().clear(what, limit)

    def _saves_up(self, now: Now, here: Part) -> bool:
        """What he comes past and may need later: in the second quest some dungeons have more locks than keys, and three
        Dodongos eat a lot of bombs."""
        if (find := self.find_in(here)) is None:
            return False
        if find.what == "bomb":
            return now.bombs + find.count <= now.bag[memory.MOST_BOMBS] and any(
                self.rom.who(now.level, room) == THREE_DODONGOS for room in self.rom.around(now.level))
        return now.quest > 1 and not now.has(MAGIC_KEY) and now.keys < ENOUGH_KEYS

    # --- whoever is there ------------------------------------------------------------------------------
    def get_ready(self, now: Now) -> None:
        """Take in hand what those here can't stand."""
        kinds = {foe.kind for foe in now.foes}
        if MONEY_OR_LIFE in kinds and now.rupees < HIS_PRICE:
            raise Stuck(f"it takes {HIS_PRICE} rupees to get past him")
        if kinds & DIGDOGGERS:
            self.use_inside(FLUTE)
            self.wait_until(lambda now: not any(foe.kind in DIGDOGGERS for foe in now.foes))
        if GRUMBLE in kinds:
            self.use_inside(BAIT)
            self.wait_until(lambda now: not any(foe.kind == GRUMBLE for foe in now.foes))
        for some, item in (DODONGOS, BOMBS), (GOHMAS, ARROW), ({GANON}, ARROW):
            if kinds & some:
                self.wield(item)
        if GANON in kinds:                                   # first there is a scene, and he has no hit points yet
            self.wait_until(lambda now: all(foe.hp or foe.state for foe in now.foes if foe.kind == GANON))
        if kinds & DODONGOS:                                 # one at a time: he has to digest it first
            self.wait_until(lambda now: not any(foe.kind in DODONGOS and foe.state for foe in now.foes))

    # --- what the guide asks for ------------------------------------------------------------------------
    def fetch_below(self, what: int) -> None:
        """Something that this dungeon has, wherever it is."""
        now = self.look()
        level, notes = now.level, now.notes
        stairs = {room for room, s in self.rom.stairs(level).items() if s.treasure == what}
        rooms = {room for room in self.rom.around(level)
                 if self.rom.treasure(level, room) == what and not notes[room] & TAKEN}
        if not (rooms := rooms | stairs):
            return
        self.go_through_to(lambda part: part.room in rooms and (STAIRS in part.ways if part.room in stairs else part.has))
        if self.look().room in stairs:
            self.go_below()
        else:
            self.take_what_is_here()

    def fight_the_boss(self, who: str) -> None:
        lair = self.rom.lair(self.look().level)
        self.go_through_to(lambda part: part.room == lair)
        self.clear(f"to beat {who}")
        self.milestone()

    def rescue_zelda(self) -> None:
        """What Ganon had opens the door to her. Raises TheEnd."""
        now = self.look()
        if now.room == self.rom.lair(now.level):
            self.take_what_is_here()
            self.go_by(NORTH)
        self.wait_until(lambda now: any(foe.kind == ZELDA and foe.hp for foe in now.foes))
        self.clear("to get past the fires")
        now = self.look()
        she = next(foe for foe in now.foes if foe.kind == ZELDA)
        self.reach(self.terrain(now).beside(now.room, she.x // 8, (she.y - 61 + 4) // 8 + 1, NEAR), Over(), "to Zelda")
        raise TheEnd

    def come_out(self) -> None:
        """Back above ground, if he isn't there: by the way he came in."""
        if (now := self.look()).level != ABOVE:
            entrance = self.rom.begins(now.level)
            self.go_through_to(lambda part: part.room == entrance)
            column, row = AT_THE_DOOR[SOUTH]
            self.stand_at({place(self.look().room, column, row): DOWN}, "to the way out")
            self.wait_until(lambda now: now.level == ABOVE and now.playing, DOWN)
            self.milestone()

    # --- doors ------------------------------------------------------------------------------------------
    def is_open(self, side: str) -> bool:
        return self.can_go_by(self.look(), side)

    def go_by(self, side: str) -> None:
        """Out of this room, and into the next one there."""
        now = self.look()
        room, kind = now.room, self.rom.doors(now.level, now.room)[side]
        beside = room + SIDES[side]
        if any(foe.kind == GRUMBLE for foe in now.foes):
            self.get_ready(now)
        if self.rom.has_a_block(now.level, room) and not self._gets_to(side, self.look()):
            self.clear(f"to clear room {room:02X}")
            self.push_the_block(lambda now: self._gets_to(side, now))
        if not self.is_open(side):
            self._open(side, kind)
        self.through = frozenset({side})
        try:
            self.reach([place(beside, *AT_THE_DOOR[OPPOSITE[side]])], InRoom(beside), f"{side} to room {beside:02X}")
        finally:
            self.through = frozenset()

    def _gets_to(self, side: str, now: Now) -> bool:
        """Is there a way to this door, open or not?"""
        return self.frames_to(self.far_from([place(now.room, *AT_THE_DOOR[side])], now), now) is not None

    def _open(self, side: str, kind: int) -> None:
        if kind == SHUTTER:
            self.fulfil(lambda now: self._gets_to(side, now))
            self._until(lambda: self.is_open(side))
            return
        self.stand_at({place(self.look().room, *AT_THE_DOOR[side]): PUSH[side]}, f"to the {side} door")
        if kind == BOMBABLE:
            self.wield(BOMBS)
            self.turn(PUSH[side])
            self.pad.do((2, B))
            for _ in range(40):
                self.pad.do((4, 0))
                if self.is_open(side):
                    break
        else:
            for _ in range(60):
                self.pad.do((2, PUSH[side]))
                if self.is_open(side) or self.look().mode != WALKING:
                    break
        if not self.is_open(side) and kind not in (FALSE_WALL, FALSE_WALL_TOO):
            raise Stuck(f"the {side} door doesn't open")

    def fulfil(self, good: Callable[[Now], bool] | None = None) -> None:
        """Whatever this room wants before it gives anything away. If there is a block to push, that has to be `good`."""
        now = self.look()
        self.clear(f"to clear room {now.room:02X}")
        self.milestone()
        if self.rom.has_a_block(now.level, now.room):
            self.push_the_block(good)

    def push_the_block(self, good: Callable[[Now], bool] | None = None) -> None:
        """One of the blocks can be moved, but not every way does any good: it can end up in front of the stairs it was to
        open. So he tries it in his head first."""
        if good is None:
            stairs = self.look().room in self.rom.stairs(self.look().level)
            good = self._way_down if stairs else lambda now: True
        now = self.look()
        block = next((foe for foe in now.foes if foe.kind == A_BLOCK), None)
        if block is None:
            return                                           # he has done that before
        stands = around(now.room, block.x // 8, (block.y - 64 + 4) // 8)
        tried: set[int] = set()
        land = self.terrain(now)
        while left := {at: way for at, way in stands.items() if at not in tried and land.is_clear(at)
                       and self.frames_to(self.far_from([at], self.look()), self.look()) is not None}:
            at = self.stand_at(left, "to the block")
            tried.add(at)
            with self.pad.imagining():
                helps = self._push(stands[at], good)
            if helps:
                self._push(stands[at], good)
                return
        raise Stuck("the block doesn't move")

    def _push(self, way: int, good: Callable[[Now], bool]) -> bool:
        """Has that done any good?"""
        before = self.look().tiles
        self.pad.do((70, way), (20, 0))
        now = self.look()
        return now.tiles != before and good(now)

    def _out_and_in(self) -> None:
        """Everything is in its place again then."""
        now = self.look()
        for side in SIDES:
            if self.is_open(side):
                self.go_by(side)
                self.go_by(OPPOSITE[side])
                return
        raise Stuck(f"there is no way out of room {now.room:02X}")

    def stand_at(self, stands: dict[int, int], what: str) -> int:
        """Right on one of these places, and turned the way it says."""
        there = Standing(frozenset(stands))
        for _ in range(4):
            self.reach(stands, there, what)
            now = self.look()
            if there(now):
                self.turn(stands[at := place(now.room, *now.spot)])
                return at
        raise Stuck(f"he can't get {what}")

    # --- what there is to be had ------------------------------------------------------------------------
    def take_what_is_here(self) -> None:
        now = self.look()
        room = now.room
        if now.treasure is None or not self._has_turned_up(now):
            self.clear(f"to get what is in room {room:02X}")
        now = self.wait_until(lambda now: now.treasure is not None or now.notes[room] & TAKEN)
        self.pick_up()
        self.milestone()

    def _has_turned_up(self, now: Now) -> bool:
        return self.rom.secret(now.level, now.room) != DEAD_FOR_TREASURE or now.gone

    # --- below -----------------------------------------------------------------------------------------
    def go_below(self) -> None:
        """Down the stairs of this room, and by the tunnel to the other end, or to what lies there and back."""
        now = self.look()
        stairs = self.rom.stairs(now.level)[now.room]
        if not self._way_down(now):
            if any(foe.kind == A_BLOCK and foe.state for foe in now.foes):         # pushed already, and it was no use
                self._out_and_in()
            self.fulfil()
        self.wait_until(self._way_down)
        self.reach(self.terrain(self.look()).ways_in(now.room), Under(), "down the stairs")
        self.wait_until(lambda now: now.playing)
        self.milestone()
        if stairs.treasure is not None and (treasure := self.look().treasure):
            _, x, y = treasure
            land = self.terrain(now := self.look())
            self.reach(land.beside(now.room, x // 8, (y - 61 + 4) // 8 + 1, NEAR), Has(stairs.treasure), "to what lies there")
            self.wait_until(lambda now: now.playing)
        self._climb_out(stairs.leads_to)

    def _way_down(self, now: Now) -> bool:
        """Can he get to the stairs?"""
        stairs = self.terrain(now).ways_in(now.room)
        return bool(stairs) and self.frames_to(self.far_from(stairs, now), now) is not None

    def _climb_out(self, to: int | None) -> None:
        """By the ladder he came down, or by the other one of a tunnel."""
        now = self.look()
        land = self.terrain(now)
        tops = [at for column in range(LAST + 1) if land.is_clear(at := place(now.room, column, FAR_UP))]
        if to is not None:                                   # he came down the nearer one
            tops = [max(tops, key=lambda at: abs(where(at)[1] - now.spot[0]))]
        self.reach(tops, Standing(frozenset(tops)), "to the ladder")
        self.wait_until(lambda now: now.mode == WALKING and now.playing, UP)
        self.milestone()


@cache
def parts(rom: Rom, level: int, room: int, ladder: bool) -> tuple[Part, ...]:
    """The parts of a room as it is when he comes in. Where there is a wall on this side he may still come in: some doors
    only go one way."""
    ways = set(SIDES)
    stairs = {STAIRS} if room in rom.stairs(level) else set()
    x, y = rom.treasure_at(level, room)
    land = _as_built(rom, level, room, ladder)
    if rom.has_a_block(level, room):
        by = {way: _with_a_push(rom, level, room, ladder, way) for way in (*SIDES, *stairs)}
        if all(gets_to == ways | stairs for gets_to in by.values()):
            return Part(room, frozenset(ways | stairs)),
        return tuple(Part(room, frozenset(gets_to), True, frozenset({way})) for way, gets_to in by.items())
    down, treasure = land.ways_in(room), land.beside(room, x // 8, (y - 61 + 4) // 8 + 1, NEAR)
    found = []
    while ways:
        one = min(ways)
        far = land.distances([place(room, *AT_THE_DOOR[one])])
        these = {way for way in ways if way == one or far.get(place(room, *AT_THE_DOOR[way])) is not None}
        ways -= these
        if not down or any(far.get(at) is not None for at in down):      # stairs that aren't to be seen may be anywhere
            these |= stairs
        found.append(Part(room, frozenset(these), any(far.get(at) is not None for at in treasure)))
    if len(found) == 1:
        return Part(room, found[0].ways | stairs),
    return tuple(found)


def _with_a_push(rom: Rom, level: int, room: int, ladder: bool, by: str) -> set[str]:
    """Where he gets to in it if he comes in there and may push the block, once: it can end up in his way."""
    tiles = _walled(rom.tiles(level, room))
    column = next((column for column in range(WIDE) if tiles[HIGH * column + ITS_ROW] == THE_BLOCK[0]), None)
    places = {side: [place(room, *AT_THE_DOOR[side])] for side in SIDES}
    if room in rom.stairs(level):
        places[STAIRS] = list(_as_built(rom, level, room).ways_in(room))
        if not places[STAIRS]:
            places[STAIRS], tiles = [place(room, *THEY_APPEAR)], _with(tiles, THEY_APPEAR, THE_FLOOR)

    def near(tiles: bytes, to: list[int]) -> Nearness:
        return Land(rom, level, room, tiles, bytes(ROOMS), ladder=ladder).distances(to)

    before = near(tiles, places[by])
    from_there = [(tiles, places[by])]
    for at, way in around(room, column, ITS_ROW).items() if column is not None else ():
        if before.get(at) is not None:
            dx, dy = WAYS[way]
            moved = _with(tiles, (column, ITS_ROW), THE_FLOOR)
            from_there.append((_with(moved, (column + 2 * dx, ITS_ROW + 2 * dy), THE_BLOCK), [at]))
    gets_to = {by}
    for some, start in from_there:                           # stairs only lead one way on this map: into them
        far = near(some, start)
        gets_to |= {way for way, there in places.items() if any(far.get(at) is not None for at in there)}
        if STAIRS in places and any(near(some, places[STAIRS]).get(at) is not None for at in start):
            gets_to.add(STAIRS)
    return gets_to


def _with(tiles: bytes, at: tuple[int, int], what: tuple[int, ...]) -> bytes:
    changed, (column, row) = bytearray(tiles), at
    for i, tile in enumerate(what):
        changed[HIGH * (column + i // 2) + row + i % 2] = tile
    return bytes(changed)


def stays_shut(rom: Rom, level: int, room: int) -> bool:
    """Some shutters only open for whoever comes from the other side: nothing he can do in here moves them."""
    return rom.secret(level, room) in (0, PUSH_FOR_STAIRS) and rom.who(level, room) != THE_GUARD


@cache
def goes_down(rom: Rom, level: int, room: int) -> bool:
    """Some tunnels only lead one way: where he comes up there is no staircase, and no block that opens one."""
    return rom.secret(level, room) == PUSH_FOR_STAIRS or bool(_as_built(rom, level, room).ways_in(room))


def _as_built(rom: Rom, level: int, room: int, ladder: bool = False) -> Land:
    return Land(rom, level, room, _walled(rom.tiles(level, room)), bytes(ROOMS), ladder=ladder)


def _walled(inside: tuple[tuple[int, ...], ...]) -> bytes:
    """The tiles of a room with walls around it, column by column, as the game has them in its memory."""
    rows, columns = len(inside), len(inside[0])
    top, left = (HIGH - rows) // 2, (WIDE - columns) // 2
    return bytes(inside[row - top][column - left] if 0 <= row - top < rows and 0 <= column - left < columns else A_WALL
                 for column in range(WIDE) for row in range(HIGH))


@dataclass(frozen=True)
class Has:
    """Has he got this?"""
    what: int

    def __call__(self, now: Now) -> bool:
        return now.has(self.what)


class HasASword(NamedTuple):
    """Has he got it back?"""

    def __call__(self, now: Now) -> bool:
        return not now.swordless


class Over(NamedTuple):
    """Has he done it all?"""

    def __call__(self, now: Now) -> bool:
        return now.mode == THE_END


class Under(NamedTuple):
    """Is he below?"""

    def __call__(self, now: Now) -> bool:
        return now.mode == UNDER_THE_GROUND


def open_copy() -> Delver:
    """Somebody to try things out: on a bare console if there is one."""
    from ...systems.nes import bare
    from .link import Pad, open_game
    from .rom import Rom
    rom = Rom.load()
    return Delver(Pad(bare.connect(rom.data) or open_game(), unseen=True), rom)
