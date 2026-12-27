"""Samus on the NES pad."""
from __future__ import annotations

import logging
from collections.abc import Hashable, Iterator
from math import ceil, log
from typing import NamedTuple

from ...abstractions import Session
from ...skills.crossing import Crossing, Toward
from ...skills.duelling import Beaten, Duelling
from ...skills.footing import FALLING, ROLLED, Distances
from ...skills.hunting import Chance, Hunting, Prey
from ...skills.leaping import Moment
from ...skills.rehearsing import Copies, Take
from ...systems.nes import bare
from ...systems.nes.controller import A, B, DOWN, LEFT, RIGHT, SELECT, UP
from ...systems.nes.pad import NesPad
from . import memory
from .memory import (ACTIVE, BLOWN, DROPPED_ENERGY, DROPPED_MISSILES, DROPPED_MUCH_ENERGY, EXPLODING, FROZEN, HAS_BALL,
                     HAS_BOMBS, HAS_ICE_BEAM, HURT, KRAIDS_STATUE, PICK_UP, THE_BRAIN, TOUGH_AS, Foe, Now)
from .rom import HIGH, TILE, Rom, Room
from .terrain import ABOVE, CHANGES, HERE, MISSILES_FOR, UNHURT, Place, Terrain

logger = logging.getLogger(__name__)

BREAK_OPEN = 0x100             # not a button: get a door open with missiles
BOMB_JUMP = 0x200              # neither: let a bomb throw her up, stand up in mid-air and jump from there
ARM = 0x400                    # nor this: missiles instead of the beam
LATER = 0x1000                 # nor this: so many frames later, times this. The dice are thrown anew every frame
THROWN = 39                    # pixels a bomb throws her up, if she stands up just when it pays most
TICKING_FOR = 52               # frames until a bomb has gone off. She waits for it: nothing gets better before that
SHUT = 2                       # a door
STRIDE = 8                     # frames a move takes
PACE, PULL = 1.5, 0.1          # pixels a frame she runs, and falls faster with every frame
WADING, LAVA = 0.5, 216        # pixels a frame in lava, and how far down it begins in a corridor
A_WHILE = 64                   # frames that make a difference for a hole that is going to close
HELD_UP = 1200                 # frames a door, a lift or a find may take at the most

CLOSE = 40                     # pixels from her within which a creature matters
RANGE, IN_LINE = 72, 14        # ... and within which it can be shot, and how far up or down it may be then
WORTH_A_SHOT = 32              # ... as she and they are moving, it's worth trying if it is a bit farther
A_HIT = 24.0                   # frames from one hit to the next
FAR = 160                      # the big ones she shoots from farther away. But there is no second missile before the
AT_ONCE, FLIES = 10.0, 4.0     # first has hit, and it takes a while even if it needn't fly: frames, and pixels a frame
AS_BIG, IN_HER_DOME = 30, 45   # ... from this far on: they are big, and the brain has a dome over it that is even bigger
NO_WAY = 600.0                 # frames it takes to get at somebody big if there is no way to
NEAR_ENOUGH = 150.0            # frames to go for what she could pick up; it doesn't lie there for long

HEALTH = 200.0                 # frames it is worth to keep her health, times the logarithm of what is left of it,
A_HURT = 12.0                  # ... and for every unit of energy, however many there are
DIRE, DIRER = 20, 0.6          # energy she doesn't go below if she had more: it wouldn't get her anywhere else. If she
#                                hadn't, so much of what she had
A_MISSILE, SOME_ENERGY = 60.0, 15.0        # frames it takes to come by a missile, or by one unit of energy
MUCH, LITTLE, A_FEW = 20, 5, 2             # energy they leave behind, if it is much or if it isn't; and missiles
IN_DEEP = 100.0                            # frames it is worth not to stand in lava
A_WASTE = 5.0                              # ... and not to fire a missile: every one she has fired costs so much


class Pad(NesPad):
    """The live game, or a copy of it."""

    def look(self) -> Now:
        return memory.read(self.session.read_state().ram)



class Supplies(NamedTuple):
    """What she wants to have, at least."""
    energy: int = 0
    missiles: int = 0


