"""Link on the NES pad: his steps, his blows, and what they cost him."""
from __future__ import annotations

import logging
from collections.abc import Hashable, Iterator
from dataclasses import dataclass
from math import ceil, log

from ...abstractions import Session
from ...skills import Stuck
from ...skills.clearing import Cleared, Clearing, Target
from ...skills.crossing import Crossing
from ...skills.hunting import Prey
from ...skills.leaping import Moment
from ...skills.rehearsing import Copies, Take
from ...systems.nes.controller import A, B, DOWN, LEFT, RIGHT, UP
from ...systems.nes.pad import NesPad
from . import memory
from .land import AT_THE_DOOR, BOTTOM, LAST, TOP, Land, place
from .memory import (A_HEAD, BLUE_BUBBLE, BUBBLES, DODONGOS, DROPPED, FIRE, GANON, GLEEOKS, GOHMAS, OFF_THE_GRID, SHOTS, UNHURT, Foe,
                     Now)
from .rom import (ABOVE, ARROW, BAIT, BLUE_CANDLE, BLUE_POTION, BOMBS, BOOMERANG, BOW, EAST, FLUTE, LADDER, MAGIC_BOOMERANG,
                  NORTH, OPEN, RAFT, RED_CANDLE, RED_POTION, SILVER_ARROW, SOUTH, WAND, WEST, Rom)

logger = logging.getLogger(__name__)

WAYS = {RIGHT: (1, 0), LEFT: (-1, 0), DOWN: (0, 1), UP: (0, -1)}
FACING = {1: RIGHT, 2: LEFT, 4: DOWN, 8: UP}
PUSH = {NORTH: UP, SOUTH: DOWN, WEST: LEFT, EAST: RIGHT}
STRIDE = 8                                 # frames that a wait or a blow counts for, and pixels a step takes him
A_BLOW = 14                                # frames until he can do something else
PACE = 1.5                                 # pixels a frame
A_WAIT = 1200                              # frames the game may keep him waiting

SLOTS = {BOOMERANG: 0, MAGIC_BOOMERANG: 0, BOMBS: 1, ARROW: 2, SILVER_ARROW: 2, BOW: 2, BLUE_CANDLE: 4, RED_CANDLE: 4,
         FLUTE: 5, BAIT: 6, BLUE_POTION: 7, RED_POTION: 7, WAND: 8}     # where in the menu what is

CLOSE = 48                                 # pixels within which somebody makes a difference
REACH, IN_LINE = 32, 12                    # ... within which the sword gets them, and how far to the side they may be then
THROW, AN_ARROW = 80, 0x20                 # ... within which a bomb may be in somebody's way; what an arrow does to them
ELSEWHERE = 4                              # hits that one of those counts for after which he has to go and look again
SPARE = 40.0                               # frames it takes to come by a bomb
A_HEART, DEAR = 250.0, 200.0               # frames it takes to come by a heart; what it is worth not to run out of them
A_SWORD = 2500.0                           # ... and to get it back from a red bubble
DIRE = 128                                 # with less than half a heart he goes no further, if he had more


class Pad(NesPad):
    def look(self) -> Now:
        return memory.read(self.session.read_state().ram)

    @property
    def quest(self) -> int:
        return memory.quest_of(self.session.read_state().ram)

    def byte(self, address: int) -> int:
        return self.session.read_state().ram[address]


@dataclass(frozen=True)
class InRoom:
    """Is he there, and on his feet?"""
    room: int

    def __call__(self, now: Now) -> bool:
        return now.room == self.room and now.playing


@dataclass(frozen=True)
class Below:
    """Has a way in taken him?"""

    def __call__(self, now: Now) -> bool:
        return now.mode in (memory.IN_A_CAVE, memory.IN_A_SHORTCUT, memory.UNDER_THE_GROUND) or now.level != ABOVE


