"""Duelling: beating somebody big, who takes many hits and hits back.

There is no plan for it, only a way to tell how it stands: how much it still takes to beat them, and what it has cost him
so far. So he tries out moves on copies of the game, and goes on from the moments when it stands best.
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Any

from .leaping import LIMIT, Aim, Leaping, Moment, Style


@dataclass(frozen=True)
class Beaten(Aim):
    """Whoever it is, beaten. Or beaten so far that no more than `left` frames of it remain."""
    whom: Any
    left: float = 0.0
    # What counts is to keep at it: whoever is less greedy goes on dodging for ever. The careful ones take longer to see
    # how it can be done, but then it costs a fraction of what it costs the others (Ridley: 96 units of energy, not 216).
    # So it pays to wait for them.
    styles = (Style(16, 0, 0, 2), Style(20, 0, 0, 2), Style(12), Style(12, 0, 0, 2), Style(20), Style(12, 10, 0, 2),
              Style(16), Style(40, 0, 0, 3))
    second_thoughts = 1.0
    a_moment = 6.0

    def judge(self, who: Duelling, began: Any) -> Callable[[Any], Moment | None]:
        def judge(now: Any) -> Moment | None:
            if (moment := who.so_far(began, now)) is None:
                return None
            to_go, how = who.to_beat(now, self.whom)
            return Moment((moment.alike, how), max(0.0, to_go - self.left), moment.price, moment.about)
        return judge


class Duelling(Leaping):
    """Beat somebody big."""

    name = "beat somebody big"

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def to_beat(self, now: Any, whom: Any) -> tuple[float, Hashable]:
        """About how many frames it still takes to beat them, 0 once they are, and in what state they are: so that two
        moments can be told apart."""

    # --- what Billy does with it -----------------------------------------------------------------------
    def beat(self, whom: Any, what: str, limit: int = LIMIT) -> Any:
        """Raises Stuck if he doesn't see how."""
        return self.get_to(Beaten(whom), what, limit)
