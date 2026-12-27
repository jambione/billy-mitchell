"""Finding what is hidden: the block that can be pushed, the wall that sounds hollow, the stairs under the bush.

Looking for secrets by hand is tedious and uses up bombs. On copies of the game it costs nothing: he tries every suspect
there, sees whether anything has opened, and for real he only does what did it. What the guide says comes first. After
that, whatever is close by and of a kind that has often hidden something.

Some secrets take several steps: this block out of the way first, then that one. If nothing opens at once, he goes on from
those tries that have at least changed something, and does that no deeper than makes sense.

What he has found he remembers, step by step, and where he has looked in vain too, so he looks everywhere only once.
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Hashable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from typing import Any, ClassVar, NamedTuple

from .rehearsing import Rehearsing, Take

LIMIT = 400                    # tries in one place before he gives up
AT_A_TIME = 16                 # how many he tries before he looks whether one of them did it
A_DEED = 60.0                  # frames that trying one takes, about, on top of going there
HOPE = 1, 4                    # what he thinks of a kind he has never tried: one in four hides something

Cell = tuple[int, int]


class Suspect(NamedTuple):
    """Something that might open something if he did that to it."""
    deed: str                  # what to do: "push right", "bomb"
    where: Hashable
    kind: str                  # what sort of thing it is, for how often such a thing has hidden something
    away: float = 0.0          # about how many frames it takes to get there

    @property
    def name(self) -> str:
        return f"{self.deed} {self.where}"


class Tried(NamedTuple):
    """How that went."""
    opened: frozenset          # what is open now and wasn't before
    changed: bool              # did it at least make a difference?
    cost: float                # frames, and losses as frames
    now: Any


@dataclass
class Secrets:
    """What he has found, and where there is nothing. Keep it between sessions."""
    found: dict[str, list[str]] = field(default_factory=dict)              # place -> what to do there, one after the other
    in_vain: dict[str, list[str]] = field(default_factory=dict)            # place -> what has opened nothing there
    luck: dict[str, list[int]] = field(default_factory=dict)               # kind -> [found something, tried]

    written = asdict

    @classmethod
    def read(cls, written: dict) -> Secrets:
        return cls(**written)

    def odds(self, kind: str) -> float:
        found, tried = self.luck.get(kind, (0, 0))
        return (found + HOPE[0]) / (tried + HOPE[1])

    def tried(self, suspect: Suspect, found: bool) -> None:
        luck = self.luck.setdefault(suspect.kind, [0, 0])
        luck[0], luck[1] = luck[0] + found, luck[1] + 1


class Searching(Rehearsing):
    """Find what is hidden: push blocks, sound out walls, look under things, and remember where what was."""

    name = "find what is hidden"
    secrets: Secrets
    deep: ClassVar[int] = 3                # how many things may have to be done one after the other

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def look(self) -> Any:
        """How the game stands."""

    @abstractmethod
    def place(self, now: Any) -> str:
        """The name of where he is. If something makes a difference there (blocks that only move once everybody is
        beaten), then with that."""

    @abstractmethod
    def suspects(self, now: Any) -> Iterable[Suspect]:
        """What could be tried here, as things are now. `pushes` helps with blocks."""

    @abstractmethod
    def probe(self, suspect: Suspect) -> None:
        """Go there, do it, and wait until it has done what it does. If he can't get there, never mind."""

    @abstractmethod
    def openings(self, now: Any) -> Iterable[Hashable]:
        """Every way on and everything to be had that can be seen here now."""

    def layout(self, now: Any) -> Hashable:
        """What he can change here without opening anything, such as where the blocks are. The same: no difference."""
        return None

    def hints(self, place: str) -> Iterable[str]:
        """The names of the suspects that the guide points to, or their kinds."""
        return ()

    def losses(self, began: Any, now: Any) -> float | None:
        """What it has cost him besides time, in frames: health, bombs. None: he mustn't do that."""
        return 0.0

    # --- what Billy does with it -----------------------------------------------------------------------
    def play(self, line: Any) -> Any:
        """He may have other skills that rehearse, and what they play isn't this."""
        return self.sound_out(line) if isinstance(line, Suspect) else super().play(line)

    def worth(self, outcome: Any) -> Any:
        return (len(outcome.opened), -outcome.cost) if isinstance(outcome, Tried) else super().worth(outcome)

    def sound_out(self, suspect: Suspect) -> Tried:
        """Try one of them, and see."""
        began, before = self.look(), len(self.stage.pressed)
        self.probe(suspect)
        now = self.look()
        losses = self.losses(began, now)
        fine = losses is not None
        return Tried(frozenset(self.openings(now)) - frozenset(self.openings(began)) if fine else frozenset(),
                     fine and self.layout(now) != self.layout(began),
                     sum(frames for frames, _ in self.stage.pressed[before:]) + (losses or 0.0), now)

    def search(self, limit: int = LIMIT, again: bool = False) -> frozenset | None:
        """Find something here and open it. What has opened, or None if there is nothing. With `again` he also looks where
        he has looked in vain before."""
        now = self.look()
        place = self.place(now)
        steps = self._as_before(place) or self._look_everywhere(place, now, limit, again)
        if steps is None:
            return None
        self.secrets.found[place] = [take.line.name for take in steps]
        self.do(steps[-1])                                   # it has everything that came before it, too
        return frozenset(self.openings(self.look())) - frozenset(self.openings(now))

    def _as_before(self, place: str) -> list[Take] | None:
        """What he did here the last time. None if he doesn't know of anything, or it doesn't work any more."""
        steps: list[Take] = []
        for name in self.secrets.found.get(place, ()):
            now = steps[-1].outcome.now if steps else self.look()
            suspect = next((s for s in self._suspects(steps[-1] if steps else None, now) if s.name == name), None)
            if suspect is None:
                break
            steps.append(next(iter(self.rehearse([(steps[-1] if steps else None, suspect)], "sound_out"))))
        if steps and steps[-1].outcome.opened:
            return steps
        self.secrets.found.pop(place, None)
        return None

    def _look_everywhere(self, place: str, now: Any, limit: int, again: bool) -> list[Take] | None:
        """One thing after the other, first every single one, then two in a row, and so on."""
        secrets, hints, been = self.secrets, set(self.hints(place)), {self.layout(now)}
        vain = set() if again else set(secrets.in_vain.get(place, ()))
        paths: list[list[Take]] = [[]]
        promising: set[str] = set()                          # what has at least changed something
        for depth in range(self.deep):
            tries = sorted(((path, suspect) for path in paths for suspect in self._suspects(path[-1] if path else None, now)
                            if depth or suspect.name not in vain), key=lambda t: self._promise(t[1], hints))
            further: list[list[Take]] = []
            while tries:
                if limit <= 0:                               # he hasn't seen it all. The next time he goes on from here,
                    secrets.in_vain[place] = sorted(vain - promising)        # and with what might take a second step
                    return None
                count = min(AT_A_TIME, limit)
                batch, tries, limit = tries[:count], tries[count:], limit - count
                takes = list(self.rehearse([(path[-1] if path else None, suspect) for path, suspect in batch], "sound_out"))
                for (path, suspect), take in zip(batch, takes):
                    secrets.tried(suspect, bool(take.outcome.opened))
                    layout = self.layout(take.outcome.now)
                    if not take.outcome.opened and take.outcome.changed and layout not in been:
                        been.add(layout)
                        further.append([*path, take])
                        promising.add((path + [take])[0].line.name)
                if good := [[*path, take] for (path, _), take in zip(batch, takes) if take.outcome.opened]:
                    return min(good, key=lambda path: sum(take.outcome.cost for take in path))
                if not depth:
                    vain.update(suspect.name for _, suspect in batch)
            paths = further
        secrets.in_vain[place] = sorted(vain)
        return None

    def _promise(self, suspect: Suspect, hints: set[str]) -> tuple[bool, float]:
        """What to try first: the smaller, the sooner."""
        return (suspect.name not in hints and suspect.kind not in hints,
                (suspect.away + A_DEED) / self.secrets.odds(suspect.kind))

    def _suspects(self, after: Take | None, now: Any) -> list[Suspect]:
        """What there is to try as things are after that."""
        if after is None:
            return list(self.suspects(now))
        with self.stage.imagining():
            self.stage.load(after.state)
            return list(self.suspects(after.outcome.now))


def pushes(blocks: Iterable[Cell], free: Callable[[Cell], bool]) -> Iterator[tuple[Cell, Cell, Cell]]:
    """Every way a block can be pushed on a map of cells: the block, where to stand for it, and which way it goes. `free`:
    is there room for him, or for a block?"""
    for x, y in blocks:
        for dx, dy in (1, 0), (-1, 0), (0, 1), (0, -1):
            if free((x - dx, y - dy)) and free((x + dx, y + dy)):
                yield (x, y), (x - dx, y - dy), (dx, dy)
