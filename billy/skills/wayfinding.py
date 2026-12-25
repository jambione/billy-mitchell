"""Finding the way: the cheapest walk to whatever he is after, across maps, stairs and doors.

A route is the list of pushes that lead there and the spots they pass through, so whoever walks it can notice at
once when the game did something else. Two things the planner never forgets: a step that hurts is worth a long
detour (the game says what each step costs), and walking into a building is the END of a route, because the street
outside is where you come back out.

With something to ride (`Riding`) the saddle is one more place to be: spots in it are other spots than those on
foot, and getting on or off is one more kind of step. So a trip by boat is planned like any walk. What he can't steer
himself, a ferry or a teleporter, is a single step with a price (`Passage`), and so is a charm that takes him there.
"""
from __future__ import annotations

import heapq
from abc import abstractmethod
from collections.abc import Callable, Hashable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, NamedTuple

from . import Skill

Spot = Hashable                # wherever one can stand: (map, x, y), a room number, ...
Way = Hashable                 # a push in some direction


class Step(NamedTuple):
    """One push, and what comes of it."""
    way: Way
    to: Spot | None            # where it leads; None if that is through `door`
    cost: int = 1
    warps: bool = False        # by stairs, a chute, a pit: the picture changes on the way
    door: Any = None           # the building it walks into


@dataclass
class Leg:
    """One step of a route: push `way`, and you should be at `spot`."""
    way: Way
    spot: Spot
    warps: bool = False


@dataclass
class Route:
    legs: list[Leg] = field(default_factory=list)
    door: tuple[Any, Way] | None = None           # the building it ends in, and the push that opens it
    cost: int = 0                                 # what all the steps cost together

    def __len__(self) -> int:
        return len(self.legs) + (1 if self.door else 0)

    def __bool__(self) -> bool:
        return True                               # a route of no steps is still a route


class Passage(NamedTuple):
    """The step of being taken somewhere, by a ferry, a flight, a teleporter: go in this way, and ask for it."""
    way: Way
    ask: Any = None            # what to ask for, if it goes to more than one place


class Charm(NamedTuple):
    """The step of being taken somewhere by something he carries: use it, from wherever he is."""
    thing: Hashable


class Wayfinding(Skill):
    """Find the cheapest walk to anything, across maps, stairs and doors, taking whatever goes there."""

    name = "find the way"

    passages: Mapping[Spot, tuple[Step, ...]] = {}       # what he could take from where, as things are now

    @abstractmethod
    def look_around(self, spot: Spot) -> Iterable[Step]:
        """Every push that leads somewhere from here. He looks once and remembers: what comes and goes (people, a
        locked door) isn't part of the map but something to `avoid`."""

    @cached_property
    def _known(self) -> dict[Spot, tuple[Step, ...]]:
        return {}

    def steps_from(self, spot: Spot) -> tuple[Step, ...]:
        if spot not in self._known:
            self._known[spot] = tuple(self.look_around(spot))
        return self._known[spot] + self.passages.get(spot, ())

    def route(self, start: Spot, goal: Callable[[Spot], bool] | None = None,
              door: Callable[[Any], bool] | None = None, avoid: Iterable[Spot] = (),
              limit: int = 400_000) -> Route | None:
        """The cheapest walk from `start` to a spot `goal` accepts, or into a building `door` accepts, that
        doesn't cross `avoid`. None if there is no such walk."""
        if goal and goal(start):
            return Route()
        avoid = set(avoid)
        best: dict[Spot, int] = {start: 0}
        came: dict[Spot, tuple[Spot, Leg]] = {}
        queue: list[tuple[int, int, Spot]] = [(0, 0, start)]
        looked = 0
        while queue and looked < limit:
            cost, _, at = heapq.heappop(queue)
            if cost > best[at]:
                continue
            looked += 1
            if goal and at != start and goal(at):
                return Route(self._trail(came, at), cost=cost)
            for way, to, extra, warps, building in self.steps_from(at):
                if building is not None:
                    if door and door(building):
                        return Route(self._trail(came, at), door=(building, way), cost=cost)
                    continue
                if to in avoid:
                    continue
                total = cost + extra
                if total < best.get(to, 1 << 30):
                    best[to] = total
                    came[to] = (at, Leg(way, to, warps))
                    heapq.heappush(queue, (total, len(came), to))
        return None

    def reach(self, start: Spot) -> list[Spot]:
        """Everywhere he could get to from `start`, the nearest first."""
        seen, queue = {start}, [start]
        for spot in queue:
            for step in self.steps_from(spot):
                if step.to is not None and step.to not in seen:
                    seen.add(step.to)
                    queue.append(step.to)
        return queue

    @staticmethod
    def _trail(came: dict[Spot, tuple[Spot, Leg]], at: Spot) -> list[Leg]:
        legs = []
        while at in came:
            at, leg = came[at]
            legs.append(leg)
        return legs[::-1]


class Swap(NamedTuple):
    """The step that gets him on or off what he rides: turn this way, and do whatever the game asks for."""
    way: Way


class Riding(Wayfinding):
    """Go where feet can't: with a boat, a horse, a scooter that waits where he left it."""

    name = "ride"

    swap_cost = 10                            # getting on or off, in ordinary steps
    _waits_at: Spot | None = None
    _mounts: dict[Spot, Way] = {}             # every spot he can get on from now, and the way to turn there

    @abstractmethod
    def aboard(self, spot: Spot) -> bool:
        """Is this a spot in the saddle?"""

    @abstractmethod
    def walks(self, spot: Spot) -> Iterable[Step]:
        """Every push that leads somewhere from here on foot."""

    @abstractmethod
    def rides(self, spot: Spot) -> Iterable[Step]:
        """Every push that leads somewhere from here in the saddle."""

    @abstractmethod
    def mounts(self, waits_at: Spot) -> dict[Spot, Way]:
        """Where to stand to get on it when it waits there, and which way to turn."""

    @abstractmethod
    def shores(self, spot: Spot) -> Iterable[tuple[Way, Spot]]:
        """The sides he can get off on here, and where each puts him."""

    @property
    def waits_at(self) -> Spot | None:
        """Where it was left, as a spot in the saddle. None: there is nothing to ride, or he is riding it."""
        return self._waits_at

    @waits_at.setter
    def waits_at(self, spot: Spot | None) -> None:
        if spot != self._waits_at:
            self._waits_at, self._mounts = spot, self.mounts(spot) if spot else {}

    def look_around(self, spot: Spot) -> Iterable[Step]:
        if not self.aboard(spot):
            return self.walks(spot)
        return [*self.rides(spot), *(Step(Swap(way), to, self.swap_cost) for way, to in self.shores(spot))]

    def steps_from(self, spot: Spot) -> tuple[Step, ...]:
        steps = super().steps_from(spot)
        if spot in self._mounts:
            steps += (Step(Swap(self._mounts[spot]), self._waits_at, self.swap_cost),)
        return steps
