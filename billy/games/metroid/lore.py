"""What a guide to Metroid means by its words, and what the guide leaves unsaid."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from ...knowledge.directions import Names, read_directions
from ...knowledge.objectives import BEAT, GET, GO, LEAVE, Objective
from ...knowledge.rtf import is_rtf, plain
from .memory import (HAS_BALL, HAS_BOMBS, HAS_HIGH_JUMP, HAS_ICE_BEAM, HAS_LONG_BEAM, HAS_SCREW_ATTACK, HAS_VARIA,
                     HAS_WAVE_BEAM, KRAID_HIMSELF, RIDLEY_HIMSELF, THE_BRAIN, Now)
from .rom import (BOMB, BRINSTAR, ENERGY_TANK, HIGH_JUMP, ICE_BEAM, KRAID, LONG_BEAM, MISSILES, MORPH_BALL, NORFAIR,
                  POWER_UPS, RIDLEY, SCREW_ATTACK, TOURIAN, VARIA, WAVE_BEAM, Rom, Room, Thing)

GUIDE = Path(__file__).resolve().parents[3] / "walkthrough" / "NES" / "Metroid.rtf"

THE_KRAID, THE_RIDLEY, MOTHER_BRAIN = "Kraid", "Ridley", "Mother Brain"
WHO = {THE_KRAID: KRAID_HIMSELF, THE_RIDLEY: RIDLEY_HIMSELF, MOTHER_BRAIN: THE_BRAIN}
GEAR = {MORPH_BALL: HAS_BALL, BOMB: HAS_BOMBS, LONG_BEAM: HAS_LONG_BEAM, HIGH_JUMP: HAS_HIGH_JUMP, VARIA: HAS_VARIA,
        SCREW_ATTACK: HAS_SCREW_ATTACK, ICE_BEAM: HAS_ICE_BEAM, WAVE_BEAM: HAS_WAVE_BEAM}
NEEDED = {MORPH_BALL, BOMB}                # the map says so: without them there is no way to Kraid or to Ridley ...
NEEDED_FIRST = MISSILES, BRINSTAR, 1       # ... and none without missiles, but one tank will do
NAMES = Names(
    things={**{name: name for name in POWER_UPS}, "Morph Ball": MORPH_BALL},
    places={"Brinstar": BRINSTAR, "Norfair": NORFAIR, "Kraid's Hideout": KRAID, "Ridley's Hideout": RIDLEY,
            "Tourian": TOURIAN},
    bosses={name: name for name in (THE_KRAID, THE_RIDLEY, MOTHER_BRAIN)},
    counted={"missile": MISSILES}, start=BRINSTAR)


def objectives(rom: Rom, guide: Path = GUIDE) -> list[Objective]:
    """The whole guide as things to do, from landing on Zebes to leaving it. Of the tanks there are several in every area:
    `count` says how many of them she should have found by then."""
    text = guide.read_text(encoding="utf-8", errors="replace")
    there_are = Counter((t.what, t.area) for t in rom.things)
    had: Counter[tuple[str, str]] = Counter()
    out: list[Objective] = []
    for o in read_directions(plain(text) if is_rtf(text) else text, NAMES, first=r"^3\.1", last=r"^3\.6"):
        if o.kind != GET or o.what in GEAR:
            out.append(o)
            continue
        for _ in range(min(o.count, there_are[o.what, o.place] - had[o.what, o.place])):
            had[o.what, o.place] += 1
            out.append(replace(o, count=had[o.what, o.place]))
    return out


@dataclass(frozen=True)
class Has:
    """Does she have a certain piece of gear, or any of the tanks in some rooms?"""
    gear: int = 0
    tanks: frozenset[tuple[int, Room]] = frozenset()

    def __call__(self, now: Now) -> bool:
        return now.has(self.gear) if self.gear else not self.tanks.isdisjoint(now.taken)


def tank(thing: Thing) -> tuple[int, Room]:
    """What the game calls it when it has been taken."""
    return POWER_UPS.index(thing.what), thing.room


def sought(o: Objective, rom: Rom) -> list[Thing]:
    """What an objective to get something can be about."""
    return [t for t in rom.things if (t.what, t.area) == (o.what, o.place)]


def needed(o: Objective) -> bool:
    """Is there no way through the planet without this?"""
    return o.kind == GET and (o.what in NEEDED or (o.what, o.place, o.count) == NEEDED_FIRST)


def describe(o: Objective) -> str:
    """An objective in a few plain words."""
    if o.kind == GET:
        return f"Find the {o.what}" + ("" if o.what in GEAR else f" no. {o.count}") + f" ({o.place})"
    return {GO: f"Get to {o.place}", BEAT: f"Beat {o.what}", LEAVE: "Get out before it all blows up"}[o.kind]
