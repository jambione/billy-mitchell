"""Getting about above ground: from screen to screen, into caves and shops, opening what is hidden, and earning money."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import NamedTuple

from ...skills import Stuck
from ...skills.hunting import Chance, Hunting
from ...skills.rehearsing import Copies
from ...skills.strolling import Nearness
from ...skills.ways import Step
from ...systems.nes import bare
from ...systems.nes.controller import B, DOWN, LEFT, RIGHT, START, UP
from . import memory
from .land import A_LADDER, BOTTOM, LAST, TOP, is_open, place, where
from .link import PACE, PUSH, SLOTS, WAYS, Below, InRoom, Link, OnThe, Pad, around, open_game
from .memory import DROPPED, IN_A_CAVE, TAKEN, WALKING, Now
from .rom import (A_HEART_BY_THE_SEA, ABOVE, ACROSS, ARMOS, ARROW, BAIT, BLUE_CANDLE, BLUE_POTION, BOMB, BOMBS, BOOMERANG, BOW, BURN,
                  EAST, FIVE_RUPEES, FLUTE, HIGH, MAGIC_BOOMERANG, NORTH, PLAY, RED_CANDLE, RED_POTION, ROOMS, RUPEE, Rom,
                  SECRET_MONEY, SIDES, SOUTH, Secret, WAND, WEST, WIDE)

MENU = 0xE1                                # what the game says about the menu; 0: it is shut
FLAMES = 3, 4                              # tiles from a bush: a candle's flame lands two squares ahead of him
COUNTER = 88, 120, 152                     # across, where the things in a cave lie
THE_WAY_OUT = 112
NEAR = 1                                   # tiles from which he touches something
A_FIND = 4_000                             # tries to get something out of whoever is around
ROOMS_TO_LOOK = 30                         # screens he looks for somebody on before he gives up
ALL_ROUND = 255                            # rupees he can carry

# What is left behind, and what it brings: rupees, health in 256ths, bombs.
A_HEART_LEFT, A_FAIRY = 0x22, 0x23
FINDS = {RUPEE: (1, 0, 0), FIVE_RUPEES: (5, 0, 0), A_HEART_LEFT: (0, 256, 0), A_FAIRY: (0, 768, 0), BOMBS: (0, 0, 4)}
A_RUPEE, SOME_HEALTH, A_BOMB = 60.0, 0.8, 40.0         # frames it takes to come by one of each, about
A_HEART_HUNTED = 1500.0                    # ... and by a heart, if somebody has to be found first who leaves one
THE_SHORE = 15, 14                         # where he stands before the pond of the fairies
NOT_FOR_LONG = 160.0                       # frames that somebody to beat counts for besides getting to him


class Wants(NamedTuple):
    """What he wants to have, at least."""
    rupees: int = 0
    health: int = 0
    bombs: int = 0


class Traveller(Link, Hunting):
    best_find = 5 * A_RUPEE

    def __init__(self, pad: Pad, rom: Rom, copies: Copies | None = None, say: Callable[[str], None] = print,
                 milestone: Callable[[], None] = lambda: None) -> None:
        super().__init__(pad, rom, copies)
        self.say, self.milestone = say, milestone

    # --- getting somewhere -----------------------------------------------------------------------------
    def reach(self, places: Iterable[int], there: Callable[[Now], bool], what: str, goal: str = "",
              mazes: Mapping[int, tuple[str, ...]] | None = None) -> None:
        """Go to the nearest of these places, a few screens at a time, and by one of the `mazes` if it takes that."""
        places, known, mazes = list(places), self.known(goal), dict(self.rom.mazes if mazes is None else mazes)
        legs: list[tuple[Step, ...]] = []
        while not there(now := self.look()):
            if not now.playing:                              # on his way to another screen, say
                now = self.wait_until(lambda now: now.playing or there(now))
            far = self.far_from(places, now)
            if self.frames_to(far, now) is None:
                if now.level == ABOVE and self._through_a_maze(mazes, far):
                    continue
                raise Stuck(f"there is no way {what} on the map")
            legs.append(self.next_leg(far, there, what, known=known).steps)
            self.milestone()
        self.remember(goal, legs)

    def _through_a_maze(self, mazes: dict[int, tuple[str, ...]], far: Nearness) -> bool:
        """Beyond the one that leads there, for what can't be reached any other way. `far`: how far it is from where."""
        room = next((room for room, sides in mazes.items() if any(
            far.get(at) is not None for at in self.anywhere(room + SIDES[sides[-1]]))), None)
        if room is None:
            return False
        ways = mazes.pop(room)
        self.go_to(room, mazes)
        for side in ways:
            if self.look().room != room:                     # that hasn't gone as it should
                break
            self.walk_out(side)
        return True

    def walk_out(self, side: str) -> None:
        """Out of this screen on that side, wherever that leads."""
        land, room = self.terrain(self.look()), self.look().room
        edge = {NORTH: [(c, TOP) for c in range(WIDE)], SOUTH: [(c, BOTTOM) for c in range(WIDE)],
                WEST: [(0, r) for r in range(HIGH)], EAST: [(LAST, r) for r in range(HIGH)]}[side]
        places = [at for spot in edge if land.is_clear(at := place(room, *spot))]
        self.reach(places, OnThe(frozenset(places)), "to the edge")
        self._until(lambda: self.look().mode != WALKING, PUSH[side])
        self.wait_until(lambda now: now.playing)
        self.milestone()

    def anywhere(self, room: int) -> list[int]:
        land = self.terrain(self.look())
        return [at for column in range(LAST + 1) for row in range(TOP, BOTTOM + 1)
                if land.is_clear(at := place(room, column, row))]

    def go_to(self, room: int, mazes: Mapping[int, tuple[str, ...]] | None = None) -> None:
        if self.look().room != room:
            self.reach(self.anywhere(room), InRoom(room), what := f"to screen {room:02X}", what, mazes)

    # --- what he has in his bag ------------------------------------------------------------------------
    def wield(self, item: int) -> None:
        """Get it out, by the menu."""
        slot, now = SLOTS[item], self.look()
        if not (now.bombs if item == BOMBS else now.has(item)):
            raise Stuck("that isn't in his bag")
        if now.in_hand == slot:
            return
        self._until(lambda: self.pad.byte(MENU) == 0)
        self.pad.do((2, START), (50, 0))
        for _ in range(40):                                  # it takes a while until the menu listens to him
            if self.pad.byte(memory.SELECTED) == slot:
                break
            self.pad.do((2, RIGHT), (10, 0))
        else:
            self.pad.do((2, START))
            raise Stuck("the menu doesn't get there")
        self.pad.do((2, START))
        self._until(lambda: self.pad.byte(MENU) == 0)

    def use_inside(self, item: int) -> None:
        """Not in a doorway or right at the edge, where the game doesn't let him."""
        now = self.look()
        inside = [place(now.room, *where(at)[1:]) for at in self.anywhere(now.room)
                  if 6 <= where(at)[1] <= 24 and 7 <= where(at)[2] <= 16]
        self.reach(inside, OnThe(frozenset(inside)), "into the room")
        self.wield(item)
        self.pad.do((2, B), (10, 0))

    def _until(self, ready: Callable[[], bool], buttons: int = 0) -> None:
        for _ in range(600):
            if ready():
                return
            self.pad.do((1, buttons))
        raise Stuck("the game doesn't go on")

    def turn(self, way: int) -> None:
        self.pad.do((1, way), (1, 0))

    # --- what is hidden ---------------------------------------------------------------------------------
    def open_up(self, secret: Secret) -> None:
        """Do to it what it takes."""
        room, (x, y) = secret.room, secret.at
        self.go_to(room)
        if secret.deed == PLAY:
            return self._play_the_flute()
        land = self.terrain(self.look())
        stands = {at: way for away in FLAMES if secret.deed == BURN for at, way in around(room, x, y, away).items()
                  } or around(room, x, y)
        shores = {} if any(map(land.is_clear, stands)) else {
            shore: way for at, way in stands.items() if (shore := self._shore(at, way)) is not None}
        stands = {at: way for at, way in stands.items() if land.is_clear(at)} | shores
        tried: set[int] = set()
        in_peace = False
        for _ in range(8):
            if self.has_come_to_light():
                break
            left = [at for at in stands if at not in tried] or list(stands)      # from another side next time
            self.reach(left, there := Standing(frozenset(left)), "to what is hidden there")
            if there(now := self.look()):
                at = place(room, *now.spot)
                if at in shores:
                    self._onto_the_ladder(shores[at])
                with self.pad.imagining():                   # the blue candle only burns once
                    self._work_on(secret.deed, stands[at])
                    opens, hurts = self.has_come_to_light(), self.look().health < now.health
                if opens and (in_peace or not hurts):
                    self._work_on(secret.deed, stands[at])
                elif opens:
                    in_peace = True
                    try:
                        self.clear("to work in peace")
                    except Stuck:
                        pass                                 # so it has to be done with them around
                else:
                    tried.add(at)
        if not self.has_come_to_light():
            raise Stuck(f"nothing opens on screen {room:02X}")
        self.milestone()

    def _shore(self, at: int, way: int) -> int | None:
        """If that is in the water: from where he gets onto his ladder there."""
        land, (room, column, row), (dx, dy) = self.terrain(self.look()), where(at), WAYS[way]
        for n in range(1, A_LADDER + 1):
            if not land.is_wet(room, column - (n - 1) * dx, row - (n - 1) * dy):
                break
            if land.is_clear(shore := place(room, column - n * dx, row - n * dy)):
                return shore
        return None

    def _onto_the_ladder(self, way: int) -> None:
        """As far as it goes: a tile short of a wall."""
        self.pad.do((20, way), (2, 0))

    def _play_the_flute(self) -> None:
        self.use_inside(FLUTE)
        self.wait_until(lambda now: self.has_come_to_light())
        self.wait_until(lambda now: now.playing)
        self.milestone()

    def has_come_to_light(self) -> bool:
        """Is there a way in to be seen on this screen, or something to be had?"""
        now = self.look()
        return bool(self.terrain(now).ways_in(now.room)) or now.treasure is not None

    def _work_on(self, deed: str, way: int) -> None:
        if deed in (BOMB, BURN):
            self.wield(BOMBS if deed == BOMB else BLUE_CANDLE)
            self.turn(way)
            self.pad.do((2, B))
            for _ in range(40):
                self.pad.do((4, 0))
                if not self.look().bomb:
                    break
        elif deed == ARMOS:                                  # he comes to life. Better not to stand too close then
            self.pad.do((6, way))
            back = next(button for button, d in WAYS.items() if d == tuple(-x for x in WAYS[way]))
            self.pad.do((10, back))
            for _ in range(40):
                if self.has_come_to_light():
                    break
                self.pad.do((4, 0))
        else:
            self.pad.do((90, way), (30, 0))

    # --- in the caves ----------------------------------------------------------------------------------
    def visit(self, room: int) -> None:
        """Into the cave on this screen, wherever its way in is."""
        self.go_to(room)
        if not self.has_come_to_light() and (secret := next((s for s in self.rom.secrets if s.room == room), None)):
            self.open_up(secret)
        land = self.terrain(self.look())
        if not (ways := land.ways_in(room)):
            raise Stuck(f"there is no way in on screen {room:02X}")
        self.reach([at for at in ways], Below(), "into the cave", f"into the cave on {room:02X}")
        self.wait_until(lambda now: now.playing and bool(now.foes) or now.level != ABOVE and now.mode == WALKING)

    def take(self, what: int) -> None:
        """One of the things there, and pay for it."""
        ware = next((w for w in self.rom.wares(self.rom.cave(self.look().room)) if w.what == what), None)
        if ware is None:
            raise Stuck("that isn't to be had here")
        before = self.look()
        for _ in range(400):
            now = self.look()
            if now.bag != before.bag or now.mode != IN_A_CAVE:
                break
            aside = COUNTER[ware.place] - now.x
            self.pad.do((1 if abs(aside) < 4 else 2, 0 if not now.playing else
                         UP if now.y > 184 or abs(aside) <= 1 else RIGHT if aside > 0 else LEFT))
        else:
            raise Stuck("he can't get it")
        bag = None
        while bag != (bag := self.look().bag):               # the money is counted out coin by coin
            self.pad.do((24, 0))

    def leave(self) -> None:
        for _ in range(400):
            if (now := self.look()).mode == WALKING and now.playing:
                return
            aside = THE_WAY_OUT - now.x if now.mode == IN_A_CAVE and now.playing else 0
            self.pad.do((1 if abs(aside) < 4 else 2, DOWN if abs(aside) <= 1 else RIGHT if aside > 0 else LEFT))
        raise Stuck("he can't get out of the cave")

    def fetch(self, what: int, room: int) -> None:
        """Something from a cave: there, in, and out again."""
        self.visit(room)
        self.take(what)
        self.leave()
        self.milestone()

    def pick_up(self) -> None:
        """What lies here."""
        now = self.look()
        room = now.room
        if now.treasure is None or now.notes[room] & TAKEN:
            return
        _, x, y = now.treasure
        land = self.terrain(now)
        self.reach(land.beside(room, x // 8, (y - 61 + 4) // 8 + 1, NEAR), Taken(room), "to what lies there")
        self.wait_until(lambda now: now.playing)
        self.milestone()

    def fetch_from(self, room: int) -> None:
        """What lies in the open on that screen, or comes to light there."""
        self.go_to(room)
        if self.look().treasure is None and (secret := next((s for s in self.rom.secrets if s.room == room), None)):
            self.open_up(secret)
        self.pick_up()

    def caves(self, with_a: int) -> list[int]:
        """The screens with a cave where this is to be had."""
        return [room for room in range(ROOMS) if self.rom.counts(room)
                and any(w.what == with_a for w in self.rom.wares(self.rom.cave(room)))]

    def nearest_cave(self, rooms: Iterable[int], prices: Mapping[int, float] | None = None) -> int:
        """Of the caves on these screens the one that is nearest, if he can get into it. `prices`: what else speaks against
        each of them, in frames."""
        now, land = self.look(), self.terrain(self.look())
        far = land.distances([place(now.room, *now.spot)])               # as a rule it is as far there as it is back
        away = {}
        for room in rooms:
            if not self.can_open(room, now):
                continue
            step = min((f for at in self._doorstep(room) if (f := far.get(at)) is not None), default=None)
            if step is None:                                 # there may be a way there, only none back
                step = self.frames_to(self.far_from(self._doorstep(room), now), now)
            if step is not None:
                away[room] = step + (prices or {}).get(room, 0.0)
        if not away:
            raise Stuck("there is no way to any of the caves")
        return min(away, key=away.get)

    def buy(self, what: int) -> None:
        """Get something from a cave, and have the money for it first."""
        price = {room: next(w.price for w in self.rom.wares(self.rom.cave(room)) if w.what == what)
                 for room in self.caves(what)}
        if not price:
            raise Stuck("that isn't to be had in any cave")
        room = self.nearest_cave(price, {room: A_RUPEE * rupees for room, rupees in price.items()})
        self.earn(price[room])
        self.fetch(what, room)

    # --- money, health, bombs ---------------------------------------------------------------------------
    def short(self, now: Now, wanted: Wants) -> float:
        return (A_RUPEE * max(0, wanted.rupees - now.rupees) + A_BOMB * max(0, wanted.bombs - now.bombs)
                + SOME_HEALTH * max(0, min(wanted.health, now.most_health) - now.health))

    def has_found(self, now: Now, wanted: Wants) -> bool:
        return now.found

    def chances(self, now: Now, wanted: Wants) -> Iterator[Chance]:
        needs = (max(0, wanted.rupees - now.rupees), max(0, min(wanted.health, now.most_health) - now.health),
                 max(0, wanted.bombs - now.bombs))
        prices = A_RUPEE, SOME_HEALTH, A_BOMB
        for foe in now.foes:
            if foe.kind == DROPPED and foe.state in FINDS:
                worth = sum(price * min(need, brings) for price, need, brings in zip(prices, needs, FINDS[foe.state]))
                if worth:
                    yield Chance((abs(foe.x - now.x) + abs(foe.y - now.y)) / PACE, worth, (foe.state, foe.x // 8, foe.y // 8))
        for target in self.targets(now):
            yield Chance(target.away + self.a_hit * target.hits + NOT_FOR_LONG, A_RUPEE, (target.whom, target.hits))

    def supply(self, wanted: Wants, screens: int = ROOMS_TO_LOOK) -> bool:
        """Hunt until he has that, from one screen to the next."""
        been: list[int] = []
        while self.short(now := self.look(), wanted) > 0:
            if any(True for _ in self.chances(now, wanted)):
                self.hunt(wanted, A_FIND)
                self.milestone()
                if self.short(now := self.look(), wanted) <= 0:
                    break
            been.append(now.room)
            if len(been) > screens:
                return False
            self._to_the_next(been)
        return True

    def get_well(self, share: float, screens: int = ROOMS_TO_LOOK) -> None:
        """Have that much of his health again: from a fairy, who gives it all, or else from whoever leaves hearts."""
        now = self.look()
        if (missing := int(share * now.most_health) - now.health) <= 0:
            return
        ponds = self._ponds()
        far = self.frames_to(self.far_from(ponds, now), now)
        if far is None or far > A_HEART_HUNTED * missing / 256:
            self.supply(Wants(health=now.health + missing), screens)
        else:
            self._to_the_pond(ponds)

    def _to_the_pond(self, ponds: list[int]) -> None:
        self.reach(ponds, InOneOf(frozenset(where(at)[0] for at in ponds)), "to the fairies")
        shore = place(self.look().room, *THE_SHORE)
        self.reach([shore], Standing(frozenset([shore])), "to the pond")
        self.wait_until(lambda now: now.health >= now.most_health - 255, UP)
        self.wait_until(lambda now: now.playing)
        self.milestone()

    def _ponds(self) -> list[int]:
        return [at for room in range(ROOMS) if self.rom.who(ABOVE, room) == memory.FAIRY for at in self.anywhere(room)]

    def get_the_sword_back(self) -> None:
        """The fairies can help him there."""
        self.say("      he has no sword any more")
        self._to_the_pond(self._ponds())

    def _to_the_next(self, been: list[int]) -> None:
        now = self.look()
        beside = [now.room + d for d in (1, -1, ACROSS, -ACROSS) if 0 <= now.room + d < ROOMS
                  and (abs(d) != 1 or (now.room + d) // ACROSS == now.room // ACROSS)]
        for room in sorted(beside, key=lambda room: been[::-1].index(room) if room in been else 99, reverse=True):
            far = self.far_from(self.anywhere(room), now)
            if self.frames_to(far, now) is not None:
                return self.go_to(room)
        raise Stuck("there is nowhere to go from here")

    def earn(self, price: int) -> None:
        """Have that much money: from where some is hidden, as long as there is any, or else from whoever has some."""
        while (now := self.look()).rupees < price:
            if (room := self._nearest_money(now)) is not None:
                self.fetch(RUPEE, room)
            elif not self.supply(Wants(rupees=price)) and self.look().rupees <= now.rupees:
                raise Stuck("there is no money to be had")

    def _nearest_money(self, now: Now) -> int | None:
        """The screen of the nearest secret money that he hasn't taken yet and can get at."""
        rooms = {room: -A_RUPEE / 3 * SECRET_MONEY[self.rom.cave(room)] for room in range(ROOMS) if self.rom.cave(room)
                 in SECRET_MONEY and self.rom.counts(room) and not now.notes[room] & TAKEN}
        try:
            return self.nearest_cave(rooms, rooms)
        except Stuck:
            return None

    def _doorstep(self, room: int) -> list[int]:
        """Where he stands right before the way into the cave there."""
        land = self.terrain(self.look())
        if room == A_HEART_BY_THE_SEA:
            return self.anywhere(room)
        ways = [where(at)[1:] for at in land.ways_in(room)] or [(x, y + 1) for _, at_, (x, y) in self.rom.secrets if at_ == room]
        return [at for column, row in ways for dx in range(-2, 3) for dy in range(-2, 3)
                if 0 <= column + dx <= LAST and TOP <= row + dy <= BOTTOM and land.is_clear(
                    at := place(room, column + dx, row + dy))]

    def can_open(self, room: int, now: Now) -> bool:
        """Does he have what it takes to get into the cave there?"""
        if is_open(now.notes, room):
            return True
        deeds = {s.deed for s in self.rom.secrets if s.room == room}
        return not (BOMB in deeds and not now.bombs or BURN in deeds and not now.has(BLUE_CANDLE)
                    or PLAY in deeds and not now.has(FLUTE))


@dataclass(frozen=True)
class InOneOf:
    """Is he on one of these screens?"""
    rooms: frozenset[int]

    def __call__(self, now: Now) -> bool:
        return now.room in self.rooms and now.playing


@dataclass(frozen=True)
class Taken:
    """Has he got what this room had?"""
    room: int

    def __call__(self, now: Now) -> bool:
        return bool(now.notes[self.room] & TAKEN)


class Standing(NamedTuple):
    """Is he right on one of these places?"""
    places: frozenset[int]

    def __call__(self, now: Now) -> bool:
        return place(now.room, *now.spot) in self.places and not now.x % 8 and now.y % 8 == 5


def open_copy() -> Traveller:
    """Somebody to try things out: on a bare console if there is one."""
    rom = Rom.load()
    return Traveller(Pad(bare.connect(rom.data) or open_game(), unseen=True), rom)
