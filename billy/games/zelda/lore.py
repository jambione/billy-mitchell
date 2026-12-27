"""What a guide to The Legend of Zelda means by its words, and what the guide leaves unsaid."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ...knowledge.objectives import BEAT, GET, GO, LEAVE, Objective
from ...knowledge.signposts import Signs, read_signposts
from .rom import (ARROW, BAIT, BLUE_CANDLE, BLUE_RING, BOMBS, BOOK, BOOMERANG, BOW, BRACELET, FIRST, FLUTE, HEART_CONTAINER, LADDER,
                  LETTER, LEVELS, MAGIC_BOOMERANG, MAGIC_KEY, MAGIC_SHIELD, MAGIC_SWORD, RAFT, RED_CANDLE, RED_RING,
                  SECOND, SILVER_ARROW, SWORD, TRIFORCE, WAND, WHITE_SWORD)

GUIDE = Path(__file__).resolve().parents[3] / "walkthrough" / "NES" / "zelda"

THINGS = {"Wooden Sword": SWORD, "Bombs": BOMBS, "Heart": HEART_CONTAINER, "Letter": LETTER, "Blue Candle": BLUE_CANDLE,
          "Magic Shield": MAGIC_SHIELD, "White Sword": WHITE_SWORD, "Blue Ring": BLUE_RING, "Arrow": ARROW, "Bow": BOW,
          "Boomerang": BOOMERANG, "Magic Boomerang": MAGIC_BOOMERANG, "Raft": RAFT, "Stepladder": LADDER,
          "Magic Sword": MAGIC_SWORD, "Bracelet": BRACELET, "Flute": FLUTE, "Magic Wand": WAND, "Bait": BAIT,
          "Red Candle": RED_CANDLE, "Magic Book": BOOK, "Magic Key": MAGIC_KEY, "Red Ring": RED_RING,
          "Silver Arrow": SILVER_ARROW, "Silver Arrows": SILVER_ARROW, "Triforce": TRIFORCE}
CALLED = {what: name for name, what in THINGS.items()} | {HEART_CONTAINER: "Heart Container", SILVER_ARROW: "Silver Arrow"}
NUMBERS = "One Two Three Four Five Six Seven Eight Nine".split()
BOSSES = ("Aquamentus", "Dodongo", "Manhandla", "Gleeok", "Digdogger", "Gohma", "Ganon")
SIGNS = Signs(things=THINGS, bosses={name: name for name in BOSSES},
              unmarked={"wooden sword": SWORD, "fourth heart": HEART_CONTAINER, "Magic Book": BOOK, "letter": LETTER,
                        "Blue Candle": BLUE_CANDLE, "Arrows": ARROW, "bait": BAIT},
              several=frozenset({HEART_CONTAINER, TRIFORCE, BAIT}))

CHAPTERS = {FIRST: (r"^1\.", r"^13\."), SECOND: (r"^13\.", r"^28\.")}         # from which one to which


def place_of(quest: int, level: int) -> int:
    """An objective is in a dungeon, and that has the same number in both quests: 1 to 9, and 11 to 19 in the second."""
    return 10 * (quest - 1) + level


# Without these there is no way to the end: the map says so, or somebody who can't be beaten without.
NEEDED = {SWORD, BOMBS, BLUE_CANDLE, BOW, ARROW, RAFT, LADDER, FLUTE, BAIT, SILVER_ARROW, TRIFORCE}


def objectives(guide: Path = GUIDE, quests: tuple[int, ...] = (FIRST, SECOND)) -> list[Objective]:
    """The guide as things to do, from the first cave to Zelda's, and once more from the first cave of the second quest."""
    return [o for quest in quests for o in _of_quest(guide.read_text(encoding="utf-8", errors="replace"), quest)]


def _of_quest(guide: str, quest: int) -> list[Objective]:
    first, last = CHAPTERS[quest]
    todo = read_signposts(guide, replace(SIGNS, places={f"Level {number}": place_of(quest, level) for number, level
                                                        in zip(NUMBERS, LEVELS)}), first, last)
    out = []
    for o in todo:
        if o.what == TRIFORCE and o.place == place_of(quest, LEVELS[-1]):     # that one Ganon has, and it ends with Zelda
            o = Objective(LEAVE, o.place, line=o.line, chapter=o.chapter)
        out.append(o)
    return out


def describe(o: Objective) -> str:
    """An objective in a few plain words."""
    again = ", second quest" if o.place and o.place > LEVELS[-1] else ""
    level = f"level {o.place % 10}{again}" if o.place else ""
    where = f" ({level})" if level else ""
    if o.kind == GET:
        if o.what == TRIFORCE:
            return f"Take the Triforce piece of {level}"
        return f"Get the {CALLED[o.what]}" + (f" no. {o.count}" if o.what == HEART_CONTAINER else "") + where
    return {GO: f"Get into {level}", BEAT: f"Beat {o.what}{where}", LEAVE: f"Rescue Zelda{again}"}[o.kind]
