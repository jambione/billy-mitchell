"""Reading the ground: about how long it takes from anywhere to somewhere for somebody who runs, jumps and falls.

The world is cut into tiles, and he is wherever his feet are. From the ground he can rise a number of tiles, straight
up or to the side; how many he has left is part of where he is, and once there are none he comes down. So a ledge that
is too high counts as too high, and the top of a jump is worth no more than the place he will come down on.

It is an estimate. It knows nothing of enemies, of speed or of how exactly he bumps into things. But it tells a search
(`leaping.py`) at once which of a thousand moments is worth going on from, and that is most of the work.
"""
from __future__ import annotations

import heapq
from abc import ABC, abstractmethod
from array import array
from collections.abc import Hashable, Iterable
from typing import NamedTuple

Place = Hashable
ROLLED = 0                                 # he is rolled up: he fits through low gaps, and can't jump
FALLING = 1                                # from here on: how many tiles he can still rise, plus one

MARGIN, SPARE = 1.35, 400.0                # how much farther than from where he is it is worth knowing the way
NEVER, LOST = float("inf"), 1 << 40        # frames to where there is no way, and the number of a place that isn't on the map


class Lie(NamedTuple):
    """One place: what is under it, and what it takes to be there."""
    floor: float | None                    # frames until something carries him there: 0: the ground does, None: never
    standing: float | None                 # frames it takes to make room for him there (0: nothing), None: impossible
    rolled: float | None                   # the same for him rolled up
    dropping: float | None                 # the same if he comes from above
    before: tuple[tuple[tuple[Place, float], ...], ...]     # where he can have been if he came here going right, left,
    #                                                         up or down, and what that takes besides (a door)


class Footing(ABC):
    """How the ground lies. A game says what there is at a place; everything else is worked out here."""

    rise = 10                              # tiles he can jump up
    running, rising, falling = 5.3, 4.0, 2.6          # frames for a tile
    taking_off, rolling_up = 4.0, 12.0
    can_roll = False
    can_unroll_in_the_air = False          # ... and jump from there?
    throw, thrown_up = 0, 60.0             # tiles that something (a bomb, say) can throw him up while he is rolled up, and
    #                                        the frames that takes

    def __init__(self) -> None:
        self._numbers: dict[Place, int] = {}
        self._lies: list[Lie | None] = []
        self._places: list[Place] = []
        self._near: dict[int, tuple[tuple[int, float], ...]] = {}

    @abstractmethod
    def lie(self, place: Place) -> Lie | None:
        """How it is there; None: nobody can ever be there."""

    # --- what is worked out from that ------------------------------------------------------------------
    @property
    def jumping(self) -> int:
        """The most he can have: standing on something, with a whole jump before him."""
        return FALLING + self.rise

    def _number(self, place: Place) -> int:
        n = self._numbers.get(place)
        if n is None:
            n = self._numbers[place] = len(self._places)
            self._places.append(place)
            self._lies.append(self.lie(place))
        return n

    def distances(self, targets: Iterable[Place], here: Place | None = None, within: float = float("inf"),
                  ) -> Distances:
        """Frames from everywhere to the nearest of these places. With `here`, only from where it is not much farther
        than from there; with `within`, only from where it is no farther than that."""
        top = self.jumping
        levels, far, ahead = top + 1, {}, {}
        queue: list[tuple[float, int]] = []

        def reach(node: int, frames: float, then: int | None = None) -> None:
            if frames < far.get(node, 1e9):
                far[node], ahead[node] = frames, then
                heapq.heappush(queue, (frames, node))
        for place in targets:
            n = self._number(place)
            if (lie := self._lies[n]) is None:
                continue
            for level in range(levels):
                if (lie.rolled if level == ROLLED else lie.standing) is not None:
                    reach(n * levels + level, 0.0)
        start = None if here is None else self._number(here)
        enough = within
        while queue:
            frames, node = heapq.heappop(queue)
            if frames > far[node]:
                continue
            if frames > enough:
                break
            n, level = divmod(node, levels)
            if n == start:
                enough = min(enough, frames * MARGIN + SPARE)
            for before, more in self._from_where(n, level, top):
                reach(before[0] * levels + before[1], frames + more, node)
        return Distances(self, far, ahead)

    def _from_where(self, n: int, level: int, top: int) -> Iterable[tuple[tuple[int, int], float]]:
        """The moments that can come just before this one, and how long it takes from there."""
        lies, lie, rolled = self._lies, self._lies[n], level == ROLLED
        sides = [*self._beside(n, 0, rolled), *self._beside(n, 1, rolled)]
        if level in (ROLLED, FALLING) and lie.dropping is not None:             # he came down here
            for above, more in self._beside(n, 3, rolled):
                yield (above, level), self.falling + more + lie.dropping
                for corner, extra in (*self._beside(above, 0, rolled), *self._beside(above, 1, rolled)):
                    yield (corner, level), self.running + more + extra + lie.dropping
        if rolled:
            for side, more in sides:
                if lies[side].floor == 0:
                    yield (side, ROLLED), self.running + more + lie.rolled
            if lie.floor == 0 and self.can_roll and lie.standing is not None:
                yield (n, top), self.rolling_up
            for at, more in ((n, 0.0), *sides) if self.throw else ():
                for _ in range(self.throw):                  # he was thrown up here from the ground, or right beside it
                    if (below := next(iter(self._beside(at, 2, True)), None)) is None:
                        break
                    at = below[0]
                    if lies[at].floor == 0:
                        yield (at, ROLLED), self.thrown_up + more
                        break
            return
        room = lie.standing
        if level == top:
            if lie.floor is not None:                        # otherwise nobody has a whole jump before him there
                yield (n, FALLING), 1.0 + lie.floor          # he has just landed
                for side, more in sides:                     # he walked here, or caught the ledge in the air
                    yield ((side, FALLING if lies[side].floor is None else top),
                           self.running + more + room + lie.floor)
                if lie.floor == 0 and self.can_roll and lie.rolled is not None:
                    yield (n, ROLLED), self.rolling_up
            return
        if level == FALLING:                                 # he stepped over the edge
            for side, more in sides:
                if lies[side].floor is not None:
                    yield (side, top), self.running + more + room
        higher = level + 1
        if higher == top and self.can_unroll_in_the_air and lie.floor is None and lie.rolled is not None:
            yield (n, ROLLED), self.rolling_up + self.taking_off
        if higher < top:
            yield (n, higher), 0.0                           # he needn't rise as far as he could
        else:
            room += self.taking_off
        for side, more in sides:                             # sideways in the air costs some of the jump, too
            if higher < top or lies[side].floor is not None:
                yield (side, higher), self.running + more + room
        for below, more in self._beside(n, 2, False):        # he is on his way up
            if higher < top or lies[below].floor is not None:
                yield (below, higher), self.rising + more + room
            for corner, extra in (*self._beside(below, 0, False), *self._beside(below, 1, False)):
                if higher < top or lies[corner].floor is not None:
                    yield (corner, higher), self.running + more + extra + room

    def _beside(self, n: int, way: int, rolled: bool) -> tuple[tuple[int, float], ...]:
        """The places he can have come from if he came this way: those with room for him."""
        key = n << 3 | way << 1 | rolled
        if (known := self._near.get(key)) is None:
            found = [(self._number(place), more) for place, more in self._lies[n].before[way]]
            known = self._near[key] = tuple(
                (m, more) for m, more in found if (lie := self._lies[m]) is not None
                and (lie.rolled if rolled else lie.standing) is not None)
        return known


