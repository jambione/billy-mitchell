"""Getting stronger: fighting near home, resting in time, and learning which fights are worth having."""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Hashable, Iterable, MutableMapping
from dataclasses import dataclass

from . import Stuck, WipedOut
from .caring import UP_AND_ABOUT, Caring
from .travelling import Travelling
from .wayfinding import Spot

FREE = 20                      # healing that costs less than this comes back with a night's rest
ENOUGH_KNOWN = 5               # how many kinds of enemy he wants to have met before he gets choosy
CHOOSY = 0.75                  # skip a fight that pays less than this share of what training pays (running takes time too)
TASTE = 10                     # fights somewhere before he judges it
LONG = 40                      # after so many he looks for somewhere better that he doesn't know yet
MUCH_BETTER = 1.5              # what it takes to walk to another place
BETTER = 1.15                  # and what it takes if training here is known to take long
RECENT = 60                    # fights after which older ones start to count for less


@dataclass
class Foes:
    """What fighting one kind of enemy has brought so far."""
    met: int = 0
    exp: int = 0
    money: int = 0
    lost: int = 0
    frames: int = 0

    def rate(self, what: str = "exp") -> float:
        """What fighting it pays, in "exp" or "money", for the time it takes."""
        return getattr(self, what) / self.frames if self.frames else 0.0

    def add(self, exp: int, money: int, lost: int, frames: int) -> None:
        self.met, self.exp, self.money = self.met + 1, self.exp + exp, self.money + money
        self.lost, self.frames = self.lost + lost, self.frames + frames


@dataclass(frozen=True)
class Ground:
    """What training near a place has brought lately, all the walking and resting included."""
    place: Hashable
    exp: float = 0
    money: float = 0
    frames: float = 0
    fights: float = 0

    def rate(self, what: str) -> float:
        """What it pays, in "exp" or "money", for the time it takes."""
        return getattr(self, what) / self.frames if self.frames else 0.0

    def after(self, exp: int, money: int, frames: int) -> Ground:
        """The same with one more fight to go by."""
        old = 0.5 if self.fights >= RECENT else 1
        return Ground(self.place, self.exp * old + exp, self.money * old + money, self.frames * old + frames,
                      self.fights * old + 1)


