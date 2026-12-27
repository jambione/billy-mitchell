"""Playing a role by a guide: a party to train, dress and look after, towns to shop in, dungeons to clear.

What he learns on the way is kept in the journal, too, and used the next time round:
  - which enemies are worth the time they take (`Training.foes`), and where training pays most (`.grounds`);
  - how hard each place can hit (`Caring.dangers`), so he keeps everyone's health above that;
  - which spots and people had what he was after (`Exploring.looked`), so he goes straight there;
  - what hurts whom (`Battling.blows`), for the fights that take more than hitting;
  - how little training and shopping is enough for each stretch of the guide (`Strategy`).
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Hashable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import ClassVar

from ..knowledge.objectives import BUY, EVERYONE, EXPLORE, GET, GIVE, JOIN, REST, SAVE, SELL, USE, VISIT, Objective
from . import Stuck
from .battling import Battling
from .exploring import Exploring
from .guidebook import Following
from .journal import Journal, Notes
from .outfitting import Outfitting
from .training import TASTE, Foes, Ground

CAREFUL = 0.3                  # in a dungeon, turn back when someone is below this share and can't be healed
FIT = 0.6                      # don't set out with anyone below this share
BEARABLE = 2                   # how many of the worst fights at a place everybody should survive to go there early


@dataclass
class Chronicle(Journal):
    """A journal with what he knows about enemies, fights and people in it."""
    had: list[list] = field(default_factory=list)           # [who, how many] of what he is to buy, before he began
    foes: dict[str, Foes] = field(default_factory=dict)
    grounds: Notes = field(default_factory=Notes)
    dangers: Notes = field(default_factory=Notes)
    looked: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    blows: dict[str, dict[str, list[float]]] = field(default_factory=dict)

    forms: ClassVar = {
        **Journal.forms,
        "foes": (lambda written: {k: Foes(**v) for k, v in written.items()},
                 lambda foes: {k: asdict(v) for k, v in foes.items()}),
        "grounds": (lambda written: Notes.read(written, lambda v: Ground(**v)), lambda notes: notes.written(asdict)),
        "dangers": (Notes.read, Notes.written),
    }


class Questing(Following, Outfitting, Exploring):
    """Follow a guide through a role-playing game: train, shop, dress and look after a party on the way."""

    name = "play a role"

    optional = frozenset({BUY, GIVE, SELL, REST, SAVE, VISIT, USE})
    journal: Chronicle
    fighter: Battling                    # whoever does the fighting
    _lost: frozenset[Hashable] = frozenset()        # who couldn't be brought back when he last tried

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def level(self, who: Hashable) -> int | None:
        """How strong somebody is; None if they aren't along."""

    @abstractmethod
    def go_to(self, place: Hashable) -> None:
        """Travel to a place the guide names."""

    @abstractmethod
    def visit(self, building: Hashable) -> None:
        """Go into a building the guide names, and see it through."""

    @abstractmethod
    def gather(self, who: Iterable[Hashable]) -> None:
        """Have these people along and nobody else."""

    @abstractmethod
    def compose(self) -> None:
        """Get out of whatever half-finished business he is in, until he can walk again."""

    # Most games have something to say here too, but can do without.
    def company(self, who: Iterable[Hashable], only: bool) -> list[Hashable]:
        """Who will be along once these are: only they, or whoever already is as well."""
        return list(who) if only else list(dict.fromkeys([*self.party(), *who]))

    def escape(self) -> None:
        """Out of a dungeon by the quickest way there is."""

    def fetch(self, thing: Hashable, place: Hashable) -> None:
        """Get something that isn't sold and isn't lying about: somebody there has it, or makes it."""
        if not self.ask_around(place, thing, lambda: self.have(thing)):
            raise Stuck("nobody there has it or knows about it")

    def have_ready(self, things: Iterable[Hashable]) -> None:
        """The guide says to use these around here."""

    # --- keeping up with the guide ---------------------------------------------------------------------
    def open_journal(self, folder: Path) -> Chronicle:
        return Chronicle.open(folder)

    def keep_a_journal(self, folder: Path) -> None:
        """Open it, and have every skill keep in there what it learns."""
        super().keep_a_journal(folder)
        j = self.journal
        self.foes, self.dangers, self.grounds, self.looked = j.foes, j.dangers, j.grounds, j.looked
        self.fighter.blows = j.blows

    def turn_to(self, o: Objective, afresh: bool) -> None:
        j = self.journal
        j.grounds.stage = j.dangers.stage = o.line
        if afresh:
            j.had = [[w, self.holds(w, o.what)] for w in self.party()] if o.kind == BUY else []

    def hard(self, o: Objective) -> bool:
        return o.kind == EXPLORE

    def still_out(self, o: Objective) -> int:
        return len(self.missing(o.place, o.list)) if o.kind == EXPLORE else 0

    def wanted(self, thing: Hashable) -> bool:
        """Does the guide have a use for this further on?"""
        return any(thing in o.uses or o.what == thing and o.kind in (GIVE, USE, GET)
                   for o in self.todo[self.journal.next:])

    # --- when something goes wrong ---------------------------------------------------------------------
    def put_right(self, trouble: list[str], safe: bytes) -> bytes:
        last = trouble[-1]
        if last == "everyone fell":
            along, self._along = self._along, None
            if along:
                self.load(along)
                self._recover("everyone fell: on from the last save, and first back to get everyone well")
            else:                                           # if that went wrong too, from the start of it
                self.load(safe)
            self._too_weak()
            return self.save()
        if last == "too hurt to go on":
            self._recover("too hurt to go on: back to get everyone well")
            if trouble.count(last) > 1:
                self._too_weak()
            self._along = None                              # home and well is better than that
            return self.save()
        self.say(f"      that didn't work: {last}")
        if trouble.count(last) > 1:
            self._along = None
            self.load(safe)                                 # the same again: start over from before
        else:
            self.compose()
            self._get_out()
        return safe

    def _recover(self, why: str) -> None:
        self.say(f"      {why}")
        self.running_home = True
        try:
            self.escape()
            self._get_out()
            self.rest()
        finally:
            self.running_home = False

    def cut_off(self) -> bool:
        """Is there no way home from here?"""
        try:
            ground = self.ground(self.home())
        except Stuck:
            return True
        return self.way(goal=lambda s: s in ground) is None

    def _get_out(self) -> None:
        """Where the story has put him with no way home, find one. There's no turning back to rest either, so every
        fight is one too many."""
        if not self.cut_off():
            return
        self.say("      no way home from here: looking into everything there is")
        careful, running = self.careful, self.running_home
        self.careful, self.running_home = 0.0, True
        try:
            if not self.find_a_way_out(lambda: not self.cut_off()):
                raise Stuck("there is no way out of here")
        finally:
            self.careful, self.running_home = careful, running

    # --- how strong is strong enough -------------------------------------------------------------------
    def _too_weak(self) -> None:
        """That was too hard. Remember it for next time, and come back a level stronger."""
        party, strategy = self.party(), self.journal.strategy
        who = next((w for w in party if strategy.training.endswith(f": {w}")), party[0])
        level = self.level(who)
        strategy.beaten(level)
        self.say(f"      too hard for level {level}: training one more first")
        o = self.todo[self.journal.next]
        near = self.home(o.place if o.kind == EXPLORE else None)
        if self.outfit(near):
            self.say("      and better gear, while there's money for it")
        self.train(lambda: self.level(who) > level, near, f"training to level {level + 1}")

    def elsewhere(self) -> Iterable[Hashable]:
        """Wherever the guide has taken him so far, the latest first: that is where the enemies are stronger."""
        return dict.fromkeys(o.place for o in reversed(self.todo[:self.journal.next]) if o.place is not None)

    def tasted(self, place: Hashable) -> bool:
        notes = self.journal.grounds
        return notes.up_to_date(str(place)) and notes[str(place)].fights >= TASTE

    def promising(self) -> Iterable[Ground]:
        j, weakest = self.journal, min(h.full for h in self.health())
        worst = {**j.dangers.ahead(), **j.dangers}
        return [g for place, g in j.grounds.ahead().items() if BEARABLE * worst.get(place, weakest) <= weakest]

    @abstractmethod
    def home(self, place: Hashable | None = None) -> Hashable:
        """The nearest place to rest and train at, from where he is or from a place the guide names."""

    def _train(self, o: Objective) -> None:
        for who in o.who:
            if (now := self.level(who)) is None:
                continue
            aim = self.journal.strategy.level(f"{o.line}: {who}", o.what, now)
            if now >= aim:
                continue
            self._get_ready()
            if aim != o.what:
                self.say(f"      the guide says level {o.what}; going by what he has learned, {aim}")
            self.train(lambda w=who, n=aim: self.level(w) >= n, o.place, f"training to level {aim}")

    def _travel_light(self, finds: int) -> None:
        """Room for everything that is going to be found, all bags taken together."""
        for who in self.party():
            short = finds - sum(self.room(w) for w in self.party())
            if short > 0:
                self.make_room(who, self.room(who) + short)

    # --- the kinds of objective ------------------------------------------------------------------------
    def have(self, thing: Hashable) -> bool:
        return any(self.holds(who, thing) for who in self.party())

    def _whom(self, o: Objective) -> list[Hashable]:
        party = self.party()
        return [w for who in o.who for w in (party if who == EVERYONE else [who] if who in party else [])]

    def _fit(self) -> None:
        if self.weary(FIT):
            self.rest()

    def _get_ready(self) -> None:
        """Before anything hard: everybody here and well, with the best gear there is for the money the guide leaves
        over."""
        self._all_here()
        self._fit()
        self.outfit(self.home(), self._set_aside())
        self._all_here()                                    # some slip away while he's shopping
        self.sort_out()

    def _all_here(self) -> None:
        """Somebody the guide put in the party may have wandered off since."""
        last = next((o for o in reversed(self.todo[:self.journal.next]) if o.kind == JOIN), None)
        away = frozenset(last.who if last else ()) - set(self.party())
        if away and away != self._lost:
            self.say(f"      {len(away)} of the party gone: getting them back")
            try:
                self._join(last)
            except Stuck as e:
                self._lost = away
                self.say(f"      going on without: {e}")

    def _set_aside(self) -> int:
        """What the guide wants bought before the next dungeon, from where he is now."""
        cost = 0
        for o in self.todo[self.journal.next + 1:]:
            if o.kind == EXPLORE:
                break
            if o.kind == BUY:
                cost += self.price(o.what) * sum(max(0, o.count - self.holds(w, o.what)) for w in self._whom(o))
        return cost

    def _go(self, o: Objective) -> None:
        self._fit()
        self.go_to(o.place)

    def _buy(self, o: Objective) -> None:
        self._fit()                                                          # nobody hands anything to the fallen
        for who in self._whom(o):
            if self.outclassed(who, o.what):
                continue
            to_wear = self.gain(who, o.what) is not None                     # then one he has already will do
            got = self.holds(who, o.what) - (0 if to_wear else dict(self.journal.had).get(who, 0))
            short = o.count - got
            if to_wear and not self._worth_it(o, short):
                short = max(0, self.money() - self.reserve(o.place)) // self.price(o.what)
            self.stock_up(o.what, who, short, o.place)

    def _worth_it(self, o: Objective, count: int) -> bool:
        """Gear he can't pay for: is it worth fighting for the money, or will he do without?"""
        if count <= 0 or not self.price(o.what) or self.money() >= self.price(o.what) * count + self.reserve(o.place):
            return True
        earns = self.journal.strategy.worth_it(f"{o.line}: buy {o.what}")
        if not earns:
            self.say("      not worth earning the money for: doing with what there is")
        return earns

    def _give(self, o: Objective) -> None:
        """See that somebody has it: hand it over if it's about, else buy it."""
        self._fit()
        for who in self._whom(o):
            for owner in self.party():
                while owner != who and o.what in self.spare(owner) and self.holds(who, o.what) < o.count:
                    if not self.make_room(who, 1):
                        raise Stuck("there is no room for it")
                    self.hand_over(owner, o.what, who)
                    self.wear(who, o.what)
            short = o.count - self.holds(who, o.what)
            if short > 0 and self.price(o.what):
                self.stock_up(o.what, who, short, o.place)

    def _sell(self, o: Objective) -> None:
        self.sell(o.what)

    def _earn(self, o: Objective) -> None:
        self.earn(o.what, o.place)

    def _rest(self, o: Objective) -> None:
        self.rest()

    def _save(self, o: Objective) -> None:
        """Every finished objective is saved as it is."""

    def _visit(self, o: Objective) -> None:
        self.visit(o.what)

    def _join(self, o: Objective) -> None:
        coming = self.company(o.who, bool(o.count))
        self._pass_on(coming)
        self.gather(coming)

    def _pass_on(self, coming: list[Hashable]) -> None:
        """Whoever stays behind keeps what they carry. What the guide has a use for before the party changes again
        goes to somebody who comes along."""
        staying = [w for w in self.party() if w in coming]
        for thing in self._needed_soon():
            owner = next((w for w in self.party() if w not in coming and thing in self.spare(w)), None)
            if owner is None or any(self.holds(w, thing) for w in staying):
                continue
            to = next((w for w in staying if self.room(w)), None) or next(
                (w for w in staying if self.make_room(w, 1)), None)
            if to is not None:
                self.hand_over(owner, thing, to)

    def _needed_soon(self) -> Iterable[Hashable]:
        for o in self.todo[self.journal.next + 1:]:
            if o.kind == JOIN:
                return
            yield from (*o.uses, *([o.what] if o.kind in (GIVE, USE) else []))

    def _get(self, o: Objective) -> None:
        if self.have(o.what):
            return
        self._fit()
        self._travel_light(1)
        self.be_careful(CAREFUL, o.place)
        try:
            self.fetch(o.what, o.place)
        finally:
            self.be_careful(0.0)
        self.sort_out()

    def _use(self, o: Objective) -> None:
        self.have_ready((o.what,))

    def _explore(self, o: Objective) -> None:
        self.have_ready(o.uses)
        if not self.inside(o.place):
            finds = sum(f.count for f in o.finds if f.thing is not None)
            self._get_ready()
            self.lay_in(self.home(), self._set_aside(), finds)
            self._travel_light(finds)
            self.go_to(self.home(o.place))                  # and from the nearest town
            if not self.rested():
                self.rest()
        self.be_careful(CAREFUL, o.place)
        try:
            left = self.explore(o.place, o.list)
            self._get_out()
        finally:
            self.be_careful(0.0)
        self.sort_out()
        if left:
            raise Stuck(f"{len(left)} things on the list are still missing")