class Distances:
    """How long it takes from anywhere to where he wants to go. A copy sent to another process knows that, but not the
    way itself."""

    def __init__(self, footing: Footing, far: dict[int, float], ahead: dict[int, int | None]) -> None:
        self._levels, self._numbers, self._places, self._ahead = footing.jumping + 1, footing._numbers, footing._places, ahead
        self._far = table = array("f", [NEVER]) * (len(self._places) * self._levels)
        for node, frames in far.items():
            table[node] = frames
        for first in {node - node % self._levels for node in far}:
            best = NEVER                                     # with more of a jump left he can do all he can with less
            for node in range(first + FALLING, first + self._levels):
                if table[node] == NEVER:
                    table[node] = best
                best = table[node]

    def __getstate__(self) -> tuple:
        rows = len(self._far) // self._levels
        return self._levels, dict(zip(self._places[:rows], range(rows))), self._far

    def __setstate__(self, state: tuple) -> None:
        self._levels, self._numbers, self._far = state

    def get(self, place: Place, level: int) -> float | None:
        """... from this place, rolled up (ROLLED) or with so much of a jump left. None: not at all, or too far."""
        node = self._numbers.get(place, LOST) * self._levels + min(level, self._levels - 1)
        return frames if node < len(self._far) and (frames := self._far[node]) != NEVER else None

    def way(self, place: Place, level: int) -> list[tuple[Place, int]]:
        """The places he comes through on the way from here and how much of a jump he has left there, as far as the
        ground is all there is to it."""
        first = self._numbers.get(place, LOST) * self._levels
        lower = [ROLLED] if level == ROLLED else range(min(level, self._levels - 1), ROLLED, -1)
        node, way = next((first + n for n in lower if first + n in self._ahead), None), []
        while node is not None:
            n, level = divmod(node, self._levels)
            way.append((self._places[n], level))
            node = self._ahead[node]
        return way
