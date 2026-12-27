"""Reading a guide that tells its way in whole sentences: "cross the next corridor to find two Missile Tanks".

Most of such a book is about how to get there, and that Billy works out for himself. What counts is what there is to be
had, who is to be beaten and which part of the world comes next, in the order the book comes to it. That makes a list
of `Objective`s that can be checked against the game.

As in `objectives.py` nothing here knows any particular game, and reading is by rule: a thing is to be had where a verb
right before it says so ("find", "pick up", "locate"), and not where it is only talked about ("the room where you found
the Ice Beam", "blast the door with five missiles").
"""
from __future__ import annotations

import re
from collections.abc import Hashable
from dataclasses import dataclass, field

from .objectives import BEAT, GET, GO, LEAVE, Objective, Section

_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}

_HAVE = r"find(?! yourself)|locate|grab|pick up|collect|come across|reveals?|reach|score|discover"
_NOT = (r"found|gained|got|grabbed|led|leading back|left|need|use|using|with|freeze|activate|have|had|equip|equipped|"
        r"without|lose|like")
_VERB = re.compile(rf"\b(?:(?P<have>{_HAVE})|(?P<nope>{_NOT}))\b", re.I)
_CLAUSE = re.compile(r"[,;:()]|\bthen\b|\bbut\b")
_MAYBE = re.compile(r"^if\b|\bif you (?:want|like|don't|haven't)\b|\b(?:optional|don't bother|never mind)\b", re.I)
_PLANS = re.compile(r"\bwe(?:'ll| will| won't| can| travel)?\b|\bfor us to\b|\bbefore\b.*\btravel\b", re.I)
_ARRIVE = r"(?:reach|enter|now in|back in|back to|up to|down to|begins? in)"
_ON_THE_WAY = re.compile(r"\b(?:leading|leads|led|heading)\b[^,.;]*$", re.I)
_BOSS = re.compile(r"^\s*(?:[\w]+[- ])?boss:\s*(.+?)\s*$", re.I)
_ESCAPE = re.compile(r"\bto escape\b", re.I)


@dataclass
class Names:
    """What a game calls what the guide talks about, each as it is written there."""
    things: dict[str, Hashable]                              # "Missile Tank": what it is
    places: dict[str, Hashable]                              # the parts of its world
    bosses: dict[str, Hashable]
    counted: dict[str, Hashable] = field(default_factory=dict)       # what is meant only with a number: "two missiles"
    start: Hashable | None = None                            # where it begins