class Samus(Crossing, Hunting, Duelling):
    """Whoever moves her, on the live game or on a copy."""

    best_find = SOME_ENERGY * MUCH

    def __init__(self, pad: Pad, rom: Rom, copies: Copies | None = None) -> None:
        self.stage = self.pad = pad
        self.rom, self.copies = rom, copies
        self.lost = self.fired = 0                           # energy and missiles, in all she has done so far
        self._terrain: tuple[tuple, Terrain] | None = None
        self._finds: dict[Place | int, Distances] = {}

    def look(self) -> Now:
        return self.pad.look()

    def do(self, take: Take) -> Now:
        """What she has worked out, for real. What it comes to then is what counts."""
        before, promised, now = self.look(), super().do(take), self.look()
        self.lost += max(0, before.energy - now.energy)
        self.fired += max(0, before.missiles - now.missiles)
        now = now._replace(gained_energy=promised.gained_energy, gained_missiles=promised.gained_missiles)
        if now != promised:
            logger.warning("a copy of the game promised something else: %s and not %s", promised, now)
        return now

    # --- her moves -------------------------------------------------------------------------------------
    def moves(self, now: Now, last: int | None) -> list[int]:
        """Only what makes a difference: there is no jumping in mid-air, and no waiting where nothing happens."""
        something_near = _near(now) is not None or now.doors or now.holes
        breakable = self.terrain(now).breakable(now.feet)
        some = [RIGHT, LEFT]
        if not now.grounded or something_near or now.speed[0]:
            some.append(0)
        throws = self.aim.hints if isinstance(self.aim, Toward) else {}
        thrown = throws.get(now.room) is False
        if now.room in throws and now.grounded and not now.bombs:
            some += [BOMB_JUMP, BOMB_JUMP | RIGHT, BOMB_JUMP | LEFT]
        if now.rolled_up:
            return some + [UP] + ([B] if now.has(HAS_BOMBS) and (thrown or HERE in breakable) else [])
        if now.can_jump or now.rising:
            some += [RIGHT | A, LEFT | A, A]
        if now.has(HAS_BALL) and now.grounded:
            some.append(DOWN)
        shots = {way for where, way in (("right", RIGHT), ("left", LEFT), (ABOVE, UP)) if where in breakable}
        if now.doors:
            shots |= {RIGHT, LEFT}
        big = isinstance(self.aim, Beaten)
        if big and now.missiles and not now.armed:
            some.append(ARM)
        for foe in now.foes:
            if big and foe.kind == self.aim.whom and abs(foe.x - now.x) <= FAR and abs(foe.y - now.y) < WORTH_A_SHOT:
                shots.add(RIGHT if foe.x > now.x else LEFT)
            if foe.state in (ACTIVE, HURT, FROZEN) and (aside := abs(foe.x - now.x)) <= RANGE:
                side = RIGHT if foe.x > now.x else LEFT
                if abs(foe.y - now.y) < WORTH_A_SHOT:
                    shots.add(side)
                if aside < WORTH_A_SHOT and foe.y < now.y:
                    shots.add(UP)
                if isinstance(self.aim, Prey) and self._hits(foe, now) == 1 and abs(foe.y - now.y) < IN_LINE:
                    some += [B | side | LATER * frames for frames in range(1, STRIDE)]
        some += [B | way | hold for way in shots for hold in ((0, A) if now.rising else (0,))]     # letting go of the
        #                                                                                    button would end the jump
        return some + [BREAK_OPEN | (RIGHT if door.x > now.x else LEFT) for door in now.doors if door.state == SHUT
                       and now.missiles >= MISSILES_FOR.get(door.kind, 255) and abs(door.x - now.x) < RANGE
                       and abs(door.y - now.y) < 16]

    def move(self, which: int, now: Now) -> Now:
        before = now
        if which >= LATER:
            self.pad.do((which // LATER, which & (LEFT | RIGHT)))
            which %= LATER
        if which & BREAK_OPEN:
            self._break_open(which & (LEFT | RIGHT))
        elif which & ARM:
            self.pad.do((2, SELECT), (2, 0))
        elif which & BOMB_JUMP:
            way = which & (LEFT | RIGHT)
            if not now.rolled_up:
                self.pad.do((2, DOWN), (14, 0))
            self.pad.do((2, B), (54, 0), (3, UP), (12, 0), (STRIDE, A | way))
        elif which & B and now.rolled_up:
            self.pad.do((2, B), (TICKING_FOR, 0))
        elif which & B:
            self.pad.do((2, which), (STRIDE - 2, which & ~B))
        elif which & A and now.can_jump and now.jump_held:
            self.pad.do((1, which & ~A), (STRIDE - 1, which))
        else:
            self.pad.do((STRIDE, which))
        now = self._wait_it_out(which & (LEFT | RIGHT))
        if (now.gear, now.tanks, now.room_for) != (before.gear, before.tanks, before.room_for):
            self.pad.do((1, 0))                              # a find: the game stands still only from the next frame on
            now = self._wait_it_out(0)
        if now.energy > before.energy or now.missiles > before.missiles:
            now = now._replace(gained_energy=now.energy > before.energy, gained_missiles=now.missiles > before.missiles)
        return now

    def _break_open(self, way: int) -> None:
        """A door that only gives in to missiles: one after the other, until it does."""
        if not self.look().armed:
            self.pad.do((2, SELECT), (2, 0))
        self.pad.do((2, way), (1, 0))
        doors = [d.state for d in self.look().doors]
        for _ in range(150):
            now = self.look()
            if not now.missiles or [d.state for d in now.doors] != doors:
                break
            self.pad.do((2, 0) if now.shots else (2, B))
        self.put_away()

    def put_away(self) -> None:
        """No more missiles than she has to: back to the beam."""
        if self.look().armed:
            self.pad.do((2, SELECT), (2, 0))

    def _wait_it_out(self, holding: int) -> Now:
        """A door takes her through, and with a find the game stands still for its jingle."""
        for _ in range(HELD_UP // 4):
            now = self.look()
            if not now.in_door and now.playing and now.does != memory.ON_A_LIFT:
                break
            self.pad.do((4, holding))
        return now

    def foresee(self, now: Now, which: int) -> Now:
        x, y, rising, grounded = now.x, now.y, now.rising, now.grounded
        if which & BOMB_JUMP:
            return now._replace(y=y - THROWN, rising=now.leap, grounded=False, does=memory.JUMPING)
        if not which & B:                                    # shooting is for when nothing else helps
            pace = WADING if _in_lava(now) else PACE
            x += STRIDE * pace * (bool(which & RIGHT) - bool(which & LEFT))
        if now.rolled_up or which & DOWN:
            return now._replace(x=int(x), does=memory.STANDING if which & UP else memory.ROLLED_UP)
        if now.can_jump and which & A:
            rising, grounded = now.leap, False
        if grounded:
            return now._replace(x=int(x))
        if rising and which & A:
            speed = (2 * PULL * rising) ** 0.5
            up = min(rising, speed * STRIDE - PULL * STRIDE ** 2 / 2)
            y, rising = y - up, rising - up
        else:
            y, rising = y + max(0, now.speed[1]) * STRIDE + PULL * STRIDE ** 2 / 2, 0.0
        return now._replace(x=int(x), y=int(y), rising=rising, grounded=False)

    # --- where she is, and how she stands --------------------------------------------------------------
    def so_far(self, began: Now, now: Now) -> Moment | None:
        if now.dead or now.energy < min(DIRE, DIRER * began.energy) or now.area != began.area:
            return None                                      # some lift may be in the way
        alike = (*self.stance(now), tuple(door.state for door in now.doors), len(now.holes), _closing(now),
                 _near(now), tuple((foe.x // 4, foe.y // 4) for foe in now.foes if foe.state == FROZEN))
        price = (HEALTH * log(began.energy / now.energy) + A_HURT * (began.energy - now.energy)
                 + A_WASTE * max(0, began.missiles - now.missiles) + IN_DEEP * _in_lava(now))
        return Moment(alike, 0.0, price, (now.x // 16, (now.y + now.half) // 16, now.grounded, now.rolled_up))

    def stance(self, now: Now) -> Hashable:
        feet = now.y + now.half
        return (now.x // 4, feet if _in_lava(now) else feet // 4, now.across,          # in there she hardly moves at all
                "stands" if now.grounded else now.speed[1] // 2, now.rolled_up, now.can_jump)

    def terrain(self, now: Now) -> Terrain:
        key = now.area, now.gear, now.room_for, now.opened, now.beaten & CHANGES
        if self._terrain is None or self._terrain[0] != key:
            self._terrain = key, Terrain(self.rom, *key)
            self._finds.clear()
        return self._terrain[1]

    def spots(self, now: Now) -> Iterator[tuple[Place, int, float]]:
        x, y = now.feet
        level = (ROLLED if now.rolled_up else self.terrain(now).jumping if now.can_jump else
                 FALLING + y - int(now.y + now.half - 1 - now.rising) // TILE)
        for dx, dy in (0, 0), (1, 0), (-1, 0), (0, -1), (0, 1), (1, -1), (-1, -1), (1, 1), (-1, 1):
            yield (x + dx, y + dy, now.across), level, 4.0 * (abs(dx) + abs(dy))

    def hints(self, far: Distances, now: Now) -> dict[Room, bool]:
        """Where a bomb will have to throw her up: see `Terrain.throws_on`."""
        spot = next(((place, level) for place, level, _ in self.spots(now) if far.get(place, level) is not None), None)
        return self.terrain(now).throws_on(far.way(*spot)) if spot else {}

    def can_pause(self, now: Now) -> bool:
        return now.grounded and not now.bombs and not _in_lava(now)

    # --- hunting ---------------------------------------------------------------------------------------
    def short(self, now: Now, wanted: Supplies) -> float:
        return (A_MISSILE * max(0, min(wanted.missiles, now.room_for) - now.missiles)
                + SOME_ENERGY * max(0, min(wanted.energy, now.most_energy) - now.energy))

    @staticmethod
    def still_to_be_had(now: Now, wanted: Supplies) -> bool:
        """Will anything she is short of be left behind at all, before she comes through another door?"""
        missiles, energy = now.may_drop
        return bool(missiles and now.missiles < min(wanted.missiles, now.room_for)
                    or energy and now.energy < min(wanted.energy, now.most_energy))

    def has_found(self, now: Now, wanted: Supplies) -> bool:
        return (now.gained_missiles and now.missiles - A_FEW < wanted.missiles
                or now.gained_energy and now.energy - MUCH < wanted.energy)

    def chances(self, now: Now, wanted: Supplies) -> Iterator[Chance]:
        missiles = min(A_FEW, min(wanted.missiles, now.room_for) - now.missiles)
        energy = min(wanted.energy, now.most_energy) - now.energy
        worth = {DROPPED_MISSILES: A_MISSILE * missiles, DROPPED_ENERGY: SOME_ENERGY * min(LITTLE, energy),
                 DROPPED_MUCH_ENERGY: SOME_ENERGY * min(MUCH, energy)}
        little = max(worth[DROPPED_MISSILES], worth[DROPPED_ENERGY])
        for foe in now.foes:
            across, up = abs(foe.x - now.x), now.y - foe.y
            whom = foe.state, foe.x // 16, foe.y // 16, foe.hp, foe.drop
            if foe.state in (PICK_UP, EXPLODING):
                if (gain := worth.get(self._leaves(foe, now.area), 0)) > 0 and (to := self._to(foe, now)) is not None:
                    yield Chance(to, gain, whom)
            elif foe.state in (ACTIVE, HURT, FROZEN) and foe.hp < UNHURT:
                in_line = abs(up) + max(0, across - RANGE)                    # to shoot it from the side
                if up > 0:
                    in_line = min(in_line, across + max(0, up - RANGE))       # ... or from below
                yield Chance(in_line / PACE + A_HIT * self._hits(foe, now) + NEAR_ENOUGH, max(
                    little, worth[DROPPED_MUCH_ENERGY] * self.rom.areas[now.area].gives_much(foe.kind)), whom)

    # --- fighting the big ones --------------------------------------------------------------------------
    def to_beat(self, now: Now, whom: int) -> tuple[float, Hashable]:
        """`whom`: what kind of creature. It counts once the game has noted it, some time after the last hit."""
        if whom in now.beaten:
            return 0.0, None
        foe = next((foe for foe in now.foes if foe.kind == whom), None)
        if foe is None:                                      # not here yet. Or gone, and then it begins all over again
            return 2 * AT_ONCE * UNHURT, None
        if foe.state == EXPLODING or not foe.hp:
            return AT_ONCE, foe.state
        hits = ceil(foe.hp / (TOUGH_AS if now.armed else 1))
        flies = max(0, abs(foe.x - now.x) - _half(foe)) / FLIES
        under_way = now.missiles if foe.kind < KRAIDS_STATUE else tuple(x // 32 for x, _ in now.shots[:1])
        return ((1 + hits) * (AT_ONCE + flies) + self._to_get_at(foe, now),
                (foe.hp, foe.x // 8, foe.y // 8, under_way))

    def _to_get_at(self, foe: Foe, now: Now) -> float:
        """How long it takes her to be where she can shoot somebody big."""
        if foe.kind < KRAIDS_STATUE:                         # he comes and goes
            return (max(0, abs(foe.x - now.x) - FAR) + max(0, abs(foe.y - now.y) - IN_LINE)) / PACE
        if (far := self._finds.get(foe.kind)) is None:       # this one stays where it is, so the map tells
            terrain = self.terrain(now)
            far = self._finds[foe.kind] = terrain.distances(
                terrain.in_line((foe.x // TILE, foe.y // TILE), _half(foe) // TILE, FAR // TILE), within=NO_WAY)
        for (place, level, aside) in self.spots(now):        # she'll be up and down all the time, so it doesn't matter how
            frames = far.get(place, level if now.rolled_up else self.terrain(now).jumping)       # much of a jump is left
            if frames is not None:
                return frames + aside
        return NO_WAY

    def _hits(self, foe: Foe, now: Now) -> int:
        """How many shots it takes. The Ice Beam has to freeze it first."""
        return foe.hp + (now.has(HAS_ICE_BEAM) and foe.state != FROZEN)

    def _leaves(self, foe: Foe, area: str) -> int:
        """What it has left behind, or is about to."""
        much = foe.drop == DROPPED_MUCH_ENERGY and foe.state == EXPLODING
        return 0 if much and not self.rom.areas[area].gives_much(foe.kind) else foe.drop

    def _to(self, foe: Foe, now: Now) -> float | None:
        """How long it takes her to have what is left of it, if that isn't far."""
        x, y = foe.x // TILE, foe.y // TILE
        if (far := self._finds.get((x, y, now.across))) is None:
            far = self._finds[x, y, now.across] = self.terrain(now).distances(
                [(x + aside, y + below, now.across) for aside in (-1, 0, 1) for below in range(4)], within=NEAR_ENOUGH)
        frames = self.frames_to(far, now)
        return None if frames is None else frames + BLOWN * (foe.state == EXPLODING)


def _near(now: Now) -> tuple[int, int] | None:
    """Where the closest creature is, seen from her, if it is close: then waiting makes a difference."""
    close = [(max(abs(dx), abs(dy)), dx // 8, dy // 8) for foe in now.foes if foe.state in (ACTIVE, HURT)
             and abs(dx := foe.x - now.x) <= CLOSE and abs(dy := foe.y - now.y) <= CLOSE]
    return min(close)[1:] if close else None


def _half(foe: Foe) -> int:
    """How far somebody big reaches to the left and to the right."""
    return IN_HER_DOME if foe.kind == THE_BRAIN else AS_BIG


def _in_lava(now: Now) -> bool:
    return now.across and now.y % (HIGH * TILE) > LAVA


def _closing(now: Now) -> int | None:
    """About how long the holes right above her will stay open, at least."""
    return min((hole.left // A_WHILE for hole in now.holes if abs(hole.x + TILE - now.x) <= 2 * TILE
                and 0 <= now.y + now.half - hole.y <= now.leap + 2 * TILE), default=None)


def open_game() -> Session:
    from ...systems.nes.system import NesSystem
    session = NesSystem("Metroid-Nes-v0", ram_size=memory.RAM_SIZE, every_button=True).connect()
    session.wait_until_live()
    return session


def open_copy() -> Samus:
    """Somebody to try things out: on a bare console if there is one."""
    rom = Rom.load()
    return Samus(Pad(bare.connect(rom.data) or open_game(), unseen=True), rom)
