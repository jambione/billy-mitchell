"""Playing Phantasy Star II by the book (`skills/questing.py` does the playing; this fills in the game)."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

from ...knowledge.objectives import Objective
from ...skills import Stuck
from ...skills.questing import Questing
from ...skills.rehearsing import Copies
from ...skills.travelling import FIGHT
from . import hands as H
from . import lore
from .explorer import Explorer
from .fighter import Fighter
from .hands import Hands
from .memory import byte
from .rom import CHARACTERS, EVERY_TOWN_HAS, HOUSE, NEI, ROLF, Rom, Spot
from .world import World


class Adventure(Explorer, Questing):
    def __init__(self, session, folder: Path, say: Callable[[str], None] = print, copies: Copies | None = None,
                 todo: list[Objective] | None = None, rom: Rom | None = None) -> None:
        rom = rom or Rom.load()
        world = World(rom)
        hands = Hands(session, rom, world)
        super().__init__(hands, rom, world, Fighter(hands, copies), say)
        self.todo = lore.objectives(rom) if todo is None else todo
        self.keep_a_journal(folder)

    def close(self) -> None:
        if self.fighter.copies:
            self.fighter.copies.close()

    # --- the game as a whole ----------------------------------------------------------------------------
    def new_game(self) -> None:
        self.hands.reset()
        self.hands.wait(30)
        self.hands.free_to_walk()

    def save(self) -> bytes:
        return self.hands.save()

    def load(self, state: bytes) -> None:
        self.hands.load(state)
        self.hands.free_to_walk()

    def clock(self) -> int:
        return self.hands.frames

    def compose(self) -> None:
        if self.busy() == FIGHT:
            self.fight()
        self.hands.converse(answer=lambda _: None)

    def describe(self, o: Objective) -> str:
        return lore.describe(o, self.rom)

    # --- the party --------------------------------------------------------------------------------------
    def level(self, who: int) -> int | None:
        m = self.hands.now().member(who)
        return m.level if m else None

    def company(self, who: Iterable[int], only: bool) -> list[int]:
        """Rolf always comes, Nei won't be left behind, and there's room for four."""
        wanted = [ROLF, *(w for w in who if w != ROLF)]
        others = sorted((w for w in self.party() if w not in wanted), key=lambda w: w != NEI)
        return (wanted + [w for w in others if w == NEI or not only])[:4]

    def gather(self, who: Iterable[int]) -> None:
        who = list(who)
        if set(who) != set(self.party()):
            self.go_home(who)
        if missing := [CHARACTERS[w] for w in who if w not in self.party()]:
            raise Stuck(f"{' and '.join(missing)} didn't come along")

    # --- places and things the guide names --------------------------------------------------------------
    def call(self, place: int | str) -> str:
        return lore.place_name(place)

    def go_to(self, place: int | str) -> None:
        maps = self.maps(place)
        self.go(goal=lambda s: s[0] in maps, what=lore.place_name(place))

    def ground(self, place: int | str) -> set[Spot]:
        return super().ground(self.maps(place)[0])

    def home(self, place: int | str | None = None) -> int:
        return super().home(None if place is None else self.maps(place)[0])

    def visit(self, building: int) -> None:
        if building == HOUSE:
            self.go_home()
        else:
            self.enter(building)
            self.hands.converse(answer=lambda _: None)

    def holds(self, who: int, item: int | str) -> int:
        if item == lore.JET_SCOOTER:
            return byte(self.hands.ram, 0xC716)
        if item == lore.MUSIK:
            return self.hands.now().member(who).plays_piano
        return super().holds(who, item)

    def fetch(self, thing: int | str, place: int | str) -> None:
        """First try whoever has a house of their own: towns have one kind of door for everything else."""
        for m in self.maps(place):
            for kind in {e.kind for e in self.world.map(m).events} - set(EVERY_TOWN_HAS):
                for first in (H.NO, H.YES):                    # what they offer first may not be what he came for
                    if not self.have(thing):
                        self.enter(kind)
                        self.hands.converse(H.in_turn(first))
        super().fetch(thing, place)
        if thing == lore.JET_SCOOTER:
            self.go(goal=self.world.aboard, what="the Jet Scooter")

    def have_ready(self, things: Iterable[int]) -> None:
        self.keys = tuple(things)