class Teller:
    """Reads a guide sentence by sentence, keeping track of which part of the world it is in."""

    def __init__(self, names: Names) -> None:
        self.names, self.here = names, names.start
        self._things = _any_of(names.things, plural=True)
        self._counted = _any_of(names.counted, plural=True)
        self._places = re.compile(rf"\b{_ARRIVE}\s+(?:the\s+|to\s+)?(?:{_either(names.places)})\b", re.I)
        self._place = re.compile(rf"\b(?:{_either(names.places)})\b")

    def read(self, chapters: list[Section]) -> list[Objective]:
        out: list[Objective] = []
        for chapter in chapters:
            for part in _paragraphs(chapter):
                if m := _BOSS.match(part.text[0][1]):
                    if (boss := _named(m.group(1), self.names.bosses)) is not None:
                        out.append(Objective(BEAT, self.here, what=boss, line=part.line, chapter=part.chapter))
                    continue
                for line, s in part.sentences():
                    out += self._sentence(s, line, part.chapter)
        return out

    def _sentence(self, s: str, line: int, chapter: str) -> list[Objective]:
        """What comes after a place in the sentence is there, and what comes before it isn't yet."""
        there: list[tuple[int, Hashable]] = []
        if not _PLANS.search(s):
            there = [(m.start(), self.names.places[_as_written(self._place.search(m.group(0)).group(0), self.names.places)])
                     for m in self._places.finditer(s) if not _ON_THE_WAY.search(s[:m.start()])]
        had = [] if _MAYBE.search(s) else self._to_be_had(s)
        out: list[Objective] = []
        for _, place, thing, count in sorted([(at, place, None, 1) for at, place in there] + [
                (at, None, thing, count) for at, thing, count in had], key=lambda found: found[0]):
            if place is None:
                out.append(Objective(GET, self.here, what=thing, count=count, line=line, chapter=chapter))
            elif place != self.here:
                self.here = place
                out.append(Objective(GO, place, line=line, chapter=chapter))
        if _ESCAPE.search(s):
            out.append(Objective(LEAVE, self.here, line=line, chapter=chapter))
        return out

    def _to_be_had(self, s: str) -> list[tuple[int, Hashable, int]]:
        """What a sentence says there is to be had: where in the sentence, what, and how many."""
        out, start = [], 0
        for end in [m.start() for m in _CLAUSE.finditer(s)] + [len(s)]:
            clause, verb = s[start:end], None
            for m in sorted([*_VERB.finditer(clause), *self._things.finditer(clause), *self._counted.finditer(clause)],
                            key=lambda m: m.start()):
                if m.re is _VERB:
                    verb = m
                    continue
                known = self.names.things if m.re is self._things else self.names.counted
                count = _NUMBERS.get((m.group("number") or "").lower(), 1)
                if verb is not None and verb.group("have") and (count > 1 or m.re is self._things):
                    out.append((start + m.start(), known[_as_written(m.group("name"), known)], count))
            start = end
        return out


def _either(names: dict[str, Hashable]) -> str:
    return "|".join(map(re.escape, sorted(names, key=len, reverse=True))) or "(?!)"


def _any_of(names: dict[str, Hashable], plural: bool) -> re.Pattern[str]:
    """A name as it is written, perhaps with a number a few words before it: "two more Missile Tanks"."""
    numbers = "|".join(_NUMBERS)
    return re.compile(rf"\b(?:(?P<number>{numbers}|{numbers.title()})\s+(?:\w+\s+)?)?(?P<name>{_either(names)})"
                      rf"{'(?:e?s)?' if plural else ''}\b")


def _as_written(name: str, names: dict[str, Hashable]) -> str:
    return next(n for n in names if n.lower() == name.lower())


def _named(text: str, names: dict[str, Hashable]) -> Hashable | None:
    return next((what for name, what in names.items() if name.lower() in text.lower()), None)


def _paragraphs(chapter: Section) -> list[Section]:
    """What belongs together: up to the next empty line. The heading of a fight stands for itself."""
    out: list[Section] = []
    new = True
    for n, t in chapter.text:
        if not t.strip():
            new = True
            continue
        if new or _BOSS.match(t):
            out.append(Section(chapter.heading, n, chapter.chapter))
        out[-1].text.append((n, t))
        new = bool(_BOSS.match(t))
    return out


def chapters(text: str, first: str, last: str) -> list[Section]:
    """The chapters of a guide from the one whose heading matches `first` up to the one that matches `last`, for guides
    that number them: "(3.1  THE FIRST CAVE)" in a line of its own."""
    out: list[Section] = []
    inside = False
    for n, line in enumerate(text.splitlines(), 1):
        m = re.search(r"\((\d+\.\d+)\s+([^()]+(?:\([^()]*\)[^()]*)?)\)", line)
        if m and re.search(r"[-=:.]{2,}|^\W*\(", line):
            heading = f"{m.group(1)} {m.group(2).strip()}"
            inside = (inside or bool(re.search(first, heading, re.I))) and not re.search(last, heading, re.I)
            if inside:
                out.append(Section(heading, n, heading))
        elif inside:
            out[-1].text.append((n, line))
    return out


def read_directions(text: str, names: Names, first: str, last: str) -> list[Objective]:
    """A guide's objectives in order, from the chapter that matches `first` up to the one that matches `last`."""
    return Teller(names).read(chapters(text, first, last))
