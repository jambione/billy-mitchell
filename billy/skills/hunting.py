"""Hunting: beating what he meets for what it leaves behind, until he has what he needs.

Whether something is left behind, and what, is often a matter of the very moment it is beaten. On copies of the game he
can try the moments one after the other. So he goes after one find at a time: works out how to get it, gets it, and
looks again what he is still short of. What he loses on the way he will have to make up for, so it counts as time.
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from typing import Any, ClassVar, NamedTuple

from .leaping import Aim, Leaping, Moment, Style

LIMIT = 8_000                  # tries for one find before he gives up
NOBODY = 600.0                 # frames to reckon with while nobody is there
IN_VAIN = 3                    # finds in a row that don't make up for what they cost before he gives up
THRIFT = 200.0                 # frames that a find may cost more than it is worth


class Chance(NamedTuple):
    """Somebody to beat, or something to pick up."""
    frames: float              # about how many until he has got something out of it; more for somebody to beat than for
    #                            what he then leaves behind, or he would never get around to beating him
    worth: float               # what he will be less short of then
    whom: Hashable             # who or what it is, and in what state: so that two moments can be told apart


@dataclass(frozen=True)
class Prey(Aim):
    """The next find of something he wants. A good one may be worth waiting for."""
    wanted: Any
    styles = Style(1.5), Style(1.5, 2), Style(1.5, 0, 2), Style(2), Style(1.2), Style(2, 2, 2), Style(3, 2), Style(1)
    sure = 0.0

    def judge(self, who: Hunting, began: Any) -> Callable[[Any], Moment | None]:
        wanted, best, short = self.wanted, who.best_find, who.short(began, self.wanted)

        def judge(now: Any) -> Moment | None:
            if (moment := who.so_far(began, now)) is None:
                return None
            lost = who.short(now, wanted) - short             # below 0: he has gained
            if who.has_found(now, wanted):
                return moment._replace(to_go=0.0, price=moment.price + max(0.0, best + lost))
            chance = min(who.chances(now, wanted), key=lambda c: c.frames - c.worth, default=Chance(NOBODY, 0.0, None))
            return Moment((moment.alike, chance.whom), max(1.0, chance.frames + best - chance.worth),
                          moment.price + max(0.0, lost), moment.about)
        return judge


class Hunting(Leaping):
    """Fill up on what they leave behind."""

    name = "hunt for supplies"
    best_find: ClassVar[float]     # what the best there is to find is worth, in the frames that `short` speaks of

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def short(self, now: Any, wanted: Any) -> float:
        """What he is short of, in the frames it takes to come by it, about. 0: he has enough."""

    @abstractmethod
    def chances(self, now: Any, wanted: Any) -> Iterable[Chance]:
        """Where he could get something he is short of."""

    @abstractmethod
    def has_found(self, now: Any, wanted: Any) -> bool:
        """Did his last move get him something he was short of?"""

    # --- what Billy does with it -----------------------------------------------------------------------
    def hunt(self, wanted: Any, limit: int = LIMIT, thrift: float = THRIFT) -> bool:
        """Until he has what he wants. False if he can't find any more of it here, or not at a good price."""
        least, in_vain = float("inf"), 0
        while (short := self.short(self.look(), wanted)) > 0:
            in_vain = 0 if short < least else in_vain + 1
            least = min(least, short)
            if in_vain > IN_VAIN or (take := self.work_out(Prey(wanted), limit, self.best_find + thrift)) is None:
                return False
            self.do(take)
        return True
