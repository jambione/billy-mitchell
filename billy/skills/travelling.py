"""Getting somewhere, whatever comes up on the way."""
from __future__ import annotations

from abc import abstractmethod
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from . import Skill, Stuck
from .wayfinding import Route, Spot, Way, Wayfinding

# How a walk ended, and what may be going on when one is about to start.
ARRIVED, FIGHT, SCENE, BLOCKED, ELSEWHERE = "arrived", "fight", "scene", "blocked", "elsewhere"

PATIENCE = 3                   # how often he runs into somebody before he has a word with them


class Travelling(Skill):
    """Get somewhere, or to somebody who keeps moving, through whatever comes up: fights, talk, someone standing in
    the road, a locked door."""

    name = "travel"
    world: Wayfinding

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def spot(self) -> Spot:
        """Where he stands."""

    @abstractmethod
    def busy(self) -> str | None:
        """FIGHT or SCENE while one is going on; None when he is free to walk."""

    @abstractmethod
    def walk(self, route: Route) -> str:
        """Walk it, and say how that ended: ARRIVED, FIGHT, SCENE, BLOCKED or ELSEWHERE."""

    @abstractmethod
    def fight(self) -> None:
        """Deal with the fight that has begun."""

    @abstractmethod
    def read_on(self) -> None:
        """Get through whatever is being said or shown."""

    @abstractmethod
    def linger(self) -> None:
        """Let a moment pass, for someone to get out of the road."""

    # A game without crowds, locked doors or anything to ride has nothing to add here.
    def crowd(self) -> set[Spot]:
        """Spots other people stand on right now."""
        return set()

    def shut(self) -> set[Spot]:
        """Doors that are still locked."""
        return set()

    def open_up(self, gate: Spot) -> None:
        """Open a locked door he is standing in front of."""
        raise Stuck(f"the door at {gate} is locked")

    def survey(self) -> None:
        """Tell the world what has changed: where he left the boat, whether the ferry goes and he has the fare. Asked
        before every plan."""

    def face(self, way: Way) -> None:
        """Turn to something he is standing next to, where that matters."""

    def speak_to(self, ahead: Spot) -> None:
        """Have a word with whoever stands there and won't get out of the way."""

    # --- what Billy does with it -----------------------------------------------------------------------
    def way(self, goal: Callable[[Spot], bool] | None = None, door: Callable[[Any], bool] | None = None,
            avoid: Iterable[Spot] = ()) -> Route | None:
        """The cheapest way from where he stands, as things are now."""
        self.survey()
        return self.world.route(self.spot(), goal, door, avoid)

    def approach(self, beside: Callable[[], Mapping[Spot, Way]], what: str, tries: int = 12) -> None:
        """Get next to something and turn to it, even if it doesn't hold still. `beside` says where to stand for it
        as things are now, and which way to turn there."""
        for _ in range(tries):
            spots = beside()
            self.go(goal=lambda s: s in spots, what=what)
            here, spots = self.spot(), beside()
            if self.busy() is None and here in spots:
                self.face(spots[here])
                if self.busy() is None:
                    return
        raise Stuck(f"couldn't get next to {what}")

    def go(self, goal: Callable[[Spot], bool] | None = None, door: Callable[[Any], bool] | None = None,
           what: str = "there", tries: int = 300) -> None:
        """Get to a spot `goal` accepts, or into a building `door` accepts."""
        taken: dict[Spot, int] = {}                # spots that turned out to be in use, and until which try
        bumps: Counter[Spot] = Counter()           # and how often
        for turn in range(tries):
            trouble = self.busy()
            if trouble is not None:
                self._deal_with(trouble)
                continue
            if goal and goal(self.spot()):
                return
            route, gate = self._plan(goal, door, {s for s, until in taken.items() if until > turn}, what)
            how = self.walk(route)
            if how == ARRIVED and gate is not None:
                self.open_up(gate)
            elif how == ARRIVED:
                return
            elif how in (FIGHT, SCENE):
                self._deal_with(how)
            elif how == BLOCKED:
                ahead = self._next_on(route, self.spot())
                if ahead is not None:
                    taken[ahead] = turn + 4 + len(taken)
                    bumps[ahead] += 1
                    if bumps[ahead] == PATIENCE:
                        self.speak_to(ahead)
                self.linger()
        raise Stuck(f"never got to {what}")

    def see_through(self) -> None:
        """Whatever has begun, a talk or a fight or both: carry on until he is free to walk."""
        while (trouble := self.busy()) is not None:
            self._deal_with(trouble)

    def _deal_with(self, trouble: str) -> None:
        self.fight() if trouble == FIGHT else self.read_on()

    def _plan(self, goal, door, taken: set[Spot], what: str) -> tuple[Route, Spot | None]:
        """A way there; if a locked door is in every way, the way up to that door, and which one it is."""
        shut, crowd = self.shut(), self.crowd()
        in_the_road = (taken | crowd, taken, set())             # better round them, but they may be gone by then
        for doors in (shut, set()):
            for others in in_the_road:
                route = self.way(goal, door, avoid=others | doors)
                if route:
                    at = next((i for i, leg in enumerate(route.legs) if leg.spot in shut), None)
                    return (route, None) if at is None else (Route(route.legs[:at]), route.legs[at].spot)
        raise Stuck(f"there is no way to {what} from {self.spot()}")

    @staticmethod
    def _next_on(route: Route, here: Spot) -> Spot | None:
        """The spot he was about to step on when something stopped him at `here`."""
        spots = [leg.spot for leg in route.legs]
        i = spots.index(here) + 1 if here in spots else 0
        return spots[i] if i < len(spots) else None
