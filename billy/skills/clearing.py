"""Clearing a room: beating everybody in it, because a door stays shut until then or something only turns up afterwards.

It is like fighting one big enemy (`duelling.py`) who is in several places at once. What counts is how many hits the
whole room still takes and how far it is to the nearest who can be hit; whom to go for first, when to step back and who can be
left for later comes out of trying it on copies of the game. If the whole room is too much to work out at once, he does
it bit by bit: one fewer, and then he looks again.

Some can't be hurt and only have to be kept away from. Others come in when the first are gone. A game says so.
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from typing import Any, ClassVar, NamedTuple

from . import Stuck
from .duelling import Beaten
from .leaping import LIMIT, Aim, Leaping, Moment, Style

NOBODY_YET = 60.0              # frames to reckon with while nobody is to be seen and the room isn't clear yet
AT_ONCE = 4                    # the share of the tries that go into doing the whole room at once: one in so many


class Target(NamedTuple):
    """Somebody who has to be beaten."""
    whom: Hashable             # who, about where, and how: so that two moments can be told apart
    hits: float                # how many more he takes
    away: float                # about how many frames until he can be hit


@dataclass(frozen=True)
class Cleared(Aim):
    """Nobody left who counts. Or no more than so many `hits` left to do, for now."""
    hits: float = 0.0
    styles = (*Beaten.styles[:3], Style(daring=0.25), Beaten.styles[3], Style(daring=0.4), *Beaten.styles[4:])
    second_thoughts = 1.0
    a_moment = 4.0

    def judge(self, who: Clearing, began: Any) -> Callable[[Any], Moment | None]:
        def judge(now: Any) -> Moment | None:
            if (moment := who.so_far(began, now)) is None:
                return None
            if who.is_clear(now):
                return moment._replace(to_go=0.0)
            targets = list(who.targets(now))
            hits = sum(t.hits for t in targets) + who.to_come(now)
            alike = moment.alike, frozenset((t.whom, t.hits) for t in targets), hits
            rest = hits * who.a_hit
            if self.hits and hits <= self.hits:
                return Moment(alike, 0.0, moment.price, moment.about, rest)
            to_go = max(1.0, rest + min((t.away for t in targets), default=NOBODY_YET))
            return Moment(alike, to_go, moment.price, moment.about)
        return judge


class Clearing(Leaping):
    """Clear a room: beat everybody in it who has to be beaten."""

    name = "clear a room"
    a_hit: ClassVar[float] = 40.0          # about how many frames a hit takes him, with getting to the next one

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def targets(self, now: Any) -> Iterable[Target]:
        """Everybody here who has to be beaten and can be. Whoever can't be hurt isn't one: what they do to him shows in
        `so_far`, and where they are belongs in there too."""

    def to_come(self, now: Any) -> float:
        """How many hits those will take who aren't here yet, if the game knows."""
        return 0.0

    def is_clear(self, now: Any) -> bool:
        """Is it done? Some games say so themselves: a door opens, a counter runs out."""
        return not self.to_come(now) and not any(True for _ in self.targets(now))

    def get_ready(self, now: Any) -> None:
        """Before he thinks about it, and after every bit: take the right thing in hand, or wait until somebody can be
        hurt again."""

    # --- what Billy does with it -----------------------------------------------------------------------
    def hits_left(self, now: Any) -> float:
        return sum(t.hits for t in self.targets(now)) + self.to_come(now)

    def clear(self, what: str = "to clear the room", limit: int = LIMIT) -> Any:
        """Until nobody is left. Raises Stuck if he doesn't see how. What he has beaten by then stays beaten."""
        while not self.is_clear(now := self.look()):
            self.get_ready(now)
            left = self.hits_left(self.look())
            take = self.work_out(Cleared(), limit // AT_ONCE if left > 1 else limit)
            if take is None and left > 1:                    # too much at once
                take = self.work_out(Cleared(self._one_fewer(self.look(), left)), limit)
            if take is None:
                raise Stuck(f"he can't find a way {what}")
            self.do(take)
        return now

    def _one_fewer(self, now: Any, left: float) -> float:
        """The hits left once whoever takes the fewest is gone, or, if there is nobody else, once he is half beaten."""
        hits = [t.hits for t in self.targets(now)]
        return max(1.0, left // 2 if len(hits) == 1 else left - min(hits, default=1.0))
