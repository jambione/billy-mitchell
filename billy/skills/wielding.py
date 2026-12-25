"""Using the right item: a bomb for the cracked wall, a candle for the bush, an arrow for whoever laughs at the sword.

Which item is the right one he works out like everything else: on copies of the game he takes it in hand, uses it, and
looks whether that did it. What the guide says is tried first, and what has worked once on something of a kind is what he
goes for the next time. Of several that do it he takes the one that costs him least: time, health, and what it uses up,
so bombs are for what nothing else opens. Changing what he has in his hands takes time as well, so he does it only if he
has to.

If nothing he has will do and it is known what would, he says so by name (`Lacks`), and whoever plans goes and gets it.
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Hashable, Iterable
from dataclasses import asdict, dataclass, field
from typing import Any, NamedTuple

from . import Stuck
from .rehearsing import Rehearsing, Take


class Lacks(Stuck):
    """He knows what it would take, and hasn't got it."""

    def __init__(self, what: str, items: tuple[str, ...]) -> None:
        super().__init__(what)
        self.items = items


class Item(NamedTuple):
    """Something he has with him."""
    name: str
    left: int | None = None    # how often he can still use it. None: as often as he likes
    price: float = 0.0         # what using it once uses up, in frames it takes to come by another one


class Use(NamedTuple):
    """One way of using one of them on something."""
    item: str
    on: Any
    how: Hashable = None       # from which side, say, or when


class Used(NamedTuple):
    """How that went."""
    worked: bool
    cost: float                # frames, and losses as frames
    now: Any


@dataclass
class Knack:
    """What he has found out about what works on what. Keep it between sessions."""
    works: dict[str, dict[str, float]] = field(default_factory=dict)       # kind of thing -> item -> what it cost him
    in_vain: dict[str, list[str]] = field(default_factory=dict)            # ... -> items that did nothing

    written = asdict

    @classmethod
    def read(cls, written: dict) -> Knack:
        return cls(**written)

    def did(self, kind: str, item: str, cost: float) -> None:
        self.works.setdefault(kind, {})[item] = cost
        if item in self.in_vain.get(kind, ()):
            self.in_vain[kind].remove(item)

    def did_nothing(self, kind: str, item: str) -> None:
        """Once it has worked, it isn't the item's fault."""
        if item not in self.works.get(kind, ()) and item not in (vain := self.in_vain.setdefault(kind, [])):
            vain.append(item)


class Wielding(Rehearsing):
    """Use the right item for what is in front of him, and spare what runs out."""

    name = "use the right item"
    knack: Knack

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def look(self) -> Any:
        """How the game stands."""

    @abstractmethod
    def items(self, now: Any) -> Iterable[Item]:
        """What he has with him that can be used."""

    @abstractmethod
    def in_hand(self, now: Any) -> Iterable[str]:
        """What he can use right now, without a menu."""

    @abstractmethod
    def take_in_hand(self, item: str) -> None:
        """Get it out, by the menu or whatever it takes."""

    @abstractmethod
    def use(self, item: str, on: Any, how: Hashable) -> None:
        """Use what he has in his hands on this, and wait until it has done what it does."""

    @abstractmethod
    def kind(self, on: Any) -> str:
        """What sort of thing that is: what works on one of a kind works on the others."""

    @abstractmethod
    def worked(self, on: Any, now: Any) -> bool:
        """Is it open, gone, beaten, or whatever he wanted?"""

    def ways(self, item: str, on: Any) -> Iterable[Hashable]:
        """The ways of using it on that worth trying."""
        return (None,)

    def said_to_work(self, kind: str) -> Iterable[str]:
        """The items that work on it as far as the guide or anybody says, whether he has them or not."""
        return ()

    def losses(self, began: Any, now: Any) -> float | None:
        """What it has cost him besides time and what it used up, in frames: health, say. None: he mustn't do that."""
        return 0.0

    # --- what Billy does with it -----------------------------------------------------------------------
    def play(self, line: Any) -> Any:
        """He may have other skills that rehearse, and what they play isn't this."""
        return self.try_out(line) if isinstance(line, Use) else super().play(line)

    def worth(self, outcome: Any) -> Any:
        return (outcome.worked, -outcome.cost) if isinstance(outcome, Used) else super().worth(outcome)

    def wield(self, item: str) -> None:
        """See that he has it in his hands."""
        if item not in self.in_hand(self.look()):
            self.take_in_hand(item)

    def try_out(self, line: Use) -> Used:
        """Use it, and see."""
        began, before = self.look(), len(self.stage.pressed)
        price = next((i.price for i in self.items(began) if i.name == line.item), 0.0)
        self.wield(line.item)
        self.use(line.item, line.on, line.how)
        now = self.look()
        losses = self.losses(began, now)
        return Used(losses is not None and self.worked(line.on, now),
                    price + sum(frames for frames, _ in self.stage.pressed[before:]) + (losses or 0.0), now)

    def fitting(self, kind: str, now: Any) -> list[str]:
        """What he has, the most promising first: what has worked, what is said to, what he hasn't tried, and last what
        did nothing. A fight can use it to decide which blows are worth a thought."""
        return [item for group in self._groups(kind, now) for item in group]

    def _groups(self, kind: str, now: Any) -> list[list[str]]:
        has = sorted((i for i in self.items(now) if i.left != 0), key=lambda i: i.price)
        works, vain = self.knack.works.get(kind, {}), self.knack.in_vain.get(kind, ())
        said = set(self.said_to_work(kind))
        groups: list[list[str]] = [[], [], [], []]
        for item, *_ in has:
            groups[0 if item in works else 3 if item in vain else 1 if item in said else 2].append(item)
        return groups

    def deal_with(self, on: Any) -> Used | None:
        """Use whatever does it at the least cost. None: nothing was left to do. Raises Lacks if he knows what it would
        take and hasn't got it, or Stuck."""
        now, kind = self.look(), self.kind(on)
        if self.worked(on, now):
            return None
        for items in self._groups(kind, now):
            if take := self._best(items, on, kind):
                return self.do(take)
        has = {item.name for item in self.items(now) if item.left != 0}
        known = {*self.knack.works.get(kind, ()), *self.said_to_work(kind)}
        if missing := tuple(sorted(known - has)):
            raise Lacks(f"the {kind} takes the {' or the '.join(missing)}", missing)
        raise Stuck(f"nothing he has does anything to the {kind}")

    def _best(self, items: list[str], on: Any, kind: str) -> Take | None:
        """The cheapest way that works with any of these, and a note of how every item did."""
        lines = [(None, Use(item, on, how)) for item in items for how in self.ways(item, on)]
        takes = list(self.rehearse(lines, "try_out")) if lines else []
        good = [take for take in takes if take.outcome.worked]
        for item in items:
            cost = min((take.outcome.cost for take in good if take.line.item == item), default=None)
            if cost is None:
                self.knack.did_nothing(kind, item)
            else:
                self.knack.did(kind, item, cost)
        return min(good, key=lambda take: take.outcome.cost, default=None)