class Training(Travelling, Caring):
    """Fight near home until strong or rich enough, resting in time and skipping fights that aren't worth it."""

    name = "train"

    foes: dict[Hashable, Foes]                  # what he knows about each kind of enemy ...
    grounds: MutableMapping[str, Ground]        # ... and each place to train at; the game keeps both between sessions
    in_training = False
    after = "exp"                        # what he is fighting for: "exp" or "money"
    running_home = False                 # hurt and on the way back: every fight is one too many

    @abstractmethod
    def clock(self) -> int:
        """Frames played."""

    @abstractmethod
    def ground(self, place: Hashable) -> set[Spot]:
        """Open ground near a place where enemies turn up."""

    def elsewhere(self) -> Iterable[Hashable]:
        """Other places he could train at, the most promising first."""
        return ()

    def tasted(self, place: Hashable) -> bool:
        """Can he tell what this place pays without trying it, because he was at this point of the story before?"""
        return False

    def promising(self) -> Iterable[Ground]:
        """Places he hasn't trained at yet this time round, but knows from another."""
        return ()

    @abstractmethod
    def pace(self, ground: set[Spot]) -> None:
        """Walk about there until something attacks, and deal with it."""

    def train(self, done: Callable[[], bool], place: Hashable, what: str = "training", most: int = 1500,
              rest_below: float = 0.5, after: str = "exp") -> None:
        """Fight near a place, going to rest whenever somebody is hurt, until `done`, and move on when there is
        somewhere better to do it."""
        before = self.in_training, self.where, self.after
        self.in_training, self.after = True, after
        ground, fights = self._settle_at(place), 0
        try:
            for _ in range(most):
                if done():
                    return
                if (elsewhere := self._move_on(place, fights)) is not None:
                    place, ground, fights = elsewhere, self._settle_at(elsewhere), 0
                self._spar(ground, place, what, rest_below)
                fights += 1
                self.milestone()
        except WipedOut:
            self.grounds[str(place)] = Ground(place, frames=1, fights=TASTE)                   # never again
            raise
        finally:
            self.in_training, self.where, self.after = before
        raise Stuck(f"{most} fights and still not done {what}")

    def after_a_fight(self) -> None:
        if self.in_training:                 # home is near: whoever needs it gets a rest, and what heals is saved
            self.patch_up(UP_AND_ABOUT, spend=FREE)
        else:
            super().after_a_fight()

    def _settle_at(self, place: Hashable) -> set[Spot]:
        ground, self.where = self.ground(place), str(place)
        return ground

    def _spar(self, ground: set[Spot], place: Hashable, what: str, rest_below: float) -> None:
        """One fight, rested enough for it, and note what it brought and how long it all took."""
        began, exp, money = self.clock(), *self._won()
        self.patch_up(rest_below, spend=FREE)
        if self.weary(rest_below):
            self.rest()
        self.go(goal=lambda s: s in ground, what=what)
        self.pace(ground)
        won, known = self._won(), self.grounds.get(str(place), Ground(place))
        self.grounds[str(place)] = known.after(won[0] - exp, won[1] - money, self.clock() - began)

    def _move_on(self, place: Hashable, fights: int) -> Hashable | None:
        """Somewhere else to train, after so many fights here? To a place that pays much better he goes after a taste
        of this one, or right away if he can tell. If it takes long, anywhere better will do, or somewhere new."""
        can_tell = fights == LONG or not fights and self.tasted(place)
        if can_tell or fights == TASTE:
            better = self._somewhere_better(place, BETTER if can_tell else MUCH_BETTER)
            if better is not None:
                self.say(f"      moving on: more {'experience' if self.after == 'exp' else 'money'} to be had near "
                         f"{self.call(better)}")
                return better
        if fights == LONG and (new := self._somewhere_new()) is not None:
            self.say(f"      this takes long: trying it near {self.call(new)}")
            return new
        return None

    def _won(self) -> tuple[int, int]:
        """All the experience and money that fights have brought so far."""
        return sum(f.exp for f in self.foes.values()), sum(f.money for f in self.foes.values())

    def _somewhere_better(self, place: Hashable, much: float) -> Hashable | None:
        """Somewhere he can get to that pays so much better than here, if he knows one."""
        here = self.grounds[str(place)].rate(self.after)
        pays = [(g.rate(self.after), much, g) for g in self.grounds.values() if g.fights >= TASTE]
        pays += [(g.rate(self.after), max(much, MUCH_BETTER), g) for g in self.promising()]
        return next((g.place for rate, times, g in sorted(pays, key=lambda p: -p[0])
                     if rate > times * here and self._open_to(g.place)), None)

    def _somewhere_new(self) -> Hashable | None:
        """Somewhere he can get to and has never trained at."""
        return next((p for p in self.elsewhere() if str(p) not in self.grounds and self._open_to(p)), None)

    def _open_to(self, place: Hashable) -> bool:
        try:
            ground = self.ground(place)
        except Stuck:
            return False
        return self.way(goal=lambda s: s in ground) is not None

    def call(self, place: Hashable) -> str:
        """The name of a place, for people."""
        return str(place)

    def worth_fighting(self, foe: Hashable) -> bool:
        """Does this enemy bring more than training would in the time it takes? One he doesn't know is worth it,
        to find out."""
        if self.running_home:
            return False
        known = self.foes.get(foe)
        if known is None or not known.met or len(self.foes) < ENOUGH_KNOWN:
            return True
        if self.in_training:
            pays = self.grounds.get(self.where, Ground("")).rate(self.after)
        else:
            pays = max((g.rate("exp") for g in self.grounds.values()), default=0.0)
        return known.rate(self.after) >= CHOOSY * pays
