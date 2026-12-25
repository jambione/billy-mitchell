"""Reading a guide that marks what counts: "go in the cave and get the -=LANTERN=-!"

Such a guide has numbered chapters in boxes, steps with a star before them, and a sign on either side of whatever is worth
having. That tells more than any verb does. A chapter about a place says what is to be had there in a line of its own
("Treasure: Lantern, 1 Heart"), and who is waiting ("BOSS: ...").

As in `directions.py` nothing here knows any particular game, and reading is by rule.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Hashable, Iterator
from dataclasses import dataclass, field

from .objectives import BEAT, GET, GO, Objective

_CHAPTER = re.compile(r"^\s*\|\s*(\d+\.\s+.+?)\s*\|\s*$")
_STEP = re.compile(r"(?:^|\s\s|\|)\s*\*\s+(\S.*)")
_MARK = re.compile(r"-=\s*(.+?)\s*=-")
_BOSS = re.compile(r"^\s*boss:\s*(\S.*)", re.I)
_TREASURE = re.compile(r"^\s*treasures?:\s*(\S.*)", re.I)
_ALREADY = re.compile(r"\b(?:(?:be|make) sure (?:to|you) (?:have|buy)|handy to buy)\b", re.I)
_LATER = re.compile(r"\bdon't need to\b|\bdon't buy\b|\bnot? (?:necessary|needed) (?:right )?now\b", re.I)
_TAKE = r"\b(?:get|grab|buy|take|pick up)\b"


@dataclass
class Signs:
    """What a game calls what the guide talks about, in any spelling."""
    things: dict[str, Hashable]                              # what stands between the marks: what it is
    places: dict[str, Hashable] = field(default_factory=dict)        # what a chapter's heading is about
    bosses: dict[str, Hashable] = field(default_factory=dict)
    unmarked: dict[str, Hashable] = field(default_factory=dict)      # things that the guide forgets to mark
    several: frozenset[Hashable] = frozenset()               # those of which there is more than one


def read_signposts(text: str, signs: Signs, first: str, last: str) -> list[Objective]:
    """What a guide wants done, in order, from the chapter that matches `first` up to the one that matches `last`."""
    out: list[Objective] = []
    had: Counter[Hashable] = Counter()
    for heading, line, lines in _chapters(text, first, last):
        place, promised = _about(heading, signs.places), []

        def note(kind: str, at: int, what: Hashable = None, where: Hashable | None = place) -> None:
            if kind == GET:
                if had[what] and what not in signs.several:
                    return
                had[what] += 1
            out.append(Objective(kind, where, what=what, count=had[what] if kind == GET else 1, line=at, chapter=heading))
        for at, paragraph in _paragraphs(lines):             # before he goes there
            if place is not None and _ALREADY.search(paragraph):
                for what in _to_be_had(paragraph, signs):
                    note(GET, at, what, None)
        if place is not None:
            note(GO, line)
        before = Counter(had)
        for at, paragraph in _paragraphs(lines):
            if m := _BOSS.match(paragraph):
                if (boss := _in(m.group(1), signs.bosses)) is not None:
                    note(BEAT, at, boss)
            elif m := _TREASURE.match(paragraph):
                promised = [(at, what) for name in m.group(1).split(",") if (what := _in(name, signs.things)) is not None]
            elif paragraph.startswith("* "):
                for what in _to_be_had(paragraph, signs):
                    note(GET, at, what)
        for at, what in promised:                            # the steps don't always say when that is
            if had[what] == before[what]:
                note(GET, at, what)
    return out


def _to_be_had(paragraph: str, signs: Signs) -> Iterator[Hashable]:
    """The things a step is about, in the order it comes to them."""
    found = [(m.span(), _in(m.group(1), signs.things)) for m in _MARK.finditer(paragraph)]
    for name, what in signs.unmarked.items():
        if m := re.search(rf"{_TAKE}[^.!;]*?\b({re.escape(name)})\b", paragraph, re.I):
            found.append((m.span(1), what))
    found = [(at, what) for at, what in sorted(found, key=lambda f: f[0]) if what is not None and not _LATER.search(
        re.split(r"[.!:;]\s", paragraph[:at[0]])[-1] + re.split(r"[.!:;]\s|\)\s+(?=[A-Z])|$", paragraph[at[1]:])[0])]
    return iter(dict.fromkeys(what for _, what in found))


def _in(text: str, names: dict[str, Hashable]) -> Hashable | None:
    """What a text is about: the longest name in it counts, so that a Magic Boomerang isn't a Boomerang."""
    for name in sorted(names, key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I):
            return names[name]
    return None


def _about(heading: str, places: dict[str, Hashable]) -> Hashable | None:
    """The place whose name a heading begins with: "3. Before the Well" isn't about the well."""
    title = heading.split(".", 1)[1].strip().lower()
    return next((place for name, place in places.items() if re.match(rf"{re.escape(name.lower())}(?!\w)", title)), None)


def _chapters(text: str, first: str, last: str) -> Iterator[tuple[str, int, list[tuple[int, str]]]]:
    inside, heading, begins, lines = False, "", 0, []
    for n, line in enumerate(text.splitlines(), 1):
        if m := _CHAPTER.match(line):
            if inside:
                yield heading, begins, lines
            heading, begins, lines = m.group(1), n, []
            if inside and re.search(last, heading, re.I):
                return
            inside = inside or bool(re.search(first, heading, re.I))
        elif inside:
            lines.append((n, line))
    if inside:
        yield heading, begins, lines


def _paragraphs(lines: list[tuple[int, str]]) -> Iterator[tuple[int, str]]:
    """What belongs together, in one line. A star begins a new one, even right beside a map."""
    at, words = 0, []
    for n, line in lines:
        m = _STEP.search(line)
        if m or not line.strip() or _BOSS.match(line) or _TREASURE.match(line):
            if words:
                yield at, " ".join(words)
            at, words = n, ["* " + m.group(1).strip()] if m else [line.strip()] if line.strip() else []
        else:
            at = at if words else n
            words.append(line.strip())
    if words:
        yield at, " ".join(words)
