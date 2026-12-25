"""Getting about on Zebes: through the doors that take missiles, by the lifts, and hunting for what that takes.

`terrain.py` knows about how to get somewhere and `samus.py` works it out on copies of the game. What remains is to have
enough missiles for the doors on the way, enough energy to get there, and the lifts from one area to the next.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from ...skills import Stuck
from ...skills.rehearsing import Copies
from ...skills.ways import Step
from ...systems.nes.controller import DOWN, UP
from .memory import HAS_HIGH_JUMP, KRAID_HIMSELF, KRAIDS_STATUE, ON_A_LIFT, RIDLEY_HIMSELF, RIDLEYS_STATUE, Now
from .rom import BRINSTAR, HIGH, KRAID, NORFAIR, RIDLEY, TOURIAN, WAY_UP, WIDE, Rom, Room, Thing
from .samus import Pad, Samus, Supplies
from .terrain import Place

TO_TOURIAN = 3
LIFTS = {1: (BRINSTAR, NORFAIR), 2: (BRINSTAR, KRAID), TO_TOURIAN: (BRINSTAR, TOURIAN), 4: (NORFAIR, RIDLEY)}
PLATFORM = range(14, 18), range(14, 16)    # where she stands on one, across and down in its room: between the pillars,
#                                            not on top of them
A_RIDE = 1500                              # frames
TRIES = 60_000                             # to find a way in one go
LEAST, PER_FRAME, SPARE = 30, 1 / 100, 25  # the energy she sets out with at least: so much, more for every frame it will
#                                            take her, and when she refills this much on top ...
A_TILE_OF_LAVA = 3                         # ... and for every one of these
SET_OUT = 0.6                              # how full of energy she wants to be when she leaves for another part of Zebes
A_FIND = 2_500                             # tries to get something out of whoever is around, times two if there are pipes
ROOMS, CHOICE, DETOUR = 12, 4, 2           # how many she looks into for somebody to shoot, how many of them to pick the
#                                            nearest from, and how much farther a room may be if they never run out there


@dataclass(frozen=True)
class In:
    """Is she in one of these rooms?"""
    rooms: tuple[Room, ...]

    def __call__(self, now: Now) -> bool:
        return now.room in self.rooms


@dataclass(frozen=True)
class On:
    """Does she stand on one of these places?"""
    places: frozenset[Place]

    def __call__(self, now: Now) -> bool:
        return now.grounded and (*now.feet, now.across) in self.places


class Traveller(Samus):
    def __init__(self, pad: Pad, rom: Rom, copies: Copies | None = None, say: Callable[[str], None] = print,
                 milestone: Callable[[], None] = lambda: None) -> None:
        super().__init__(pad, rom, copies)
        self.say, self.milestone = say, milestone
        self.patience = 1                                    # how much more than usual she thinks before she gives up

    def wait_until(self, ready: Callable[[Now], bool], buttons: int = 0) -> None:
        for _ in range(A_RIDE // 4):
            if ready(self.look()):
                return
            self.pad.do((4, buttons))
        raise Stuck("the game doesn't go on")

    # --- getting somewhere -----------------------------------------------------------------------------
    def reach(self, places: Iterable[Place], there: Callable[[Now], bool], what: str,
              to_spare: Supplies = Supplies(), goal: str = "") -> list[tuple[Step, ...]]:
        """Go to the nearest of these places. If she is short of energy for the way, or of missiles for the doors on it,
        she hunts for some as she goes along; and if she wants to have something `to_spare` when she gets there, for that
        too. The copies are told where to, so `there` can't be a function made on the spot. If the `goal` has a name she
        remembers the way there. The legs of it are what she returns."""
        places, far, known, legs = list(places), None, self.known(goal), []
        been: set[Room] = set()                              # where there is nothing more to be had
        while not there(now := self.look()):
            if far is None or self.frames_to(far, now) is None:
                far = self.far_from(places, now)
            spot = next(((place, level) for place, level, _ in self.spots(now) if far.get(place, level) is not None), None)
            if spot is None:
                raise Stuck(f"there is no way {what} on the map")
            terrain, way = self.terrain(now), far.way(*spot)
            doors = terrain.missile_doors(way)
            left, through = now.missiles, None
            for behind, missiles in doors:
                if (left := left - missiles) < 0:
                    break
                through = behind
            closed = left < 0 and through is None            # she can't open the first of them
            energy = to_spare.energy + int(
                LEAST + far.get(*spot) * PER_FRAME + terrain.lava_on(way) * A_TILE_OF_LAVA)
            if closed or now.energy < min(energy, now.most_energy) or now.missiles < min(to_spare.missiles, now.room_for):
                wanted = Supplies(energy + SPARE, min(
                    now.room_for, to_spare.missiles + sum(missiles for _, missiles in doors)))
                if self.forage(wanted, been, way[:doors[0][0]] if closed else way):
                    continue
                if closed and self.look().missiles < doors[0][1]:
                    raise Stuck("there are no missiles to be had for the door")
                been.add(self.look().room)
            if left >= 0:
                leg = self.next_leg(far, there, what, TRIES * self.patience, known)
            else:
                room = _room(way[through][0])
                door = self.far_from([place for place, _ in way[through:] if _room(place) == room], self.look())
                leg = self.next_leg(door, In((room,)), "through the door", TRIES * self.patience, known)
            legs.append(leg.steps)
            self.milestone()
        self.remember(goal, legs)
        return legs

    def _goal(self, what: str, where: Place | Room) -> str:
        """The name of a way. With High Jump Boots she goes another one."""
        return f"{what} {where[0]} {where[1]}{' by high jumps' * self.look().has(HAS_HIGH_JUMP)}"

    def fetch(self, things: Iterable[Thing], got: Callable[[Now], bool]) -> Thing:
        """Whichever of these things is nearest. Returns which it was."""
        goals = {thing: self._goal(f"to the {thing.what}", thing.room) for thing in things}
        only = next(iter(goals.values())) if len(goals) == 1 else ""
        legs = self.reach([spot for thing in goals for spot in _around(thing)], got, f"to the {next(iter(goals)).what}",
                          goal=only)
        x, y = self.look().feet
        got_it = min(goals, key=lambda thing: abs(thing.at[0] - x) + abs(thing.at[1] - y))
        if not only:                                         # now she knows where it was that she went
            self.remember(goals[got_it], legs)
        return got_it

    def travel(self, area: str, provisions: Supplies | None = None) -> None:
        """By the lifts to another part of the planet, and with these provisions. Without any idea what it is going to
        take: with all the missiles she can carry, and most of the energy."""
        while (now := self.look()).area != area:
            self._ride(*_next_lift(now.area, area), provisions or Supplies(int(SET_OUT * now.most_energy), now.room_for))
            self.milestone()

    def go_into(self, room: Room, what: str, to_spare: Supplies = Supplies()) -> None:
        x, y = room
        self.reach([(WIDE * x + i, HIGH * y + j, across) for i in range(WIDE) for j in range(HIGH)
                    for across in (True, False)], In((room,)), what, to_spare, self._goal(what, room))

    def nearest(self, number: int) -> Room:
        """The nearest room of those that are built the same."""
        terrain = self.terrain(now := self.look())
        for room, _ in terrain.rooms_around(now.room):
            if terrain.number(room) == number:
                return room
        raise Stuck("there is no such room around here")

    def fight(self, whom: int, what: str) -> None:
        """Beat one of the big ones that is in the same room."""
        if whom not in self.look().beaten:
            self.beat(whom, what, TRIES * self.patience)
            self.put_away()
            self.milestone()

    def platforms(self, kind: int) -> frozenset[Place]:
        """Where she stands when she is on this lift."""
        across, down = PLATFORM
        return frozenset((WIDE * x + i, HIGH * y + j, sideways) for area, (x, y), which in self.rom.elevators
                         if area == self.look().area and which == kind for i in across for j in down
                         for sideways in (True, False))

    def _past_the_statues(self) -> None:
        """Two statues block the way to Tourian. Whoever has beaten those they are of can shoot them away, and gets a
        bridge."""
        if not self.look().beaten >= {KRAID_HIMSELF, RIDLEY_HIMSELF}:
            raise Stuck("Kraid and Ridley have to be beaten before there is a way to Tourian")
        for statue in KRAIDS_STATUE, RIDLEYS_STATUE:
            if statue not in self.look().beaten:
                self.go_into(self.nearest(self.rom.areas[BRINSTAR].statues), "to the statues")
                self.fight(statue, "to shoot the statue away")

    def _ride(self, lift: int, up: bool, provisions: Supplies) -> None:
        if lift == TO_TOURIAN and not up:
            self._past_the_statues()
        places = self.platforms(lift | WAY_UP * up)
        goal = self._goal("to the lift", min(places))
        self.reach(places, On(places), "to the lift", provisions, goal)
        self.refill(provisions)
        self.reach(places, On(places), "to the lift", goal=goal)
        self.wait_until(lambda n: n.does == ON_A_LIFT, UP if up else DOWN)
        self.wait_until(lambda n: n.does != ON_A_LIFT and n.playing and n.grounded)

    # --- supplies --------------------------------------------------------------------------------------
    def refill(self, wanted: Supplies) -> bool:
        """Hunt for it, here or wherever there is somebody. False if she can't get as much as that."""
        been: set[Room] = set()
        while self.short(self.look(), wanted) > 0 and self.forage(wanted, been):
            pass
        return self.short(self.look(), wanted) <= 0

    def forage(self, wanted: Supplies, been: set[Room], way: Iterable[tuple[Place, int]] = ()) -> bool:
        """One step toward having that: hunt here, or go where there is somebody, rather on the way than elsewhere. False
        if she has it, or there is no such place that she hasn't `been` to."""
        now = self.look()
        if self.short(now, wanted) <= 0 or len(been) >= ROOMS:
            return False
        if now.room not in been and self.worth_hunting(now, wanted):
            self.hunt(wanted, A_FIND * self.patience * (1 + self.terrain(now).pipes(now.room)))
            been |= {now.room, self.look().room}
            return True
        been.add(now.room)
        return self._look_elsewhere(been, list(dict.fromkeys(_room(place) for place, _ in way)))

    def worth_hunting(self, now: Now, wanted: Supplies) -> bool:
        """Is there somebody here to shoot, and will they leave anything behind that she is short of?"""
        return self.still_to_be_had(now, wanted) and (
            self.terrain(now).pipes(now.room) or any(True for _ in self.chances(now, wanted)))

    def _look_elsewhere(self, been: set[Room], ahead: list[Room]) -> bool:
        """To another room with somebody in it to shoot: the next one ahead, or else one of the nearest, and rather one
        where they never run out."""
        terrain = self.terrain(now := self.look())
        away = {room: n + DETOUR * (not terrain.pipes(room)) for room, n in terrain.rooms_around(now.room)
                if room not in been and terrain.game(room)}
        nearest = sorted(away, key=away.get)
        for rooms in [[room] for room in ahead if room in away][:1] + [
                nearest[i:i + CHOICE] for i in range(0, len(nearest), CHOICE)]:
            try:
                self.cross_to([spot for room in rooms for spot in terrain.game(room)], In(tuple(rooms)),
                              "to where somebody is", TRIES // 3)
            except Stuck:
                been.update(rooms)
                continue
            self.milestone()
            return True
        return False


def _next_lift(here: str, area: str) -> tuple[int, bool]:
    """Which lift to take first, and whether it goes up."""
    ways: list[tuple[str, list[tuple[int, bool]]]] = [(here, [])]
    for at, taken in ways:
        if at == area:
            return taken[0]
        for lift, (above, below) in LIFTS.items():
            if at in (above, below) and (to := below if at == above else above) not in [a for a, _ in ways]:
                ways.append((to, [*taken, (lift, at == below)]))
    raise Stuck(f"no lift goes to {area}")


def _room(place: Place) -> Room:
    return place[0] // WIDE, place[1] // HIGH


def _around(thing: Thing) -> list[Place]:
    """Where her feet can be when she touches it: she is as wide as it is, so right beside it will do."""
    x, y = thing.at
    return [(x + i, y + j, across) for i in range(-1, 3) for j in range(4) for across in (True, False)]
