"""Running and jumping: getting somewhere in a world with gravity, where a wrong step can't be taken back.

No map says whether a jump will do. That depends on speed, on timing and on who is in the way. So he tries it on a copy
of the game, a few frames of buttons at a time, always going on from the moment that looks best so far, and then does
what got him there. Two moments that are as good as the same count as one, so he never works the same thing out twice,
and what he sees of the way ahead tells him what to try first.

What looks best is a matter of style, and no style is best everywhere: one that heads straight for the goal gets lost
where another one takes the detour at once. So several copies look at the same time, each in a style of its own. In a fight
that lasts, where every blow scatters what he has worked out, it can be best not to think ahead at all: to have a go, a
thousand times, and keep the one that went best.

A way he has gone before he knows by heart (`ways.py`), and that is what he tries first. Once he has got a way, that one
is what he measures everything against: moves that bring him as near as he was then, only sooner, come first.
"""
from __future__ import annotations

import heapq
import random
from abc import ABC, abstractmethod
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Hashable, Iterable
from typing import Any, ClassVar, NamedTuple

from . import Stuck
from .rehearsing import Presses, Rehearsing, Take
from .ways import ByHeart, Step

LIMIT = 60_000                 # tries before he gives up
FOREVER = float("inf")
A_STEP = 150.0                 # frames nearer to where he wants to go that are worth going there for ...
HALFWAY = 1e9                  # ... and what that counts for: less than anything that gets him there
LOST = 3                       # moves that he goes on with a way he knows by heart without standing as he did then
UNSURE = 200.0                 # frames that a way has to look quicker by if he hasn't seen it through to the end
A_GO = 600                     # moves after which one who just has a go begins again
BEHIND = 200.0                 # frames: whoever is that much later than on the best way so far won't be quicker ...
WHIM = 24.0                    # ... and how much sooner something has to look for it to be tried first for certain


class Moment(NamedTuple):
    """What counts about where he is in the middle of it."""
    alike: Hashable            # two moments with the same here are as good as the same
    to_go: float = 0.0         # about how many frames it takes from here if nothing gets in the way; 0: he is there
    price: float = 0.0         # what it has cost him so far besides time, in frames: health, say
    about: Hashable = None     # roughly where he is
    rest: float = 0.0          # if he only wants to get part of the way now: what will still be to go then, in frames


class Style(NamedTuple):
    """How he picks what to try next."""
    greed: float = 3.0         # how much the way ahead counts against the time spent: more finds something sooner,
    #                            1 finds the quickest way
    straight: int = 0          # every so many tries he takes whatever is closest to the goal, however long it took to
    #                            get there (0: never)
    bored: float = 0.0         # frames by which a place loses its appeal every time he has been about there
    care: float = 1.0          # how much more than its price it counts for him what it costs him besides time
    daring: float = 0.0        # he doesn't think ahead at all but has a go, again and again: always the move that looks
    #                            best (so the game has to `foresee`), except for this share of them, which are whatever
    #                            comes to his mind


# From trying two dozen of them on nine stretches of Metroid: the careful ones get there unhurt nearly everywhere, and
# where they get lost, heading straight for it every so often helps.
STYLES = (Style(5, 0, 5, 2), Style(5, 2, 5, 2), Style(4, 0, 2, 2), Style(3, 0, 0, 2), Style(8, 0, 5, 2), Style(5, 3, 0, 2),
          Style(5, 0, 0, 3), Style(3, 0, 5, 2))


class Aim(ABC):
    """Where he wants to get to. The copies get to know it, so there can't be functions in it that were made on the spot."""
    styles: ClassVar[tuple[Style, ...]] = STYLES
    sure: ClassVar[float] = 1.0            # how much of what he reckons there is to go he will need in any case
    second_thoughts: ClassVar[float] = 0.5     # once he has found a way: how many more tries he makes for a better one, as
    #                                        a share of those so far. The copies wait for each other about as long ...
    a_moment: ClassVar[float] = 2.0        # ... but this many seconds at least
    known: ByHeart = ByHeart()             # what he remembers of ways that lead there

    @abstractmethod
    def judge(self, who: Any, began: Any) -> Callable[[Any], Moment | None]:
        """What says of every moment how he stands, having begun from there. It says None if there is no going on."""

    def halfway(self, who: Any, now: Any) -> bool:
        """Would he rather stop here than not get anywhere, if he doesn't find the whole way?"""
        return False

    def beyond(self) -> Aim:
        """If this is only part of the way: all of it."""
        return self


