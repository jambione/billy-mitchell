"""Crossing the land: getting somewhere far off, by a map that knows gravity and a search that knows the rest.

`footing.py` says about how long it takes from anywhere to where he wants to go, and `leaping.py` finds out on copies of
the game how to get there with everything that moves in between. This puts the two together. A long way he goes a leg at
a time: what lies far ahead needn't be worked out yet, and all of it at once can be too much. And he remembers the way
(`ways.py`), so that it gets shorter from one time to the next.
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any, ClassVar

from . import Stuck
from .footing import Distances, Footing, Place
from .leaping import LIMIT, Aim, Leaping, Moment
from .rehearsing import Take
from .ways import ByHeart, Step, Ways


@dataclass(frozen=True)
class Toward(Aim):
    """To some places that he has the distances to."""
    far: Distances
    there: Callable[[Any], bool]           # has he arrived?
    hints: Any = None                      # what his moves should know about the way: see `Crossing.hints`
    until: float = 0.0                     # this near will do for now, in frames, if it is a good place to pause
    known: ByHeart = ByHeart()

    def judge(self, who: Crossing, began: Any) -> Callable[[Any], Moment | None]:
        def judge(now: Any) -> Moment | None:
            if (moment := who.so_far(began, now)) is None:
                return None
            if self.there(now):
                return moment._replace(to_go=0.0)
            if (to_go := who.frames_to(self.far, now)) is None:
                return None
            if 0 < to_go <= self.until and who.can_pause(now):
                return moment._replace(to_go=0.0, rest=to_go)
            return moment._replace(to_go=max(1.0, to_go - self.until), rest=self.until)
        return judge

    def halfway(self, who: Crossing, now: Any) -> bool:
        return who.can_pause(now)

    def beyond(self) -> Toward:
        return replace(self, until=0.0)


class Crossing(Leaping):
    """Get to any place on a map of a world with gravity, past whatever moves on the way."""

    name = "cross the land"
    a_leg: ClassVar[float] = 2000.0        # frames of the way that he works out at a time
    ways: Ways | None = None               # what he remembers of where he has been. None: nothing

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def terrain(self, now: Any) -> Footing:
        """The map of where he is, for somebody who can do what he can. Better the same one as last time if nothing has
        changed: it remembers what it has worked out."""

    @abstractmethod
    def spots(self, now: Any) -> Iterable[tuple[Place, int, float]]:
        """Where he is on it, how much of a jump he has left, and 0. Then the places right beside that, in case he is on
        an edge, with the frames it takes to get there."""

    def hints(self, far: Distances, now: Any) -> Any:
        """Something about the way ahead that his moves should know: where it takes a trick, say."""
        return None

    def can_pause(self, now: Any) -> bool:
        """Is this a good place to stop and think?"""
        return True

    # --- what Billy does with it -----------------------------------------------------------------------
    def frames_to(self, far: Distances, now: Any) -> float | None:
        """How far it still is. None: farther than he has looked, or there is no way."""
        for place, level, aside in self.spots(now):
            if (frames := far.get(place, level)) is not None:
                return frames + aside
        return None

    def far_from(self, places: Iterable[Place], now: Any) -> Distances:
        """How far it is to the nearest of these places, from here and from wherever he may get to on the way."""
        return self.terrain(now).distances(places, next(iter(self.spots(now)))[0])

    def toward(self, far: Distances, there: Callable[[Any], bool], now: Any, until: float = 0.0,
               known: ByHeart = ByHeart()) -> Toward:
        return Toward(far, there, self.hints(far, now), until, known)

    def next_leg(self, far: Distances, there: Callable[[Any], bool], what: str, limit: int = LIMIT,
                 known: ByHeart = ByHeart()) -> Take:
        """Go there, or, if it is far or hard to get to, part of the way. Raises Stuck if he can't get any nearer."""
        now = self.look()
        to_go = self.frames_to(far, now) or 0.0
        aim = self.toward(far, there, now, to_go - self.a_leg if to_go > 1.5 * self.a_leg else 0.0, known)
        for tries in (limit // 3, limit):                    # mostly he sees soon how far he can get
            if (take := self.work_out(aim, tries)) is not None:
                self.do(take)
                return take
        raise Stuck(f"he can't find a way {what}")

    def cross_to(self, places: Iterable[Place], there: Callable[[Any], bool], what: str, limit: int = LIMIT,
                 goal: str = "") -> Any:
        """Go to the nearest of these places. Raises Stuck if there is no way, or none he can find. If the `goal` has a
        name, he remembers the way."""
        far, known, legs = self.far_from(places, now := self.look()), self.known(goal), []
        while not there(now):
            if self.frames_to(far, now) is None:
                raise Stuck(f"there is no way {what} on the map")
            legs.append(self.next_leg(far, there, what, limit, known).steps)
            now = self.look()
        self.remember(goal, legs)
        return now

    def known(self, goal: str) -> ByHeart:
        """What he remembers about getting there."""
        return self.ways.to(goal) if self.ways and goal else ByHeart()

    def remember(self, goal: str, legs: list[tuple[Step, ...]]) -> None:
        """He has got there, by these legs."""
        if self.ways and goal:
            self.ways.learn(goal, legs)
