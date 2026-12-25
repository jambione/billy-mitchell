"""Reading a map without gravity: about how long it takes from anywhere to somewhere for somebody who just walks.

It is to a world seen from above what `footing.py` is to one seen from the side: it tells a search (`leaping.py`) at once
which of a thousand moments is worth going on from. `crossing.py` works with either.

Places are numbers, so that the distances from a whole world fit into one table that can be sent to the copies.
"""
from __future__ import annotations

import heapq
from abc import ABC, abstractmethod
from array import array
from collections.abc import Iterable

from .footing import MARGIN, NEVER, SPARE


class Plane(ABC):
    """How the land lies. A game says how one gets to a place; everything else is worked out here."""

    size: int                              # places are numbers below this

    @abstractmethod
    def ways_to(self, place: int) -> Iterable[tuple[int, float]]:
        """The places from which he can get right here, and the frames that takes."""

    def distances(self, targets: Iterable[int], here: int | None = None, within: float = NEVER) -> Nearness:
        """Frames from everywhere to the nearest of these places. With `here`, only from where it is not much farther than
        from there; with `within`, only from where it is no farther than that."""
        far, ahead = array("f", [NEVER]) * self.size, array("l", [-1]) * self.size
        queue = []
        for place in targets:
            far[place] = 0.0
            queue.append((0.0, place))
        heapq.heapify(queue)
        enough = within
        while queue:
            frames, place = heapq.heappop(queue)
            if frames > enough:
                break
            if frames > far[place] + 0.01:                   # the table is less exact than the sum
                continue
            if place == here:
                enough = min(enough, frames * MARGIN + SPARE)
            for before, more in self.ways_to(place):
                if frames + more < far[before] - 0.01:
                    far[before], ahead[before] = frames + more, place
                    heapq.heappush(queue, (frames + more, before))
        return Nearness(far, ahead)


class Nearness:
    """How long it takes from anywhere to where he wants to go. A copy sent to another process knows that, but not the
    way itself."""

    def __init__(self, far: array, ahead: array | None = None) -> None:
        self._far, self._ahead = far, ahead

    def __getstate__(self) -> array:
        return self._far

    def __setstate__(self, state: array) -> None:
        self._far, self._ahead = state, None

    def get(self, place: int, level: int = 0) -> float | None:
        """None: not at all, or too far."""
        frames = self._far[place] if 0 <= place < len(self._far) else NEVER
        return None if frames == NEVER else frames

    def way(self, place: int, level: int = 0) -> list[tuple[int, int]]:
        """The places he comes through on the way from here, this one included. Nothing if only the distances are known."""
        way = []
        while self._ahead is not None and place >= 0 and self._far[place] != NEVER:
            way.append((place, 0))
            place = self._ahead[place]
        return way
