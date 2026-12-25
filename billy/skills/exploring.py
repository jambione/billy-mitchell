"""Working through a list in a place full of doors, chests and people: things to bring back, somebody to beat. Or
finding the way out of a place the story has put him in."""
from __future__ import annotations

from abc import abstractmethod
from collections import Counter
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from . import Stuck
from .caring import Caring
from .travelling import Travelling
from .wayfinding import Spot

AT_THEIR_BEST = 0.9            # how well everybody should be before he picks a big fight
TWICE = 2
WAY_OUT = "a way out"


@dataclass(frozen=True)
class Lead:
    """Somewhere worth a look: where to stand for it, what to do there, and a name so it isn't tried twice."""
    name: Hashable
    spots: frozenset[Spot]
    look: Callable[[], Any]
    hard: bool = False                 # a big fight is coming


class Exploring(Travelling, Caring):
    """Work through a list: nearest first, keys before locks, searching for what no chest holds, asking people for
    what isn't lying about, everybody patched up before a big fight; and find a way out where there seems to be none.
    He remembers what each lead was good for: the next time he goes straight to the right ones, and to the ones that
    were a waste of time only when nothing else is left."""

    name = "explore"

    looked: dict[str, dict[str, list[str]]]        # place -> lead -> what it was good for (keep it between sessions)

    @abstractmethod
    def missing(self, place: Hashable, finds: Sequence[Any]) -> list[Any]:
        """What of the list hasn't been found, or beaten, yet."""

    @abstractmethod
    def leads(self, place: Hashable, finds: Sequence[Any]) -> Iterable[Lead]:
        """Where they could be, as far as he can get at it now. Asked again after every find, because a key may
        have turned up."""

    def inside(self, place: Hashable) -> bool:
        """Is he in there already? Then he goes on with it, and doesn't get ready for it first."""
        return False

    def people(self, place: Hashable) -> Iterable[Lead]:
        """Whoever can be asked for something there, and what to do about each of them."""
        return ()

    def within_reach(self) -> Iterable[Lead]:
        """Everything and everybody he can get to from where he is, on a list or not."""
        return ()

    def explore(self, place: Hashable, finds: Sequence[Any]) -> list[Any]:
        """Go through a place until everything on the list is found or there's nowhere left to look. Returns
        what is still missing."""
        self.follow_up(place, lambda: self.leads(place, self.missing(place, finds)),
                       lambda: self.missing(place, finds), "the next find")
        return self.missing(place, finds)

    def ask_around(self, place: Hashable, thing: Hashable, done: Callable[[], bool]) -> bool:
        """Talk to one person after the other until `done`: somebody has it, or makes it, or knows where it is. Some
        only say so when asked again."""
        return any(self.follow_up(place, lambda: self.people(place), lambda: [] if done() else [thing],
                                  "somebody to ask") for _ in range(TWICE))

    def find_a_way_out(self, out: Callable[[], bool]) -> bool:
        """The story has put him somewhere, and no way leads home: look into everything there is until one does."""
        return self.follow_up(WAY_OUT, self.within_reach, lambda: [] if out() else [WAY_OUT], WAY_OUT)

    def follow_up(self, place: Hashable, leads: Callable[[], Iterable[Lead]], left: Callable[[], Sequence[Any]],
                  what: str) -> bool:
        """Look into one lead after the other, the nearest of the most promising first, until nothing is `left` to
        find. False if the leads ran out before. One he can't get to has to wait until something has turned up, and
        one that was good for this before gets a second look."""
        known = self.looked.setdefault(str(place), {})
        tried: Counter[Hashable] = Counter()
        waiting: set[Hashable] = set()
        while still := Counter(map(str, left())):
            def doubt(lead: Lead) -> int:
                good_for = known.get(str(lead.name))
                return 1 if good_for is None else 0 if still.keys() & set(good_for) else 2
            fresh = [lead for lead in leads() if tried[lead.name] < (1 if doubt(lead) else TWICE)]
            if not fresh:
                return False
            ready = [lead for lead in fresh if lead.name not in waiting]
            least = min(map(doubt, ready or fresh))
            at = {spot: lead for lead in ready or fresh if doubt(lead) == least for spot in lead.spots}
            try:
                self.go(goal=lambda s: s in at, what=what)
            except Stuck:
                if not ready:
                    raise
                waiting |= {lead.name for lead in at.values()}
                continue
            lead = at.get(self.spot())
            if lead is None or self.busy() is not None:
                continue
            tried[lead.name] += 1
            if lead.hard:
                self.patch_up(AT_THEIR_BEST)
            before = {other.name for other in leads()}
            try:
                lead.look()
                self.see_through()
            except Stuck as e:
                self.say(str(e))                   # there are others
                known.setdefault(str(lead.name), [])
                continue
            waiting.clear()
            led_on = {other.name for other in leads()} - before           # to something that wasn't there before
            good_for = sorted(still if led_on else still - Counter(map(str, left())))
            if good_for or tried[lead.name] == TWICE or doubt(lead):
                known[str(lead.name)] = good_for
            if good_for:
                tried[lead.name] = TWICE
            self.milestone()
        return True
