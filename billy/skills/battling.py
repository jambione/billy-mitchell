"""Fighting: just hitting if that will do, and if it won't, working it out one round after the other.

Most fights go well with everybody just hitting, and are rehearsed as a whole. The others he plays round by round.
From where the fight stands he tries the orders everybody has, with a few different dice, and then one change at a
time: a heavier blow, help for whoever needs it, a protection nobody has put up yet. The few most promising places
that leads to are taken further and the rest forgotten, until the fight is won. What each blow did to whom he notes
down: the first time he tries everything he knows, later on only what worked best.
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Hashable, Iterator, Sequence
from dataclasses import dataclass
from math import inf
from typing import Any, NamedTuple

from .rehearsing import Rehearsing, Take

DICE = (0, 3, 7)               # frames to wait before a round: the same orders, other dice
HARD = (2, 4)                  # how many ways the fight could stand he follows at a time if one wasn't enough
ROUNDS = 60                    # a fight that goes on for longer isn't going to be won
BEST = 2                       # how many of somebody's blows are worth trying in a round


@dataclass(frozen=True)
class Move:
    """Something one of us can do in a round: hit, heal `whom` (None: everybody), or protect everybody."""
    name: str
    cost: float = 0.0                       # what it uses up, in points of healing
    hits: bool = False
    power: float = inf                      # what a blow might take off, as far as the game says
    heals: int = 0
    whom: Hashable | None = None
    protects: bool = False                  # for the rest of the fight: once is enough


@dataclass(frozen=True)
class One:
    """One of us between two rounds. The first of the moves is the plain blow that costs nothing."""
    who: Hashable
    hp: int
    full: int
    moves: tuple[Move, ...]
    doing: Move                             # what they do next if nobody tells them otherwise

    @property
    def usual(self) -> Move:
        """Healing and protecting is done when it's needed; between that they go on hitting."""
        return self.doing if self.doing in self.moves and self.doing.hits else self.moves[0]


@dataclass(frozen=True)
class Standing:
    """How a fight stands between two rounds, or at its end."""
    ours: tuple[One, ...]
    theirs: tuple[int, ...]                 # the health each enemy has left
    reserve: float = 0.0                    # the points of healing we still have with us
    won: bool = False
    lost: bool = False

    @property
    def up(self) -> list[One]:
        return [o for o in self.ours if o.hp > 0]


class Round(NamedTuple):
    """One way to play a round: wait so many frames, tell whoever is named what to do, and go."""
    wait: int
    orders: tuple[tuple[Hashable, Move], ...]


class _Way(NamedTuple):
    """A way the fight could go, up to some round."""
    stands: Standing
    take: Take | None = None                         # None: nothing has been played yet
    fallen: int = 0
    hardest: int = 0                                 # the most any one of us has lost in a round
    protected: frozenset[str] = frozenset()


class _Try(NamedTuple):
    way: _Way
    line: Round
    change: tuple[One, Move] | None                  # what is different from the usual orders