class _Point(NamedTuple):
    """A moment he got to, and how."""
    now: Any
    state: bytes
    frames: int
    pressed: Presses
    before: _Point | None
    move: Any = None           # the one that brought him here ...
    price: float = 0.0         # ... and what it has cost him up to here, besides time
    to_go: float = 0.0
    ideas: list[tuple] = []    # what he could do from here: the number of the idea, the move, how it would leave him

    @property
    def cost(self) -> float:
        return self.frames + self.price

    def way(self) -> list[_Point]:
        """All of the way here."""
        points: list[_Point] = [self]
        while points[-1].before is not None:
            points.append(points[-1].before)
        return points[::-1]

    def take(self, cost: float, stance: Callable[[Any], Hashable]) -> Take:
        points = self.way()
        return Take(cost, self.now, self.state, [press for point in points for press in point.pressed], tuple(
            Step(stance(a.now), b.move, self.cost - a.cost, stance(b.now)) for a, b in zip(points, points[1:])))


class _Pace:
    """How soon he was how near on the best way so far."""

    def __init__(self, way: list[_Point]) -> None:
        self.costs, self.to_go = [point.cost for point in way], [point.to_go for point in way]

    def lead(self, cost: float, to_go: float) -> float:
        """How many frames sooner he is here than he was that near then. Below 0: later, and by how much, up to BEHIND."""
        i, last = bisect_left(self.costs, cost - BEHIND), len(self.costs) - 1
        while i < last and self.to_go[i] > to_go:
            i += 1
        return self.costs[min(i, last)] - cost


class _Ideas:
    """What he could do next: moves from points he got to, by how promising they are, by how close they bring him, and once
    he has found a way, by how far ahead of that they would be."""

    def __init__(self, style: Style) -> None:
        self.style, self.added, self.turn = style, 0, 0
        self.pace: _Pace | None = None
        self.tried: set[int] = set()
        self.promising: list[tuple] = []
        self.closest: list[tuple] = []
        self.quicker: list[tuple] = []

    def add(self, point: _Point, move: Any, price: float, to_go: float, bored: float = 0.0) -> None:
        self.added += 1                                      # among equals the latest goes first
        spent = point.frames + self.style.care * price + bored
        heapq.heappush(self.promising, (spent + self.style.greed * to_go, -self.added, point, move))
        if self.style.straight:
            heapq.heappush(self.closest, (to_go, -self.added, point, move))
        idea = -self.added, move, price, to_go
        point.ideas.append(idea)
        if self.pace:
            self._compare(point, *idea)

    def found(self, way: list[_Point]) -> None:
        """A way there. What could be quicker?"""
        self.pace, self.quicker = _Pace(way), []
        for point in way:
            for idea in point.ideas:
                if idea[0] not in self.tried:
                    self._compare(point, *idea)

    def _compare(self, point: _Point, which: int, move: Any, price: float, to_go: float) -> None:
        lead = self.pace.lead(point.frames + price, to_go)
        if lead > -BEHIND:                                   # they all have the same way to compare with, so there is
            heapq.heappush(self.quicker, (random.uniform(0, WHIM) - lead, which, point, move))       # some whim in it

    def best(self) -> tuple[_Point, Any] | None:
        self.turn += 1
        queue = self.promising
        if self.quicker and self.turn % 4:
            queue = self.quicker
        elif self.style.straight and self.turn % self.style.straight == 0:
            queue = self.closest
        while queue:
            _, which, point, move = heapq.heappop(queue)
            if which not in self.tried:
                self.tried.add(which)
                return point, move
        return None


class _Memory:
    """The moves he knows by heart, for wherever he gets to. They come before all other ideas, as long as they promise
    something."""

    def __init__(self, known: ByHeart) -> None:
        self.known, self.moves, self.added = known, [], 0
        self.soonest: dict[tuple, float] = {}                # when he has made which of them

    def recall(self, at: _Point, stance: Hashable, step: Step | None = None, lost: int = 0) -> None:
        """What did he do then? He may have got here by a `step` he knows and not stand quite as he did after it: for a
        few moves that makes no difference."""
        if steps := self.known.after(stance):
            lost = 0
        elif step and lost < LOST:
            steps, lost = self.known.after(step.then)[:1], lost + 1
        for known in steps:
            if at.cost < self.soonest.get((known.stance, known.move), FOREVER):
                self.soonest[known.stance, known.move] = at.cost
                self.added -= 1
                heapq.heappush(self.moves, (at.cost + known.left, self.added, at, known, lost))

    def best(self, at_most: float) -> tuple[_Point, Step, int] | None:
        """The one that promises the least, if that is less than what he can do it for already."""
        return heapq.heappop(self.moves)[2:] if self.moves and self.moves[0][0] < at_most else None


