"""Playing Metroid by the book: `skills/guidebook.py` follows the guide, and this knows how to do what it says.

The guide says what to find and in which order, the cartridge says where it lies, and Samus gets it (`travels.py`).
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from ...knowledge.objectives import BEAT, GET, GO, Objective
from ...skills.guidebook import Following
from ...skills.rehearsing import Copies
from ...skills.ways import Ways
from . import lore
from .lairs import Challenger
from .rom import ENERGY_TANK, MISSILES, Rom
from .samus import Pad, Supplies

FIT, MORE = 90, 40                         # the energy to have after something has gone wrong, and more every time
AT_LEAST, RESERVE = 60, 1.5                # the energy she sets out with in any case, and how much more of everything than
#                                            it took last time


class Adventure(Following):
    """Whoever plays Metroid by the guide."""

    def __init__(self, session, folder: Path, say: Callable[[str], None] = print, copies: Copies | None = None,
                 todo: list[Objective] | None = None, rom: Rom | None = None) -> None:
        self.rom = rom or Rom.load()
        self.pad = Pad(session)
        self.samus = Challenger(self.pad, self.rom, copies, say, self.milestone)
        self.say = say
        self.todo = lore.objectives(self.rom) if todo is None else todo
        self.keep_a_journal(folder)
        self.samus.ways = Ways(self.journal.folder / "ways")

    def close(self) -> None:
        if self.samus.copies:
            self.samus.copies.close()

    # --- the game as a whole ----------------------------------------------------------------------------
    def new_game(self) -> None:
        self.pad.reset()
        self.samus.wait_until(lambda now: now.playing and now.grounded)

    def save(self) -> bytes:
        return self.pad.save()

    def load(self, state: bytes) -> None:
        self.pad.load(state)

    def clock(self) -> int:
        return self.pad.frames

    def describe(self, o: Objective) -> str:
        return lore.describe(o)

    def turn_to(self, o: Objective, afresh: bool) -> None:
        self.samus.patience = 1

    def can_do_without(self, o: Objective) -> bool:
        """There are more tanks on Zebes than she needs."""
        return o.kind == GET and o.what not in lore.GEAR

    def may_leave_out(self, o: Objective) -> bool:
        return o.kind in (GO, GET) and not lore.needed(o)

    def what_helps(self, o: Objective, trouble: str, left_out: list[Objective]) -> list[Objective]:
        """What makes her stronger rather than what lets her carry more, and what is close by."""
        here = self.samus.look().area
        return sorted(left_out[::-1], key=lambda m: (m.what == MISSILES, m.place != here, m.what == ENERGY_TANK))

    def hard(self, o: Objective) -> bool:
        return o.kind in (GO, BEAT)

    def used_up(self) -> tuple[int, int]:
        return self.samus.lost, self.samus.fired

    def _provisions(self, ahead: Sequence[float] | None, o: Objective) -> Supplies | None:
        """Enough for what this one and those `ahead` of it took last time, with a reserve. None: she doesn't know."""
        took = self.journal.took.get(self._key(o))
        if took is None or ahead is None:
            return None
        energy, missiles = (RESERVE * (a + b) for a, b in zip(took, ahead))
        return Supplies(int(AT_LEAST + energy), int(missiles))

    def _on_the_way(self, o: Objective) -> Supplies | None:
        """What to have at a lift: enough until she comes to the next one."""
        return self._provisions(self.ahead(lambda o: o.kind == GO), o)

    def put_right(self, trouble: list[str], safe: bytes) -> bytes:
        """Back to before it went wrong, and off again better supplied and with more patience."""
        self.say(f"      that didn't work: {trouble[-1]}")
        self.load(safe)
        self.samus.patience = 1 + len(trouble)
        now = self.samus.look()
        self.samus.refill(Supplies(max(FIT, now.energy + MORE * len(trouble)), now.room_for))
        return self.save()

    # --- the kinds of objective ------------------------------------------------------------------------
    def _go(self, o: Objective) -> None:
        self.samus.travel(o.place, self._on_the_way(o))

    def _get(self, o: Objective) -> None:
        things = {"{},{}".format(*thing.room): thing for thing in lore.sought(o, self.rom)}
        if o.what in lore.GEAR:
            has = lore.Has(lore.GEAR[o.what])
        else:                                                # one of the tanks that she doesn't have yet
            had = self.samus.look().taken
            things = {name: things[name] for name in self.which(o, things) if lore.tank(things[name]) not in had}
            has = lore.Has(tanks=frozenset(map(lore.tank, things.values())))
        if not things or has(self.samus.look()):
            return
        self.samus.travel(o.place, self._on_the_way(o))
        got = self.samus.fetch(things.values(), has)
        if o.what not in lore.GEAR:
            self.it_was(o, "{},{}".format(*got.room))

    def _beat(self, o: Objective) -> None:
        self.samus.travel(o.place, self._on_the_way(o))
        self.samus.face(lore.WHO[o.what], o.what, self._provisions((0, 0), o))

    def _leave(self, o: Objective) -> None:
        self.samus.escape()
