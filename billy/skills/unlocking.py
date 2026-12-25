"""Finding the way through a building full of locked doors: which key to fetch first, and which door to spend it on.

With a map this can be worked out before the first step. A key opens one door for good and is gone, so what counts isn't only
where he is but what he has opened and what he has picked up on the way. He looks for the quickest order of doors and
finds, and never runs himself into a corner, because a plan that ends without a key for the last door is no plan.

It knows nothing of how a door is opened or a find is taken: a game says what each costs. After every step he looks at the
game again and plans anew, so it does no harm when something turned out otherwise.

A room that is cut in two, by water say, is two rooms to him: which doors he can get to depends on where he came in.
"""
from __future__ import annotations

import heapq
from abc import abstractmethod
from collections.abc import Callable, Hashable, Iterable, Mapping
from typing import NamedTuple

from . import Skill, Stuck

Room = Hashable
NEVER = float("inf")
LIMIT = 300_000                # moments he considers before he gives up


class Locked(Stuck):
    """There aren't enough keys in reach: he has to bring some."""


class Door(NamedTuple):
    """A way out of a room."""
    to: Room
    by: Hashable               # how he tells it from the others: "north", "the stairs"
    cost: float                # frames to get to it and through
    uses: str | None = None    # what is used up for opening it, once and for all: "key"; None: nothing
    both: bool = True          # is it open from the other side as well, once he has opened it?


class Find(NamedTuple):
    """Something to be picked up in a room that gets him through doors."""
    what: str
    count: int
    cost: float


class Move(NamedTuple):
    """One step of a plan: through a door, or (`door` None) take what is to be had here."""
    room: Room
    door: Door | None


class Unlocking(Skill):
    """Find the way through locked doors, and fetch the keys for them in the right order."""

    name = "find the keys"

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def doors_of(self, room: Room) -> Iterable[Door]:
        """The ways out, as things are now: a door that he has opened before uses nothing any more."""

    @abstractmethod
    def find_in(self, room: Room) -> Find | None:
        """What is still to be had there that opens doors."""

    # --- what Billy does with it -----------------------------------------------------------------------
    def plan(self, start: Room, there: Callable[[Room], bool], has: Mapping[str, int], most: Mapping[str, int] = {},
             ) -> list[Move]:
        """The quickest way to a room that is `there`, with all the finds he needs for it. `most`: how many of a thing he
        can carry. Raises Locked if there is none."""
        doors, ahead = self._if_all_were_open(start, there)
        finds = {}
        first = start, frozenset(), frozenset()              # where he is, what he has opened and what he has taken
        stock = {first: dict(has)}
        best, came, queue, n = {first: 0.0}, {}, [(ahead.get(start, NEVER), 0.0, 0, first)], 0
        while queue and n < LIMIT:
            _, cost, _, at = heapq.heappop(queue)
            if cost > best[at]:
                continue
            room, opened, taken = at
            if there(room):
                return self._trail(came, at)
            if room not in finds:
                finds[room] = self.find_in(room)
            steps = []
            if (find := finds[room]) is not None and room not in taken:
                had = stock[at].get(find.what, 0)
                left = min(had + find.count, most.get(find.what, 1 << 30))
                if left > had:
                    steps.append((Move(room, None), (room, opened, taken | {room}), find.cost, {**stock[at], find.what: left}))
            for door in doors[room]:
                lock = _lock(room, door)
                if door.uses is None or lock in opened:
                    steps.append((Move(room, door), (door.to, opened, taken), door.cost, stock[at]))
                elif stock[at].get(door.uses, 0) > 0:
                    steps.append((Move(room, door), (door.to, opened | {lock}, taken), door.cost,
                                  {**stock[at], door.uses: stock[at][door.uses] - 1}))
            for move, then, more, left in steps:
                if then[0] in ahead and cost + more < best.get(then, NEVER):
                    best[then], came[then], stock[then] = cost + more, (at, move), left
                    n += 1
                    heapq.heappush(queue, (cost + more + ahead[then[0]], cost + more, n, then))
        raise Locked("there is no way there with the keys that are to be had")

    def _if_all_were_open(self, start: Room, there: Callable[[Room], bool],
                          ) -> tuple[dict[Room, tuple[Door, ...]], dict[Room, float]]:
        """The doors of every room, and how far it would be from each if none of them were locked. It is never less than
        that, so he can look first where it is nearest."""
        doors, rooms, back = {}, [start], {}
        for room in rooms:
            if room in doors:
                continue
            doors[room] = tuple(self.doors_of(room))
            for door in doors[room]:
                back.setdefault(door.to, []).append((room, door.cost))
                rooms.append(door.to)
        left = {room: 0.0 for room in doors if there(room)}
        queue = [(0.0, n, room) for n, room in enumerate(left)]
        n = len(queue)
        while queue:
            far, _, room = heapq.heappop(queue)
            if far > left[room]:
                continue
            for before, cost in back.get(room, ()):
                if far + cost < left.get(before, NEVER):
                    left[before], n = far + cost, n + 1
                    heapq.heappush(queue, (far + cost, n, before))
        return doors, left

    @staticmethod
    def _trail(came: dict, at: tuple) -> list[Move]:
        moves = []
        while at in came:
            at, move = came[at]
            moves.append(move)
        return moves[::-1]


def _lock(room: Room, door: Door) -> Hashable:
    return frozenset((room, door.to)) if door.both else (room, door.to)