class Leaping(Rehearsing):
    """Get somewhere by running and jumping, working the way out on copies of the game first."""

    name = "run and jump"
    aim: Aim | None = None     # what he is after while he looks for a way

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def look(self) -> Any:
        """Where he is, how he moves and what shape he is in: as little as will do, the copies send it back."""

    @abstractmethod
    def moves(self, now: Any, last: Any) -> Iterable[Any]:
        """What he could do next, having just done `last` (None: nothing yet)."""

    @abstractmethod
    def move(self, which: Any, now: Any) -> Any:
        """Do one of them, standing as `now` says: a few frames of buttons, and wait out whatever follows by itself.
        How he stands then."""

    @abstractmethod
    def so_far(self, began: Any, now: Any) -> Moment | None:
        """How he stands: what counts about this moment, and what it has cost him since he began. How far he has to go
        is another matter (0 will do). None: there is no going on from here."""

    def stance(self, now: Any) -> Hashable:
        """Where he is and how he moves, and nothing else: if that is the same as it was once, what he did then will
        take him the same way again, unless somebody gets in it. None: there is no telling."""
        return None

    def foresee(self, now: Any, which: Any) -> Any:
        """About where that would take him if nothing is in the way. It only decides what is tried first, so it can be
        rough. None: no idea."""
        return None

    # --- what Billy does with it -----------------------------------------------------------------------
    def play(self, line: Any) -> Any:
        return self.move(line, self.look())

    def worth(self, outcome: Any) -> Any:
        return 0                                             # how good it is depends on where he wants to go

    def work_out(self, aim: Aim, limit: int = LIMIT, at_most: float = FOREVER) -> Take | None:
        """A way there, or None if there isn't one that takes less than `at_most` frames, or none he can find in so
        many tries. If the aim has it so, part of the way is better than nothing."""
        if self.copies:
            found = self.copies.race(self.stage.save(), "search", (aim, limit, at_most), aim.styles, aim.second_thoughts,
                                     aim.a_moment)
            if found is not None:
                return min(found, key=lambda take: take.line, default=None)
        with self.stage.imagining():
            return self.search(aim, limit, at_most, aim.styles[0])

    def search(self, aim: Aim, limit: int, at_most: float, style: Style) -> Take | None:
        """The same all by himself, in one style and right here: it leaves the game wherever the last try has ended.
        What it costs, in frames, is the take's line."""
        if style.daring:
            return self._have_a_go(aim, limit, at_most, style)
        stage, now, race = self.stage, self.look(), self.race
        self.aim, judge, began_whole = aim, aim.judge(self, now), aim.beyond().judge(self, now)
        moment = judge(now)
        if moment is None or moment.to_go <= 0:
            return moment and Take(0.0, now, stage.save(), [])
        point = _Point(now, stage.save(), 0, [], None, to_go=moment.to_go, ideas=[])
        ideas, been = _Ideas(style), Counter()
        spent: dict[Hashable, float] = {}                    # not the start: he may have to wait there first
        self._think(ideas, been, point, moment, judge, None)
        by_heart = _Memory(aim.known)
        by_heart.recall(point, self.stance(now))
        # How much longer the way is than it looks. The end of a leg is judged by what there is still to go.
        left = aim.known.left(self.stance(now))
        stretch = max(1.0, left / (moment.to_go + moment.rest)) if left else 1.0
        there: Take | None = None                            # the cheapest way so far. Something may look better still
        nearest, halfway = moment.to_go - A_STEP, None       # and how far he gets, in case there is none
        tries = 0
        while tries < limit and not (race and race.over):
            tries += 1
            if remembered := by_heart.best(at_most):
                point, step, lost = remembered
                move = step.move
            elif (idea := ideas.best()) is not None:
                (point, move), step, lost = idea, None, 0
            else:
                break
            stage.load(point.state)
            before = len(stage.pressed)
            now = self.move(move, point.now)
            pressed = stage.pressed[before:]
            del stage.pressed[before:]
            if (moment := judge(now)) is None:
                continue
            frames, stance = point.frames + sum(f for f, _ in pressed), self.stance(now)
            total = frames + moment.price
            if race:
                at_most = min(at_most, race.best)
            if total + aim.sure * moment.to_go + stretch * moment.rest >= at_most:
                continue
            at = _Point(now, stage.save(), frames, pressed, point, move, moment.price, moment.to_go, [])
            if moment.to_go <= 0:
                whole = total
                if moment.rest:
                    known = aim.known.left(stance)
                    whole += UNSURE + (stretch * moment.rest if known is None else known)
                    if known is not None and whole - UNSURE < at_most:
                        whole = min(whole, total + self._see_through(at, aim.known, began_whole))
                if whole >= at_most:
                    continue
                if race:
                    race.done(whole)
                elif there is None:
                    limit = min(limit, tries + int(aim.second_thoughts * tries))
                at_most, there = whole, at.take(whole, self.stance)
                ideas.found(at.way())
            elif (felt := frames + style.care * moment.price) < spent.get(moment.alike, FOREVER):
                spent[moment.alike] = felt
                if there is None and moment.to_go < nearest and aim.halfway(self, now):
                    nearest, halfway = moment.to_go, at
                self._think(ideas, been, at, moment, judge, move)
                by_heart.recall(at, stance, step, lost)
        if there is None and halfway is not None:
            return halfway.take(HALFWAY + nearest, self.stance)
        return there

    def _have_a_go(self, aim: Aim, limit: int, at_most: float, style: Style) -> Take | None:
        """Again and again from the beginning, and once it has worked, from somewhere on the best way so far."""
        stage, now, race = self.stage, self.look(), self.race
        self.aim, judge = aim, aim.judge(self, now)
        moment = judge(now)
        if moment is None or moment.to_go <= 0:
            return moment and Take(0.0, now, stage.save(), [])
        start = _Point(now, stage.save(), 0, [], None, to_go=moment.to_go)
        there, way, tries = None, [start], 0
        while tries < limit and not (race and race.over):
            at = random.choice(way)
            stage.load(at.state)
            for _ in range(A_GO):
                tries += 1
                move = self._what_comes_to_mind(at, judge, style.daring)
                before = len(stage.pressed)
                now = self.move(move, at.now)
                pressed = stage.pressed[before:]
                del stage.pressed[before:]
                if race:
                    at_most = min(at_most, race.best)
                if (moment := judge(now)) is None:
                    break
                at = _Point(now, stage.save(), at.frames + sum(f for f, _ in pressed), pressed, at, move, moment.price,
                            moment.to_go)
                if at.cost + moment.rest + (aim.sure * moment.to_go) >= at_most:
                    break
                if moment.to_go <= 0:
                    if race:
                        race.done(at.cost + moment.rest)
                    elif there is None:
                        limit = min(limit, tries + int(aim.second_thoughts * tries))
                    at_most = at.cost + moment.rest
                    there, way = at.take(at_most, self.stance), at.way()[:-1]
                    break
        return there

    def _what_comes_to_mind(self, at: _Point, judge: Callable[[Any], Moment | None], daring: float) -> Any:
        moves = list(self.moves(at.now, at.move))
        if random.random() < daring:
            return random.choice(moves)
        looks = []
        for move in moves:
            guess = self.foresee(at.now, move)
            then = judge(guess) if guess is not None else None
            looks.append(then.to_go if then else at.to_go)
        best = min(looks)
        return random.choice([move for move, to_go in zip(moves, looks) if to_go == best])

    def _see_through(self, at: _Point, known: ByHeart, judge: Callable[[Any], Moment | None]) -> float:
        """If he went on from here just as he knows it by heart, what would the rest of the way really cost him? FOREVER if
        something gets in his way. (What it cost him the other time may be no longer true: whoever moves on the way is
        somewhere else now.) If it costs more than he would reckon with anyway it makes no difference any more, and what he
        knows can also lead him round in circles."""
        stage, now, frames, lost = self.stage, at.now, 0, 0
        enough = (known.left(self.stance(now)) or 0.0) + UNSURE
        steps = known.after(self.stance(now))
        while steps:
            before = len(stage.pressed)
            step, now = steps[0], self.move(steps[0].move, now)
            frames += sum(f for f, _ in stage.pressed[before:])
            del stage.pressed[before:]
            if (moment := judge(now)) is None:
                break
            if moment.to_go <= 0:
                return frames + moment.price - at.price
            if frames + moment.price - at.price >= enough:
                break
            steps, lost = known.after(self.stance(now)), 0 if known.after(self.stance(now)) else lost + 1
            if lost and lost <= LOST:
                steps = known.after(step.then)
        return FOREVER

    def _think(self, ideas: _Ideas, been: Counter, point: _Point, moment: Moment,
               judge: Callable[[Any], Moment | None], last: Any) -> None:
        """What he could do from here, and how promising each looks before he has tried it."""
        bored = ideas.style.bored * been[moment.about]
        been[moment.about] += 1
        for move in self.moves(point.now, last):
            guess = self.foresee(point.now, move)
            then = judge(guess) if guess is not None else None
            to_go, price = (then.to_go, then.price) if then else (moment.to_go, moment.price)
            ideas.add(point, move, price, max(1.0, to_go), bored)

    def get_to(self, aim: Aim, what: str, limit: int = LIMIT) -> Any:
        """Work the way out, and go it. Raises Stuck if there doesn't seem to be one."""
        if (take := self.work_out(aim, limit)) is None:
            raise Stuck(f"he can't find a way {what}")
        return self.do(take)
