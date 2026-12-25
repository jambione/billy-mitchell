"""Looking after everyone: healing without waste, and knowing when to turn back."""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Hashable, MutableMapping
from dataclasses import dataclass

from . import Skill, Weary, WipedOut

ENOUGH = 0.9                   # nobody with this share of their health needs healing between fights
UP_AND_ABOUT = 0.4             # anywhere at all, heal whoever is below this if there is something to heal with
FADING = 0.95                  # what a bad fight still counts for after another one that wasn't as bad


@dataclass(frozen=True)
class Health:
    who: Hashable
    hp: int
    full: int
    ill: bool = False          # poisoned, say: nothing heals them until they are cured of it

    @property
    def share(self) -> float:
        return self.hp / max(1, self.full)


@dataclass(frozen=True)
class Remedy:
    """One way to heal somebody: what it gives back, what it costs (in whatever is dear), and doing it."""
    points: int
    cost: float
    give: Callable[[], None]


class Caring(Skill):
    """Heal without waste, and know when to turn back."""

    name = "look after the party"

    careful = 0.0              # raise Weary when someone is below this share of their health and can't be healed
    where = ""                 # the place he is in, by any name, and ...
    dangers: MutableMapping[str, float]        # ... by place, the most health a fight has cost anyone lately; the
    #                                            game keeps it for next time

    @abstractmethod
    def health(self) -> list[Health]:
        """Everyone's health."""

    @abstractmethod
    def remedies(self, who: Hashable) -> list[Remedy]:
        """Every way to heal somebody right here."""

    def cures(self, who: Hashable) -> list[Remedy]:
        """Every way to rid somebody of what ails them right here."""
        return []

    @abstractmethod
    def rest(self) -> None:
        """Go where everyone is put right, the fallen included."""

    def rested(self) -> bool:
        """Is there nothing a rest would do for anybody?"""
        return all(h.hp == h.full and not h.ill for h in self.health())

    def cure(self) -> None:
        """Rid everyone of what ails them, if there is anything here that does it."""
        for h in self.health():
            if h.ill and h.hp > 0 and (ways := self.cures(h.who)):
                min(ways, key=lambda r: r.cost).give()

    def patch_up(self, below: float, spend: float = 1e9) -> None:
        """Heal whoever is below this share of their health, or wouldn't survive another fight like the worst one
        here, as long as there is something to heal with that costs no more than `spend`. The worst off first; of
        the ways to do it, the one that gives about what is missing at the least cost."""
        danger = self.dangers.get(self.where, 0) + 1
        self.cure()

        def short(h: Health) -> bool:
            return 0 < h.hp < max(below * h.full, min(ENOUGH * h.full, danger)) and not h.ill
        for _ in range(60):
            hurt = sorted(filter(short, self.health()), key=lambda h: h.share)
            ways = [r for r in self.remedies(hurt[0].who) if r.cost <= spend] if hurt else []
            if not ways:
                return
            missing = hurt[0].full - hurt[0].hp
            min(ways, key=lambda r: r.cost + max(0, missing - r.points) / 4).give()

    def weary(self, below: float) -> bool:
        """Is anyone down, below this share of their health, or one bad fight away from falling? (Whoever even at
        their best wouldn't survive the worst fight here is no reason to stay home.)"""
        danger = self.dangers.get(self.where, 0) + 1
        return any(h.share < below or h.hp < danger <= ENOUGH * h.full for h in self.health())

    def be_careful(self, below: float, where: Hashable = "") -> None:
        """From here on somewhere dangerous (or, with 0, no longer)."""
        self.careful, self.where = below, str(where)

    def count_the_cost(self, before: list[Health]) -> None:
        """A fight is over that began with everyone like this: remember what one can cost around here. Raises
        WipedOut if nobody is left."""
        now = {h.who: h.hp for h in self.health()}
        worst = max((h.hp - now.get(h.who, h.hp) for h in before), default=0)
        self.dangers[self.where] = max(worst, round(FADING * self.dangers.get(self.where, 0), 1))
        if not any(now.values()):
            raise WipedOut

    def after_a_fight(self) -> None:
        """Patch everyone up; somewhere dangerous, say so if that isn't enough to go on."""
        self.patch_up(max(self.careful, UP_AND_ABOUT))
        if self.careful and self.weary(self.careful):
            raise Weary