class Battling(Rehearsing):
    """Fight: just hit, or if that would cost somebody work it out round by round, or run. Remember what works on
    whom."""

    name = "win a fight"

    blows: dict[str, dict[str, list[float]]]         # foe -> blow -> [how much more than a plain one it takes off,
    #                                                  after how many tries] (keep it between sessions)

    @abstractmethod
    def standing(self) -> Standing:
        """How the fight stands that is waiting for our orders."""

    @abstractmethod
    def play_round(self, line: Round) -> Standing:
        """Play a round of it like this, up to the next orders or the end of the fight."""

    @abstractmethod
    def judge(self, fight: Take) -> Any:
        """How a fight went that was worked out round by round, the way `play` says it about one played in one go."""

    @abstractmethod
    def safe(self, outcome: Any) -> bool:
        """Did it cost nobody? Then there is no need to look any further."""

    def battle(self, foe: str, hitting: Sequence[Any], running: Sequence[Any], flee: bool = False) -> Any:
        """Deal with the fight that has just begun, given the ways to play it in one go. `flee`: it isn't worth
        having, so get away if that is safe."""
        def hit(so_far: Take | None) -> Take:
            return self.best_of(hitting, so_far)

        def run(so_far: Take | None) -> Take:
            return self.best_of(running, so_far)

        def think(so_far: Take | None, keep: int = 1) -> Take | None:
            won = self.work_out(foe, keep)
            takes = [t for t in (so_far, won and won._replace(outcome=self.judge(won))) if t]
            return max(takes, key=lambda t: self.worth(t.outcome), default=None)

        def think_hard(so_far: Take | None) -> Take | None:
            for keep in HARD if self.copies else ():
                so_far = think(so_far, keep)
                if so_far and self.safe(so_far.outcome):
                    break
            return so_far

        take = None
        for how in (run, hit, think, think_hard) if flee else (hit, think, run, think_hard):
            take = how(take)
            if take and self.safe(take.outcome):
                break
        return self.do(take)

    def work_out(self, foe: str, keep: int = 1) -> Take | None:
        """The best way he finds to win the fight that is waiting for our orders, following the `keep` most promising
        ones at a time. None if there is none."""
        begun = self.standing()
        ways, best = [_Way(begun)], None
        for _ in range(ROUNDS):
            tries = [t for way in ways for t in self._ideas(way, foe)]
            takes = self.rehearse([(t.way.take, t.line) for t in tries], how="play_round")
            after = [_after(t.way, take) for t, take in zip(tries, takes)]
            self._note(foe, tries, after)

            def promise(way: _Way) -> tuple:
                return -way.fallen, _lead(way, begun)
            best = max((w for w in [best, *after] if w and w.stands.won), key=promise, default=None)
            different = {_look(w.stands): w for w in after if not w.stands.won and not w.stands.lost}
            ways = sorted(different.values(), key=promise, reverse=True)[:keep]
            if not ways or best and best.fallen <= ways[0].fallen:
                break
        return best.take if best else None

    # --- what to try ------------------------------------------------------------------------------------
    def _ideas(self, way: _Way, foe: str) -> Iterator[_Try]:
        """The usual orders with different dice, then one change at a time. A blow that hasn't been seen on this foe
        gets a fair trial: all the dice."""
        up, known = way.stands.up, self.blows.get(foe, {})

        def line(wait: int, change: dict[Hashable, Move]) -> Round:
            wanted = [(o, change.get(o.who, o.usual)) for o in up]
            return Round(wait, tuple((o.who, move) for o, move in wanted if move != o.doing))
        for wait in DICE:
            yield _Try(way, line(wait, {}), None)
        for n, o in enumerate(up):
            hope = {m: self._hope(m, foe) for m in o.moves[1:] if m.hits}
            blows = sorted((m for m in hope if hope[m] > 0), key=lambda m: -hope[m])[:BEST]
            shields = [m for m in o.moves if m.protects and m.name not in way.protected]
            for i, move in enumerate([o.moves[0], *blows, *_cures(o, up), *shields], n):
                if move != o.usual:
                    new = move in blows and move.name not in known
                    for wait in DICE if new else DICE[i % len(DICE)::len(DICE)]:
                        yield _Try(way, line(wait, {o.who: move}), (o, move))

    def _hope(self, move: Move, foe: str) -> float:
        """How much more than a plain blow it does to this foe; if that isn't known, to the others he has used it on;
        and if there were none, whatever the game says."""
        if move.name in self.blows.get(foe, {}):
            return self.blows[foe][move.name][0]
        others = [known[move.name][0] for known in self.blows.values() if move.name in known]
        return sum(others) / len(others) if others else move.power

    def _note(self, foe: str, tries: Sequence[_Try], after: Sequence[_Way]) -> None:
        """Hold every round with a blow that isn't the usual one against the usual rounds from the same place."""
        known = self.blows.setdefault(foe, {})
        usual: dict[int, list[int]] = {}
        for t, then in zip(tries, after):
            did = sum(t.way.stands.theirs) - sum(then.stands.theirs)
            if t.change is None:
                usual.setdefault(id(t.way), []).append(did)
                continue
            one, move = t.change
            if move.hits and move != one.moves[0]:
                rounds = usual[id(t.way)]
                more = did - sum(rounds) / len(rounds) + known.get(one.usual.name, (0.0,))[0]
                mean, n = known.get(move.name, (0.0, 0))
                known[move.name] = [round((mean * n + more) / (n + 1), 1), n + 1]


def _cures(one: One, up: Sequence[One]) -> Iterator[Move]:
    """The cheapest way to help whoever is worst off, and the cheapest to help everybody; neither if most of it
    would be wasted."""
    worst = min(up, key=lambda o: o.hp / o.full)
    for whom, patients in ((worst.who, [worst]), (None, up)):
        missing = [o.full - o.hp for o in patients]
        cures = [(m, sum(min(m.heals, short) for short in missing)) for m in one.moves if m.heals and m.whom == whom]
        most = sum(o.full for o in patients)
        useful = [(m, given) for m, given in cures if 2 * given >= min(m.heals * len(patients), most)]
        if useful:
            yield min(useful, key=lambda c: c[0].cost - c[1])[0]


def _after(way: _Way, take: Take) -> _Way:
    now = take.outcome
    left = {o.who: o.hp for o in now.ours}                     # somebody may be gone when it's over
    lost = [o.hp - left.get(o.who, o.hp) for o in way.stands.up]
    return _Way(now, take, way.fallen + sum(left.get(o.who, 1) <= 0 for o in way.stands.up),
                max(way.hardest, *lost), way.protected | {m.name for _, m in take.line.orders if m.protects})


def _lead(way: _Way, begun: Standing) -> float:
    """How far ahead we are: the share we have left of our strength, less the share the enemies have left of theirs,
    and something off for everybody who wouldn't survive another round like the hardest one so far."""
    def strength(s: Standing) -> float:
        return sum(o.hp for o in s.up) + s.reserve / 2
    s = way.stands
    in_danger = 0 if s.won else sum(o.hp <= way.hardest for o in s.up)
    return strength(s) / max(1, strength(begun)) - sum(s.theirs) / max(1, sum(begun.theirs)) - in_danger / 10


def _look(s: Standing) -> tuple:
    """Two ways that lead to the same thing are one."""
    return tuple((o.who, o.hp) for o in s.ours), s.theirs, s.reserve
