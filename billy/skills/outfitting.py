"""Seeing that everybody wears the best there is, whether it was found, outgrown by someone else or is for sale, and
has something to heal with."""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Hashable, Iterable, Sequence

from .shopping import Shopping

PROVISIONS = 8                 # how many things to heal with everybody should have before it gets hard
THEIR_SHARE = 0.3              # and how much of the money that isn't needed for anything else may go into them
CURES = 2                      # how many things against poison and the like the party should have between them


class Outfitting(Shopping):
    """See that everybody wears the best there is: what was found, what someone else has outgrown, and what the money
    buys. Everybody gets something to heal with. What nobody needs any more is sold to make room, and what can't be
    replaced is kept safe."""

    name = "dress"

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def party(self) -> list[Hashable]:
        """Who is along."""

    @abstractmethod
    def gain(self, who: Hashable, thing: Hashable) -> float | None:
        """How much better off somebody would be wearing this instead of what they wear in its place. None if it is
        nothing for them to wear."""

    @abstractmethod
    def spare(self, who: Hashable) -> Sequence[Hashable]:
        """What somebody carries and doesn't wear, the least useful first."""

    @abstractmethod
    def hand_over(self, owner: Hashable, thing: Hashable, to: Hashable) -> None:
        """Give one of somebody's things to somebody else."""

    def on_sale(self, near: Hashable) -> Iterable[Hashable]:
        """What the shops around there have."""
        return ()

    def wanted(self, thing: Hashable) -> bool:
        """Will this still be needed for something?"""
        return False

    def heals(self, thing: Hashable) -> int:
        """How much health somebody gets back by using this up."""
        return 0

    def relieves(self, thing: Hashable) -> bool:
        """Does using this up rid somebody of what ails them?"""
        return False

    def outclassed(self, who: Hashable, thing: Hashable) -> bool:
        """Does somebody already wear something better in its place?"""
        gain = self.gain(who, thing)
        return gain is not None and gain < 0

    # --- what Billy does with it -----------------------------------------------------------------------
    def sort_out(self) -> None:
        """Put every bag in order after something was found or somebody joined."""
        self.dress()
        self.keep_safe()

    def keep_safe(self) -> None:
        """What can't be replaced goes to whoever leads: anybody else may leave one day, and take it along."""
        leader, *others = self.party()
        treasures = [(who, t) for who in others for t in self.spare(who) if not self.price(t)]
        if treasures:
            self.make_room(leader, len(treasures))
        for who, thing in treasures[:self.room(leader)]:
            self.hand_over(who, thing, leader)

    def dress(self) -> None:
        """Give what was found to whoever gains most by it, and put it on."""
        for _ in range(20):
            gain, owner, who, thing = max(
                ((self.gain(who, thing) or 0, owner, who, thing) for owner in self.party()
                 for thing in set(self.spare(owner)) for who in self.party() if who == owner or self.room(who)),
                key=lambda offer: offer[0], default=(0, None, None, None))
            if gain <= 0:
                return
            if owner != who:
                self.hand_over(owner, thing, who)
            self.wear(who, thing)

    def outfit(self, near: Hashable, keep: int = 0) -> bool:
        """Spend what can be spared (all but `keep`) on whatever makes somebody the most better off, again and again.
        True if anything was bought."""
        bought = False
        while offer := self._best_offer(near, keep):
            thing, who = offer
            if not self.stock_up(thing, who, 1, near):
                break
            bought = True
        return bought

    def lay_in(self, near: Hashable, keep: int = 0, finds: int = 0) -> None:
        """Something to heal with for everybody, and a cure or two, if there is money for it that isn't needed for
        anything better: what gives back the most, and only so much that there is room for as many `finds`."""
        for who in self.party():
            if useless := self.surplus(who, 0):
                self.part_with(who, useless)
        purse, party = THEIR_SHARE * self._to_spare(near, keep), self.party()
        cure = min((t for t in set(self.on_sale(near)) if self.relieves(t)), key=self.price, default=None)
        short = CURES - sum(map(self.relieves, (t for who in party for t in self.spare(who))))
        if cure is not None and 0 < short * self.price(cure) <= purse:
            roomiest = max(party, key=self.room)
            self.stock_up(cure, roomiest, min(short, self.room(roomiest)), near)
        full = max(h.full for h in self.health())

        def each(thing: Hashable) -> int:
            return min(PROVISIONS, int(max(0, purse) // (self.price(thing) * len(party))))
        thing = max((t for t in set(self.on_sale(near)) if self.heals(t) and each(t)),
                    key=lambda t: (each(t) * min(self.heals(t), full), -self.price(t)), default=None)
        if thing is None:
            return
        has = {who: sum(self.heals(t) > 0 for t in self.spare(who)) for who in party}
        takes = {who: max(0, min(each(thing) - has[who], self.room(who))) for who in party}
        while sum(self.room(who) - takes[who] for who in party) < finds and any(takes.values()):
            takes[min(party, key=lambda who: self.room(who) - takes[who] if takes[who] else 99)] -= 1
        for who in party:
            self.stock_up(thing, who, takes[who], near)

    def _to_spare(self, near: Hashable, keep: int) -> int:
        return self.money() - self.reserve(near) - keep

    def _best_offer(self, near: Hashable, keep: int) -> tuple[Hashable, Hashable] | None:
        purse, party = self._to_spare(near, keep), self.party()
        offers = [(self.gain(who, thing) or 0, -self.price(thing), i, who, thing)
                  for thing in set(self.on_sale(near)) if 0 < self.price(thing) <= purse for i, who in enumerate(party)]
        gain, _, _, who, thing = max(offers, key=lambda o: o[:3], default=(0, 0, 0, None, None))
        return (thing, who) if gain > 0 else None

    def sell(self, thing: Hashable) -> None:
        """Sell every one of these that nobody is using."""
        for who in self.party():
            if mine := [t for t in self.spare(who) if t == thing]:
                self.part_with(who, mine)

    def outgrown(self, thing: Hashable) -> bool:
        """Something to wear that would do nobody any good."""
        gains = [g for who in self.party() if (g := self.gain(who, thing)) is not None]
        return bool(gains) and max(gains) <= 0

    def surplus(self, who: Hashable, count: int) -> Sequence[Hashable]:
        # What can't be bought is there for a reason.
        spare = [t for t in self.spare(who) if self.price(t) and not self.wanted(t)]
        outgrown = [t for t in spare if self.outgrown(t)]
        rest = sorted((t for t in spare if not self.outgrown(t)), key=lambda t: self.heals(t) > 0 or self.relieves(t))
        return outgrown + rest[:max(0, count - self.room(who) - len(outgrown))]
