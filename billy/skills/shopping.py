"""Getting what's needed, for whoever needs it."""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Hashable, Sequence

from .training import Training


class Shopping(Training):
    """Get what's needed for whoever needs it: earn the money if there isn't enough, and sell what has been outgrown
    if there is no room."""

    name = "shop"

    @abstractmethod
    def money(self) -> int:
        """What's in the purse."""

    @abstractmethod
    def price(self, thing: Hashable) -> int:
        """What one costs (0: it can't be bought)."""

    @abstractmethod
    def holds(self, who: Hashable, thing: Hashable) -> int:
        """How many of a thing somebody carries."""

    @abstractmethod
    def room(self, who: Hashable) -> int:
        """How many more things somebody can carry."""

    @abstractmethod
    def buy(self, thing: Hashable, who: Hashable, count: int = 1) -> None:
        """Buy some at the nearest shop that has it."""

    def reserve(self, near: Hashable) -> int:
        """What has to stay in the purse whatever is for sale: the price of a night's rest there, say."""
        return 0

    def wear(self, who: Hashable, thing: Hashable, count: int = 1) -> None:
        """Put something on that was just bought, if it is something to put on."""

    def surplus(self, who: Hashable, count: int) -> Sequence[Hashable]:
        """What somebody could do without to have room for `count` more things: whatever has been outgrown, and as
        much of the rest as it takes, the least useful first."""
        return ()

    def part_with(self, who: Hashable, things: Sequence[Hashable]) -> None:
        """Sell some of what somebody carries."""

    def make_room(self, who: Hashable, count: int) -> bool:
        """See that somebody can carry `count` more things. False if they can't, whatever is sold."""
        if self.room(who) < count and (useless := self.surplus(who, count)):
            self.part_with(who, useless)
        return self.room(who) >= count

    def stock_up(self, thing: Hashable, who: Hashable, count: int, near: Hashable) -> int:
        """See that somebody gets this many more, as far as they can carry them. Returns how many they got."""
        if count > 0 and not self.make_room(who, count):
            self.say("      there is no room for all of it")
            count = self.room(who)
        if count > 0:
            self.earn(self.price(thing) * count + self.reserve(near), near)
            self.buy(thing, who, count)
            self.wear(who, thing, count)
            self.milestone()
        return max(0, count)

    def earn(self, amount: int, near: Hashable) -> None:
        """Fight near a place until there is this much in the purse."""
        if self.money() < amount:
            self.train(lambda: self.money() >= amount, near, f"earning {amount}", after="money")