@dataclass(frozen=True)
class OnThe:
    """Is he on one of these places of the screen he is on, without having left it?"""
    places: frozenset[int]

    def __call__(self, now: Now) -> bool:
        return now.playing and place(now.room, *now.spot) in self.places


class Link(Crossing, Clearing):
    """Whoever moves him, on the live game or on a copy."""

    a_hit = 40.0

    def __init__(self, pad: Pad, rom: Rom, copies: Copies | None = None) -> None:
        self.stage = self.pad = pad
        self._rom, self.copies = rom, copies
        self.through: frozenset[str] = frozenset()           # doors of a dungeon room that he may go by
        self._land: tuple[tuple, Land] | None = None

    @property
    def rom(self) -> Rom:
        """What the cartridge says about the quest he is in."""
        return self._rom.in_quest(self.pad.quest)

    def look(self) -> Now:
        return self.pad.look()

    def do(self, take: Take) -> Now:
        promised, now = super().do(take), self.look()
        now = now._replace(found=promised.found)
        if now != promised:
            logger.warning("a copy of the game promised something else: room %02x %s and not %02x %s",
                           promised.room, promised.spot, now.room, now.spot)
        return now

    def wait_until(self, ready, buttons: int = 0) -> Now:
        for _ in range(A_WAIT // 4):
            if ready(now := self.look()):
                return now
            self.pad.do((4, buttons))
        raise Stuck("the game doesn't go on")

    # --- his moves -------------------------------------------------------------------------------------
    def moves(self, now: Now, last: int | None) -> list[int]:
        some = [RIGHT, LEFT, DOWN, UP]
        if isinstance(getattr(self.aim, "there", None), OnThe):          # some screens lead back to themselves
            column, row = now.spot
            ends = {RIGHT: column >= LAST, LEFT: column <= 0, DOWN: row >= BOTTOM, UP: row <= TOP}
            some = [way for way in some if not ends[way]]
        near = False
        for foe in now.foes:
            if foe.kind in SHOTS or foe.kind == FIRE:
                near |= _apart(foe, now) <= CLOSE
                continue
            if foe.kind >= DROPPED or foe.looks:
                continue
            near |= _apart(foe, now) <= CLOSE
            if (item := right_item(foe)) is not None:
                if now.in_hand == SLOTS[item] and not (item == BOMBS and now.bomb):
                    far = THROW if item == BOMBS else 256
                    some += [B | way for way in _toward(foe, now, far) if B | way not in some]
            elif now.sword and foe.kind not in UNHURT:
                far = REACH if now.health < now.most_health or now.beam else 256
                some += [A | way for way in _toward(foe, now, far) if A | way not in some]
        if near or now.bomb:
            some.append(0)
        return some

    def move(self, which: int, now: Now) -> Now:
        way = which & 15 << 4
        if which & (A | B):
            if way and way != FACING.get(now.facing):
                self.pad.do((1, way))
            self.pad.do((1, which & (A | B)), (A_BLOW - 1, 0))
        elif way:
            self._step(way, now)
        else:
            self.pad.do((STRIDE, 0))
        after = self._wait_it_out()
        gained = (after.rupees > now.rupees or after.bombs > now.bombs or after.health > now.health)
        return after._replace(found=True) if gained else after

    def _step(self, way: int, now: Now) -> None:
        """As far as the next line of the grid he walks on; at a door or at the edge of a screen, through it."""
        if self._leaving(way, now):
            for _ in range(20):
                self.pad.do((4, way))
                if (after := self.look()).room != now.room or not after.playing:
                    return
            return
        self.pad.do((4, way))
        for _ in range(8):
            if self.pad.byte(OFF_THE_GRID) == 0:
                break
            self.pad.do((1, way))

    def _leaving(self, way: int, now: Now) -> bool:
        if now.level == ABOVE or now.mode != memory.WALKING:
            return False
        column, row = now.spot
        side = next(side for side, button in PUSH.items() if button == way)
        x, y = AT_THE_DOOR[side]
        dx, dy = WAYS[way]
        return self.can_go_by(now, side) and (
            row == y and (column - x) * dx >= 0 if dx else column == x and (row - y) * dy >= 0)

    def can_go_by(self, now: Now, side: str) -> bool:
        """Does this door of a dungeon room stand open? Of those that were never shut the game makes no note."""
        return bool(now.doors & memory.DOORS[side]) or self.rom.doors(now.level, now.room)[side] == OPEN

    def _wait_it_out(self) -> Now:
        for _ in range(A_WAIT // 4):
            now = self.look()
            if now.playing or now.dead or now.mode in (memory.TRIFORCE_WON, memory.THE_END):
                break
            self.pad.do((4, 0))
        return now

    def foresee(self, now: Now, which: int) -> Now:
        if which & A:
            return self._after_a_blow(now, which & 15 << 4)
        if which & B or not which:
            return now
        dx, dy = WAYS[which]
        column, row = now.spot
        if not self.terrain(now).carries(now.room, column + dx, row + dy, dx, dy):
            return now
        return now._replace(x=now.x + 8 * dx, y=now.y + 8 * dy)

    def _after_a_blow(self, now: Now, way: int) -> Now:
        """If it gets whoever is that way."""
        blow, foes = memory.HIT_POINT << max(0, now.sword - 1), []
        for foe in now.foes:
            if not foe.hit and foe.kind not in UNHURT and foe.kind not in SHOTS and right_item(foe) is None and (
                    way in _toward(foe, now, REACH)):
                if foe.hp > blow or foe.kind in GLEEOKS or foe.kind == GANON:
                    foes.append(foe._replace(hp=max(1, foe.hp - blow)))
            else:
                foes.append(foe)
        return now._replace(foes=tuple(foes))

    # --- where he is, and how he stands ----------------------------------------------------------------
    def terrain(self, now: Now) -> Land:
        key = now.quest, now.level, now.room, now.tiles, now.notes, self.through, now.has(LADDER), now.has(RAFT)
        if self._land is None or self._land[0] != key:
            self._land = key, Land(self._rom.in_quest(now.quest), *key[1:])
        return self._land[1]

    def spots(self, now: Now) -> Iterator[tuple[int, int, float]]:
        column, row = now.spot
        for dx, dy in (0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1):
            if 0 <= column + dx < 32 and 0 <= row + dy < 22:
                yield place(now.room, column + dx, row + dy), 0, 6.0 * (abs(dx) + abs(dy))

    def stance(self, now: Now) -> Hashable:
        return 10 * (now.quest - 1) + now.level, now.room, now.mode, now.x // 4, now.y // 4, now.facing

    def so_far(self, began: Now, now: Now) -> Moment | None:
        halfway = isinstance(self.aim, Cleared) and self.aim.hits > 0
        if now.dead or now.health < min(DIRE, began.health) or halfway and now.health < began.health / 2:
            return None                                      # there is more to come after this
        if now.most_health < began.most_health:
            return None                                      # money or life? Money
        if now.room != began.room and isinstance(self.aim, (Cleared, Prey)):
            return None                                      # whoever walks out hasn't beaten anybody
        if now.swordless and not began.swordless and now.room != began.room and any(
                foe.kind == BLUE_BUBBLE for foe in began.foes):
            return None                                      # he could have got it back before he left
        if now.bombs < began.bombs and now.bombs + (now.bomb > 0) < sum(
                foe.kind in DODONGOS and foe.hp > 0 and not foe.dazed for foe in now.foes):
            return None                                      # one each is the least it takes
        lost = began.health - now.health
        used = SPARE * max(0, began.bombs - now.bombs)
        used += A_SWORD * (now.swordless and not began.swordless)
        price = used + A_HEART * lost / 256 + DEAR * log((began.health + 1) / (now.health + 1))
        alike = self.stance(now), now.health // 64, now.hurt // 16, now.beam, now.bomb, tuple(
            (foe.kind, foe.x // 8, foe.y // 8, foe.hp, foe.dazed > 0) for foe in now.foes if foe.kind < DROPPED and _apart(foe, now) <= CLOSE)
        return Moment(alike, 0.0, price, (now.room, now.x // 16, now.y // 16))

    def can_pause(self, now: Now) -> bool:
        return not any(foe.kind < DROPPED and _apart(foe, now) < 24 for foe in now.foes)

    # --- fighting --------------------------------------------------------------------------------------
    def targets(self, now: Now) -> Iterator[Target]:
        for foe in now.foes:
            if foe.kind >= FIRE and foe.kind < 0x41 or foe.kind in SHOTS or foe.kind >= DROPPED or foe.kind in UNHURT:
                continue
            if foe.hp == 0 and (foe.kind in DODONGOS or foe.kind in GLEEOKS or foe.kind == GANON and foe.state):
                continue                                     # it has been too much for him, only he hasn't noticed yet
            across, down = abs(foe.x - now.x), abs(foe.y - now.y)
            yield Target((foe.slot, foe.x // 16, foe.y // 16), hits(foe, now),
                         max(0, min(across, down) - IN_LINE + max(0, max(across, down) - REACH)) / PACE)


def right_item(foe: Foe) -> int | None:
    """What it takes for those whom the sword doesn't hurt."""
    if foe.kind in DODONGOS and not foe.dazed:
        return BOMBS
    if foe.kind in GOHMAS:
        return ARROW
    if foe.kind == GANON and foe.state:                      # he can be seen, but not for long
        return SILVER_ARROW
    return None


def hits(foe: Foe, now: Now) -> int:
    """How many more he takes."""
    if foe.kind in DODONGOS:                                 # a bomb eaten is half of it, one beside him three quarters
        return 1 if foe.dazed else 2 * foe.hp
    if foe.kind in GOHMAS:
        return max(1, ceil(foe.hp / AN_ARROW))
    blow = memory.HIT_POINT << max(0, now.sword - 1)
    if foe.kind in GLEEOKS:
        heads, rest = divmod(foe.hp - 1, A_HEAD)
        return heads * ceil(A_HEAD / blow) + ceil((rest + 1) / blow)
    if foe.kind == GANON:                                    # after every one he is somewhere else
        return ELSEWHERE * (1 if foe.state else 1 + ceil(foe.hp / blow))
    return max(1, ceil(foe.hp / blow))


def around(room: int, column: int, row: int, away: int = 2) -> dict[int, int]:
    """Where he stands to do something to what fills 2x2 tiles from here on, so many tiles from it, and the way he looks
    then. Coming from below he gets a tile closer: only his feet need room."""
    stands = {}
    for way, (dx, dy) in WAYS.items():
        x, y = column - away * dx, row + 1 - away * dy - (dy < 0)
        if 0 <= x <= LAST and TOP <= y <= BOTTOM:
            stands[place(room, x, y)] = way
    return stands


def _apart(foe: Foe, now: Now) -> int:
    return max(abs(foe.x - now.x), abs(foe.y - now.y))


def _toward(foe: Foe, now: Now, far: int) -> Iterator[int]:
    """The ways to turn to hit him from here."""
    dx, dy = foe.x - now.x, foe.y - now.y
    if abs(dy) <= IN_LINE and abs(dx) <= far:
        yield RIGHT if dx > 0 else LEFT
    if abs(dx) <= IN_LINE and abs(dy) <= far:
        yield DOWN if dy > 0 else UP


def open_game() -> Session:
    from ...systems.nes.system import NesSystem
    session = NesSystem("LegendOfZeldaPRG0-Nes", ram_size=memory.RAM_SIZE, every_button=True).connect()
    session.wait_until_live()
    return session

