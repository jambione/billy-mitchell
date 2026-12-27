"""Reading a walkthrough as a list of things to do.

`guide.py` mines a guide for hints. This module reads one the way a player with the book on their lap does: place
by place, picking out what the text says to DO there (buy this for them, fight until that level, rest, open these
chests) and leaving the talk. The result is an ordered list of `Objective`s that a game can carry out and, more
importantly, check: each one is a statement about the game's state, not about buttons.

Nothing here knows any particular game. The game supplies a `Vocabulary`: what its places, people and things are
called, and which of them the book means. Reading is by rule, so the same book always gives the same list.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass, field, replace

# What an objective can ask for.
GO, BUY, GIVE, SELL, GET, USE, TRAIN, EARN, REST, SAVE, VISIT, JOIN, EXPLORE, BEAT, LEAVE = (
    "go", "buy", "give", "sell", "get", "use", "train", "earn", "rest", "save", "visit", "join", "explore", "beat",
    "leave")

SOME = 0                      # "some": how many that is depends on the thing (see `Vocabulary.some`)

EVERYONE = "everyone"


@dataclass(frozen=True)
class Find:
    """Something a guide lists as lying about in a dungeon: a thing, or an amount of money, on a floor."""
    floor: str
    thing: Hashable | None
    money: int = 0
    count: int = 1


@dataclass(frozen=True)
class Boss:
    """Whoever a guide says is waiting in a dungeon."""
    name: str


@dataclass(frozen=True)
class Objective:
    kind: str
    place: Hashable | None = None          # where the book is when it says so
    who: tuple[Hashable, ...] = ()         # whom it is for
    what: Hashable | None = None           # a thing, a building, a level, an amount
    count: int = 1
    finds: tuple[Find, ...] = ()           # for EXPLORE: what there is to find
    uses: tuple[Hashable, ...] = ()        # for EXPLORE: what the way through asks you to use
    bosses: tuple[str, ...] = ()           # for EXPLORE: who is waiting there
    line: int = 0                          # in the guide, 1-based
    chapter: str = ""

    @property
    def list(self) -> tuple[Find | Boss, ...]:
        """For EXPLORE: everything there is to find, and then whoever there is to beat."""
        return self.finds + tuple(map(Boss, self.bosses))


@dataclass
class Vocabulary:
    """What a game calls things. `place` gets a heading or a name in the text; `thing` gets a capitalised phrase."""
    place: Callable[[str], Hashable | None]
    thing: Callable[[str], Hashable | None]
    people: dict[str, Hashable]            # every name a guide might use, lower case
    buildings: dict[str, Hashable]         # "hospital", "rolf's house", ... lower case
    outdoors: Callable[[Hashable], bool]   # a place the text only passes through (the overworld)
    leader: Hashable                       # whose level a dungeon's "recommended level" is about
    home: Hashable | None = None           # where the party is put together, if that can't be done anywhere
    money: str = "gold"
    sold: Callable[[Hashable], bool] = lambda _: True       # can it be bought? (if not, it is a key to something)
    some: Callable[[Hashable], int] = lambda _: 3           # how many "some" of it is


# --- names --------------------------------------------------------------------------------------------------
def _letters(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def singular(phrase: str) -> str:
    """"Ceramic Knives" -> "Ceramic Knife". Only the last word of a name takes the plural."""
    head, _, last = phrase.strip().rpartition(" ")
    low = last.lower()
    if low.endswith("knives"):
        last = last[:-3] + "fe"
    elif low.endswith("staves"):
        last = last[:-3] + "ff"
    elif low.endswith("s") and not low.endswith("ss"):
        last = last[:-1]
    return f"{head} {last}".strip()


def abbreviates(short: str, full: str) -> float:
    """How well `short` ("CERAM KNFE") stands for `full` ("Ceramic Knife"): 0 if it can't, up to 1 for the same.

    Games of the time cut names to fit ten letters by dropping some, so every letter must turn up in order and
    the first must match."""
    s, f = _letters(short), _letters(full)
    if len(s) < 3 or not f or s[0] != f[0]:
        return 0.0
    rest = iter(f)
    return len(s) / max(len(f), len(s)) if all(c in rest for c in s) else 0.0


def closest(phrase: str, names: Iterable[tuple[Hashable, str]], least: float = 0.6) -> Hashable | None:
    """The entry whose (possibly cut) name `phrase` best stands for, as it is or in the singular. Names are cut
    in the middle more than at the end, so of two that fit as well, the one with the same ending is meant."""
    best, score = None, (least, 0)
    for key, name in names:
        for p in (phrase, singular(phrase)):
            fit = (abbreviates(name, p), _same_ending(name, p))
            if fit[0] >= least and (best is None or fit > score):
                best, score = key, fit
    return best


def _same_ending(a: str, b: str) -> int:
    n = 0
    for x, y in zip(reversed(_letters(a)), reversed(_letters(b))):
        if x != y:
            break
        n += 1
    return n


# --- the text -----------------------------------------------------------------------------------------------
_HEADING = re.compile(r"^([A-Z][\w' .\-]{2,40}?):\s*$")
_CHAPTER = re.compile(r"^#+\s+(.*)$")
_DUNGEON = re.compile(r"^([A-Z][\w' .\-]+?) - Recommended Level:\s*(\d+)", re.I)
_BOSS = re.compile(r"^Boss:\s*(.+)$", re.I)
_FINDS = re.compile(r"^(?:([FB]\d+)\s+)?Treasures?:\s*(.+)$", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[\"'(]?[A-Z0-9])")

_NUMBERS = {"a": 1, "an": 1, "another": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "pair": 2, "some": SOME, "few": SOME, "2nd": 1, "second": 1}


_TALK = {"him", "her", "everybody", "everyone", "buy", "get", "give"}      # small words that steer a purchase


@dataclass
class Section:
    heading: str
    line: int
    chapter: str
    text: list[tuple[int, str]] = field(default_factory=list)      # (line number, text)

    def sentences(self) -> list[tuple[int, str]]:
        """Its sentences, each with the line it starts on."""
        out: list[tuple[int, str]] = []
        whole, starts = "", []
        for n, t in self.text:
            starts.append((len(whole), n))
            whole += t.strip() + " "
        at = 0
        for s in _SENTENCE.split(whole):
            line = max((n for pos, n in starts if pos <= at), default=self.line)
            if s.strip():
                out.append((line, s.strip()))
            at = whole.find(s, at) + len(s)
            while at < len(whole) and whole[at] == " ":
                at += 1
        return out


def sections(text: str, first: str | None = None, last: str | None = None) -> list[Section]:
    """Split a guide into its place-by-place sections, optionally only between two chapter headings."""
    out: list[Section] = []
    chapter, inside, current = "", first is None, None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        c = _CHAPTER.match(line)
        if c:
            chapter, current = c.group(1).strip(), None
            if first and re.search(first, chapter, re.I):
                inside = True
            elif last and inside and re.search(last, chapter, re.I):
                break
            continue
        if not inside or line.startswith("---"):
            continue
        h, d = _HEADING.match(line), _DUNGEON.match(line)
        if h or d:
            current = Section((h or d).group(1).strip(), n, chapter)
            out.append(current)
            if d:
                current.text.append((n, line))
        elif current is not None and line:
            current.text.append((n, line))
    return out


# --- reading ------------------------------------------------------------------------------------------------
_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*|\d[\d,]*(?:nd|rd|th|st)?|[,.;:()]")
_BUY = re.compile(r"\b(?:buy|get|give)\b", re.I)
_NOT_FOR_SALE = re.compile(r"\b(?:get|give you|gives you|got yourself|receive|learn|there will be|"
                           r"take the(?=[^.]*\bfrom\b))\b", re.I)
_USE = re.compile(r"\b(?:use|insert|with)\b", re.I)
_LEVEL = re.compile(r"\blevels?\b", re.I)
_OPTIONAL = re.compile(r"^if\b|\b(?:optional|if you want|don't have to|don't worry|don't bother|don't let|never|"
                       r"if you (?:happen|don't|have)|if you've)\b", re.I)
_FIGHT = re.compile(r"\b(?:fight|level|train)", re.I)


class Reader:
    """Reads sections in order, keeping track of who and what the text is talking about."""

    def __init__(self, words: Vocabulary) -> None:
        self.words = words
        self.about_who: Hashable | None = None       # whom "him" and "her" mean
        self.about_what: Hashable | None = None      # what "it" and "that" mean
        self.away: set[Hashable] = set()             # who has been left behind

    def read(self, parts: Sequence[Section]) -> list[Objective]:
        out: list[Objective] = []
        dungeon: dict[tuple[str, Hashable], int] = {}      # (chapter, place) -> its EXPLORE in `out`
        here: Hashable | None = None
        left_home = 0                                      # how long `out` was when he was last at home
        unsaid: list[tuple[int, Objective]] = []           # what the guide forgot to say, and where in `out` it goes
        for n, part in enumerate(parts):
            place = self.words.place(part.heading)
            if place is None:
                continue
            listed = self._finds(part)
            if listed is not None:
                level, found = listed
                if level and here is not None:
                    out.append(Objective(TRAIN, here, (self.words.leader,), level, line=part.line,
                                         chapter=part.chapter))
                dungeon[part.chapter, place] = len(out)
                out.append(Objective(EXPLORE, place, finds=tuple(found), line=part.line, chapter=part.chapter))
                here = place
                continue
            at = dungeon.get((part.chapter, place))
            if at is not None:                       # the way through a dungeon whose finds are already listed
                uses, bosses = self._way_through(part)
                old = out[at]
                out[at] = replace(old, uses=old.uses + tuple(u for u in uses if u not in old.uses),
                                  bosses=old.bosses + tuple(b for b in bosses if b not in old.bosses))
                continue
            if not self.words.outdoors(place):
                if place != here:
                    out.append(Objective(GO, place, line=part.line, chapter=part.chapter))
                here = place
            else:
                coming = self.words.place(parts[n + 1].heading) if n + 1 < len(parts) else None
                for line, s in part.sentences():           # "enter the town of Oputa, just long enough to ...":
                    m = None if _OPTIONAL.search(s) else re.search(r"\benter\b(.*)", s, re.I)
                    into = self._places(m.group(1)) if m else None
                    if into not in (None, here, coming):   # a stop on the way that gets no section of its own
                        out.append(Objective(GO, into, line=line, chapter=part.chapter))
                        here = into
            away = set(self.away)
            told = self._section(part, here)
            out += told
            # Shopping for somebody who was left behind means they are along again: picked up when last at home.
            for o in told:
                if o.kind == JOIN:
                    away -= set(o.who)
                elif o.kind in (BUY, GIVE) and away & set(o.who):
                    who = tuple(dict.fromkeys(w for p in told if p.line == o.line and p.kind in (BUY, GIVE)
                                              for w in p.who if w != EVERYONE))
                    last = out[left_home - 1] if left_home else o
                    unsaid.append((left_home, Objective(JOIN, last.place, who, count=0, line=last.line,
                                                        chapter=last.chapter)))
                    away -= set(who)
                    self.away -= set(who)
            if here == self.words.home:
                left_home = len(out)
        for at, o in reversed(unsaid):
            out.insert(at, o)
        return out

    def _way_through(self, part: Section) -> tuple[list[Hashable], list[str]]:
        """The keys a dungeon's directions tell you to use, and the bosses they lead to."""
        bosses = list(dict.fromkeys(m.group(1).strip() for _, t in part.text if (m := _BOSS.match(t))))
        uses: list[Hashable] = []
        for _, s in part.sentences():
            uses += [t for t in self._used(s) if t not in uses]
        return uses, bosses

    def _used(self, s: str) -> list[Hashable]:
        """The keys (things money can't buy) a sentence tells you to use: named right after the verb."""
        out: list[Hashable] = []
        for m in _USE.finditer(s):
            near = " ".join(s[m.end():].split()[:7])
            near = re.split(r"[,.;]", near)[0]
            if not re.search(r"don't\s+$", s[:m.start()], re.I):
                out += [t for t in self._things(near)[:1] if not self.words.sold(t) and t not in out]
        return out

    # --- one section ------------------------------------------------------------------------------------
    def _finds(self, part: Section) -> tuple[int, list[Find]] | None:
        """The level and the treasures a dungeon's heading lists; None for an ordinary section."""
        if not part.text or not (d := _DUNGEON.match(part.text[0][1])):
            return None
        found: list[Find] = []
        lines = [t for _, t in part.text[1:]]
        for i, t in enumerate(lines):
            f = _FINDS.match(t)
            if not f:
                continue
            listed = f.group(2)
            if listed.rstrip().endswith(",") and i + 1 < len(lines):
                listed += " " + lines[i + 1]
            listed = re.sub(r"(\d),(\d{3})", r"\1\2", listed)
            for one in (x.strip() for x in listed.split(",") if x.strip()):
                times = re.search(r"\s+x(\d+)$", one)
                count = int(times.group(1)) if times else 1
                one = re.sub(r"\s+x\d+$", "", one)
                money = re.match(rf"(\d+)\s+{self.words.money}", one, re.I)
                thing = None if money else self.words.thing(one)
                if money or thing is not None:
                    found.append(Find((f.group(1) or "").upper(), thing, int(money.group(1)) if money else 0, count))
        return int(d.group(2)), found

    def _section(self, part: Section, here: Hashable | None) -> list[Objective]:
        out: list[Objective] = []
        spoken = here                                # the last place the text named

        def add(kind: str, line: int, **kw) -> None:
            o = Objective(kind, kw.pop("place", here), line=line, chapter=part.chapter, **kw)
            if not any((o.kind, o.place, o.who, o.what, o.count) == (p.kind, p.place, p.who, p.what, p.count)
                       for p in out):
                out.append(o)

        for line, s in part.sentences():
            low = s.lower()
            if _OPTIONAL.search(s):
                spoken = self._places(s) or spoken
                self._remember(s)
                continue
            for who, level, at in self._levels(s):
                add(TRAIN, line, who=(who,), what=level, place=self._places(s[:at]) or spoken)
            spoken = self._places(s) or spoken
            if (m := re.search(rf"\b(?:build up|earn)\b.*?(\d[\d,]*)\s+{self.words.money}", s, re.I)):
                add(EARN, line, what=int(m.group(1).replace(",", "")))
            for kind, who, thing, count in self._purchases(s):
                if self.words.sold(thing):
                    add(kind, line, who=who, what=thing, count=count or self.words.some(thing))
            if (m := _NOT_FOR_SALE.search(s)):
                for thing in self._things(s[m.start():]):
                    if not self.words.sold(thing):
                        add(GET, line, what=thing)
            for thing in self._used(s):
                add(USE, line, what=thing)
            if (m := re.search(r"\b(?:sell|toss)\b(.*)", s, re.I)):
                for thing in self._things(m.group(1)):
                    add(SELL, line, what=thing)
            for name, building in self.words.buildings.items():
                if re.search(rf"\b(?:to|into|enter|at)\b[^.]*\b{re.escape(name)}\b", low):
                    add(VISIT, line, what=building)
            who, only = self._party(s)
            if who:
                add(JOIN, line, who=who, count=int(only))
                self.away = self.away - set(who) if not only else set(self.words.people.values()) - set(who)
                if (m := re.search(r"\b(?:leaving|instead of|without)\b(.*)", s, re.I)):
                    self.away |= set(self._people(m.group(1))) - set(who)
                self.away.discard(self.words.leader)
            if re.search(r"\b(?:rest|heal)\b(?! her| him)", low) and not re.search(
                    r"\bheal(?:ing)? abilit|\bthe rest\b", low):
                add(REST, line)
            if re.search(r"\bsave\b", low) and not re.search(r"\bsave (?:money|the world|your|up on)", low):
                add(SAVE, line)
            self._remember(s)
        return out

    def _party(self, s: str) -> tuple[tuple[Hashable, ...], bool]:
        """Whom the text puts in the party, and whether everybody else stays behind."""
        m = re.search(r"\b(?:put|add|pick up|get back|take|get)\b(.*)", s, re.I)
        if not m or not re.search(r"\bput \w+ in\b|\b(?:in|to) (?:the|your) party\b|\bback on the team\b|"
                                  r"\balone\b|\bpick up\b|\bget back\b", s, re.I):
            return (), False
        joining = re.split(r"\b(?:leaving|instead of|without)\b", m.group(1), flags=re.I)[0]
        return tuple(self._people(joining, resolve=True)), bool(re.search(r"\balone\b|\bonly\b", s, re.I))

    def _remember(self, s: str) -> None:
        """"Him" and "her" mean whoever the last sentence was about: its first name ("Rolf's house" is not about
        Rolf), or still the same one if it said "him" or "her" before naming anybody."""
        named = next((m for m in re.finditer(r"\b[A-Z][a-z]+\b(?!'s)", s)
                      if m.group(0).lower() in self.words.people), None)
        if named and (self.about_who is None
                      or not re.search(r"\b(?:him|her|he|she)\b", s[:named.start()], re.I)):
            self.about_who = self.words.people[named.group(0).lower()]

    # --- picking words out ------------------------------------------------------------------------------
    def _places(self, s: str) -> Hashable | None:
        found = None
        for m in re.finditer(r"[A-Z][\w'\-]+(?: [A-Z][\w'\-]+)*", s):
            place = self.words.place(m.group(0))
            if place is not None and not self.words.outdoors(place):
                found = place
        return found

    def _people(self, s: str, resolve: bool = False) -> list[Hashable]:
        out: list[Hashable] = []
        for w in re.findall(r"[A-Za-z']+", s):
            who = self.words.people.get(re.sub(r"'s?$", "", w).lower()) if w[0].isupper() else None
            if who is None and resolve and w.lower() in ("him", "her") and self.about_who is not None:
                who = self.about_who
            if who is not None and who not in out:
                out.append(who)
        return out

    def _things(self, s: str) -> list[Hashable]:
        return [value for kind, value in self._tokens(s) if kind == "thing"]

    def _tokens(self, s: str) -> list[tuple[str, Hashable]]:
        """A sentence as people, things, numbers and the few words that matter in between."""
        words = _WORD.findall(s)
        out: list[tuple[str, Hashable]] = []
        i, maker = 0, ""
        while i < len(words):
            w = words[i]
            low = re.sub(r"'s?$", "", w).lower()
            sizes: tuple[int, ...] = (3, 2, 1)
            if w[0].isupper() and low in self.words.people:
                sizes = (3, 2)                    # "the Nei Sword" is a thing, "Nei" is not
            if low in _TALK:
                out.append(("word", low))
            elif w[0].isupper():
                before = len(out)
                for n in sizes:
                    phrase = words[i:i + n]
                    if len(phrase) < n or not all(p[0].isalpha() for p in phrase) or not phrase[-1][0].isupper():
                        continue
                    name = " ".join(phrase)
                    thing = self.words.thing(name)
                    if thing is None and n == 1 and maker:
                        name = f"{maker} {name}"              # "the Ceramic Cape, Armor, and Chest"
                        thing = self.words.thing(name)
                    if thing is not None:
                        out.append(("thing", thing))
                        maker = name.split()[0] if " " in name else ""
                        i += n - 1
                        break
                if len(out) == before and low in self.words.people:
                    out.append(("who", self.words.people[low]))
            elif re.match(r"\d+$", w.replace(",", "")):
                out.append(("number", int(w.replace(",", ""))))
            elif low in _NUMBERS:
                out.append(("number", _NUMBERS[low]))
            i += 1
        return out

    def _purchases(self, s: str) -> list[tuple[str, tuple[Hashable, ...], Hashable, int]]:
        """Who should get what, how many of it, and whether the text says buy or give."""
        start = _BUY.search(s)
        if not start:
            return []
        s = re.split(r"\b(?:sell|toss|put them|leaving)\b", s[start.start():], flags=re.I)[0]
        out: list[tuple[str, tuple[Hashable, ...], Hashable, int]] = []
        verb = BUY
        who: list[Hashable] = []
        waiting: list[tuple[Hashable, int]] = []       # things named before the people they are for
        count, served = 1, False
        for kind, value in self._tokens(s):
            if kind == "word" and value in ("buy", "get", "give"):
                verb = BUY if value == "buy" else GIVE
                if served:
                    who, served = [], False
            elif kind == "word" and value in ("him", "her") and self.about_who is not None:
                kind, value = "who", self.about_who
            elif kind == "word" and value in ("everybody", "everyone"):
                kind, value = "who", EVERYONE
            if kind == "who":
                if served:
                    who, served = [], False
                who.append(value)
            elif kind == "number":
                count = value
            elif kind == "thing":
                if who:
                    out.append((verb, tuple(who), value, count))
                    served = True
                else:
                    waiting.append((value, count))
                self.about_what, count = value, 1
        if waiting and not out:
            takers = who or ([self.about_who] if self.about_who is not None else [])
            if len(takers) == len(waiting) > 1:
                out = [(verb, (t,), thing, n) for t, (thing, n) in zip(takers, waiting)]
            elif takers:
                out = [(verb, tuple(takers), thing, n) for thing, n in waiting]
        return out

    def _levels(self, s: str) -> list[tuple[Hashable, int, int]]:
        """Whom the text wants at what level, and where in the sentence it says so."""
        if not _LEVEL.search(s) or not _FIGHT.search(s) and "until" not in s.lower() and "get" not in s.lower():
            return []
        out: list[tuple[Hashable, int, int]] = []
        who = self.about_who
        for m in re.finditer(r"[A-Za-z']+|\d+", s):
            w = m.group(0)
            named = self.words.people.get(re.sub(r"'s?$", "", w).lower()) if w[0].isupper() else None
            if named is not None:
                who = named
            elif w.isdigit() and who is not None and int(w) < 100:
                before, after = s[max(0, m.start() - 18):m.start()].lower(), s[m.end():m.end() + 7].lower()
                if re.search(r"(?:levels?|up to|to about|about)\s*$", before) and "times" not in after:
                    out.append((who, int(w), m.start()))
        return out


def read_objectives(text: str, words: Vocabulary, first: str | None = None, last: str | None = None) -> list[Objective]:
    """A guide's objectives in order. `first`/`last`: patterns of the chapters to start with and to stop before."""
    return Reader(words).read(sections(text, first, last))
