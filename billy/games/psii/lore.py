"""What a guide to Phantasy Star II means by its words: places, buildings, people and things.

Names are matched against the cartridge's own item list, which cuts them to ten letters ("CERAM KNFE"), so the
only things written down here are the ones the cartridge has no text for: which map is which place.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from ...knowledge.objectives import Objective, Vocabulary, closest, read_objectives
from .hands import NO, YES
from .rom import (CHARACTERS, CLONE_LAB, DARK_FORCE, DEZOLIS, HOUSE, MOTHER_BRAIN, NEIFIRST, NOAH, OVERWORLD, ROLF, TOWER,
                  Rom)

GUIDE = Path(__file__).resolve().parents[3] / "walkthrough" / "genesis" / "psii.md"

PASEO = 4

# Towns and other places with a single map.
PLACES = {
    "mota": OVERWORLD, "dezo": DEZOLIS, "dezolis": DEZOLIS,
    "paseo": PASEO, "arima": 5, "oputa": 6, "zema": 7, "kueri": 8, "piata": 9, "aukba": 0x0A, "zosa": 0x0B,
    "ryuon": 0x0C, "north bridge": 0x0E, "western bridge": 0x0F,
}

# Dungeons: floor -> maps. The first floor listed is the way in.
DUNGEONS: dict[str, dict[str, tuple[int, ...]]] = {
    "shure": {"F1": (0x17,), "F2": (0x18,), "F3": (0x19,), "F4": (0x1A,)},
    "nido": {"F1": (0x1B,), "F2": (0x1C,), "F3": (0x1D,)},
    "roron": {"F1": (0x23,), "B1": (0x22,), "B2": (0x20, 0x21), "B3": (0x1E, 0x1F)},
    "yellow dam": {"F1": (0x24,), "F2": (0x25,), "F3": (0x26,), "F4": (0x27,)},
    "red dam": {"F1": (0x29, 0x28), "F2": (0x2A,)},
    "blue dam": {"F1": (0x2B,), "F2": (0x2C,), "F3": (0x2D,), "F4": (0x2E,), "F5": (0x2F,)},
    "green dam": {"F1": (0x30,), "F2": (0x31,)},
    "bio-systems lab": {"F1": (0x33,), "B1": (0x32,), "F2": (0x34,), "F3": (0x35,)},
    "uzo": {"": (0x12,)},
    "climatrol": {**{f"F{n}": (0x35 + n,) for n in range(1, 9)}, "underwater": (0x13,)},
    "control tower": {"F1": (0x3E,), "F2": (0x3F,)},
    "crevice": {"B1": (0x16,), "B2": (0x15,), "B3": (0x14,)},
    "esper mansion": {"F1": (0x11,), "B1": (0x10,)},
    "skure": {"B1": (0x02,), "B2": (0x01,)},
    "menobe": {"F1": (0x48,), "F2": (0x49,), "F3": (0x4A,), "F4": (0x4B,)},
    "guaron": {f"F{n}": (m,) for n, m in enumerate((0x53, 0x54, 0x55, 0x58, 0x56, 0x59, 0x57, 0x5A, 0x5B, 0x5C, 0x5F,
                                                    0x5D, 0x60, 0x5E, 0x61, 0x62), 1)},
    "ikuto": {"F1": (0x52,), **{f"B{n}": (0x52 - n,) for n in range(1, 7)}},
    "naval": {f"F{n}": (0x42 + n,) for n in range(1, 6)},
    "noah": {"F1": (0x63,), "F2": (0x64,)},
}
_SHORT = {"bio lab": "bio-systems lab", "bio-systems": "bio-systems lab", "climatrol underwater": "climatrol"}

BUILDINGS = {
    "rolf's house": HOUSE, "rolf's home": HOUSE, "central tower": TOWER, "clone lab": CLONE_LAB,
}

# Things the guide talks about that are no items: a flag in the game's memory, a technique somebody teaches.
JET_SCOOTER, MUSIK = NO_ITEMS = "jet scooter", "musik"

# Things that stand on a map, by the id the cartridge gives them.
SLOTS = (29, 31, 33, 35)                   # the computers in the dams that take a card
BOSSES = {"neifirst": NEIFIRST, "dark force": DARK_FORCE, "mother brain": MOTHER_BRAIN}     # the others come to him
PIANO = 7
OPENED_BY_MUSIK = {36: (0x3F, PIANO)}      # a door, and the piano to play for it: where it stands and which thing it is
HANDS_OFF = {PIANO}                        # "do NOT touch it or else you will be sent back outside the tower"
ANSWERS = {NOAH[1]: (YES, NO)}             # what to say where "yes" to everything gets him nowhere: to Mother Brain


def place(name: str) -> int | str | None:
    """The map (a number) or the dungeon (its name) a heading or a phrase means. Floors are dropped."""
    low = re.sub(r"\s+[fb]\d+(?:-[fb]\d+)?$", "", name.strip().lower())
    low = _SHORT.get(low, low)
    return PLACES[low] if low in PLACES else low if low in DUNGEONS else None


def place_name(where: int | str | None) -> str:
    if isinstance(where, str):
        return where.title()
    return next((n.title() for n, m in PLACES.items() if m == where), f"map {where}")


def vocabulary(rom: Rom) -> Vocabulary:
    names = [(i, item.name) for i, item in enumerate(rom.items) if len(item.name) > 2]

    @lru_cache(maxsize=None)
    def thing(phrase: str) -> int | str | None:
        if phrase.lower() in NO_ITEMS:
            return phrase.lower()
        return closest(phrase, names, least=0.6 if " " in phrase else 0.85)

    def sold(what: int | str) -> bool:
        return isinstance(what, int) and rom.items[what].price > 0

    return Vocabulary(
        place=place, thing=thing,
        people={**{n.lower(): i for i, n in enumerate(CHARACTERS)}, "rudolf": 2},
        buildings=BUILDINGS, outdoors=lambda p: p in (OVERWORLD, DEZOLIS), leader=ROLF, home=PASEO, money="meseta",
        sold=sold, some=lambda what: 1 if rom.items[what].slot else 3)


def objectives(rom: Rom, guide: Path = GUIDE) -> list[Objective]:
    """The whole guide as things to do, from the first chapter of its walkthrough to the ending."""
    return read_objectives(guide.read_text(encoding="utf-8", errors="replace"), vocabulary(rom),
                           first=r"^a\. ", last=r"^watch the ending|^IV\.")


def thing_name(what: int | str, rom: Rom) -> str:
    return rom.items[what].name.title() if isinstance(what, int) else str(what).title()


def describe(o: Objective, rom: Rom) -> str:
    """An objective in a few plain words."""
    who = " and ".join(CHARACTERS[w] if isinstance(w, int) else str(w) for w in o.who)
    where = place_name(o.place)
    n = f"{o.count} × " if o.count > 1 else ""
    if o.kind in ("buy", "give", "sell", "get", "use"):
        item = thing_name(o.what, rom)
        return {"buy": f"Buy {n}{item} for {who} ({where})", "give": f"See that {who} has {n}{item}",
                "sell": f"Sell the {item}", "get": f"Get the {item} ({where})",
                "use": f"Use the {item} ({where})"}[o.kind]
    if o.kind == "explore":
        finds = ", ".join((f"{f.count} × " if f.count > 1 else "")
                          + (f"{f.money} meseta" if f.money else thing_name(f.thing, rom))
                          + (f" ({f.floor})" if f.floor else "") for f in o.finds)
        return (f"Clear {where}: {finds or 'nothing listed'}"
                + (f"; use {', '.join(thing_name(u, rom) for u in o.uses)}" if o.uses else "")
                + (f"; beat {' and '.join(o.bosses)}" if o.bosses else ""))
    return {
        "go": f"Get to {where}",
        "train": f"Train near {where} until {who} is level {o.what}",
        "earn": f"Earn {o.what} meseta",
        "rest": "Rest at a hospital",
        "save": "Save",
        "visit": {HOUSE: "Go home to Rolf's house", TOWER: "Go to the Central Tower",
                  CLONE_LAB: "Go to the Clone Lab"}.get(o.what, "Visit"),
        "join": f"Put {who} in the party" + (", nobody else" if o.count else ""),
    }[o.kind]
