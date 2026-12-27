"""What Billy keeps from one session, and one playthrough, to the next."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator, MutableMapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Self

from .strategy import Strategy


class Notes(MutableMapping):
    """What he has noted about places: the last note counts. But what a place is like changes as the story goes on,
    and in the next playthrough everything is as it was at first. So every note belongs to a stage of the story, and
    the last one is the last up to the stage he is at."""

    def __init__(self, notes: dict[str, dict[int, Any]] | None = None) -> None:
        self.notes = notes or {}                            # place -> stage -> what
        self.stage = 0

    def _last(self, place: str) -> int | None:
        return max((stage for stage in self.notes.get(place, ()) if stage <= self.stage), default=None)

    def __getitem__(self, place: str) -> Any:
        if (stage := self._last(place)) is None:
            raise KeyError(place)
        return self.notes[place][stage]

    def __setitem__(self, place: str, what: Any) -> None:
        self.notes.setdefault(place, {})[self.stage] = what

    def __delitem__(self, place: str) -> None:
        del self.notes[place]

    def __iter__(self) -> Iterator[str]:
        return iter([place for place in self.notes if self._last(place) is not None])

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def up_to_date(self, place: str) -> bool:
        """Was the last one made at this very stage?"""
        return self.stage in self.notes.get(place, ())

    def ahead(self) -> dict[str, Any]:
        """What he will find in places he hasn't been to yet, going by an earlier playthrough: the first note after
        this stage where there is none up to it."""
        return {place: notes[min(notes)] for place, notes in self.notes.items() if notes and min(notes) > self.stage}

    def written(self, how: Callable[[Any], Any] = lambda what: what) -> dict:
        return {place: {stage: how(what) for stage, what in notes.items()} for place, notes in self.notes.items()}

    @classmethod
    def read(cls, written: dict, how: Callable[[Any], Any] = lambda what: what) -> Notes:
        return cls({place: {int(stage): how(what) for stage, what in notes.items()}
                    for place, notes in written.items()})


@dataclass
class Journal:
    """Everything that outlives a session: how far he is in the guide, and what he has learned. A game that has more to
    keep adds fields of its own."""
    folder: Path
    playthrough: int = 1
    next: int = 0                                           # the objective he is at
    at: str = ""                                            # the same by name, in case the list has changed since
    frames: int = 0                                         # played so far in this playthrough
    part: int = 0                                           # and in this objective, up to the save along the way
    strategy: Strategy = field(default_factory=Strategy)
    best: dict[str, int] = field(default_factory=dict)      # objective -> the fewest frames it has taken
    took: dict[str, list[float]] = field(default_factory=dict)             # ... -> what it used up last time
    meant: dict[str, str] = field(default_factory=dict)     # ... -> which of several things alike it is about
    left_out: list[str] = field(default_factory=list)       # the objectives he did without in this playthrough
    finished: list[int] = field(default_factory=list)       # frames of each playthrough he completed

    # Fields that can't be written down as they are: how to read them, and how to write them.
    forms: ClassVar[dict[str, tuple[Callable[[Any], Any], Callable[[Any], Any]]]] = {"strategy": (Strategy.read, asdict)}

    @classmethod
    def open(cls, folder: Path) -> Self:
        folder.mkdir(parents=True, exist_ok=True)
        book = folder / "journal.json"
        if not book.exists():
            return cls(folder)
        written = json.loads(book.read_text())
        return cls(folder, **{k: cls.forms[k][0](v) if k in cls.forms else v for k, v in written.items()})

    @property
    def starts_afresh(self) -> bool:
        """Is he at the very beginning of a playthrough?"""
        return not self.next and not self.part

    def begin_again(self) -> None:
        """Back to the first objective, with everything he has learned."""
        self.next = self.frames = self.part = 0
        self.at, self.left_out = "", []
        self.strategy.begin_again()
        self.save()

    def save(self, state: bytes | None = None) -> None:
        if state is not None:
            _replace(self.folder / "checkpoint.state", state)
        written = {k: self.forms[k][1](v) if k in self.forms else v for k, v in self.__dict__.items() if k != "folder"}
        _replace(self.folder / "journal.json", json.dumps(written, indent=1).encode())

    def save_along(self, state: bytes, frames: int) -> None:
        """In the middle of an objective, `frames` after it began."""
        self.part = max(1, frames)
        _replace(self.folder / "along.state", state)
        self.save()

    def checkpoint(self) -> bytes | None:
        """The game as it was when he began the objective he is at."""
        f = self.folder / "checkpoint.state"
        return f.read_bytes() if self.next and f.exists() else None

    def along(self) -> bytes | None:
        """The last save in the middle of it, if he got that far."""
        f = self.folder / "along.state"
        return f.read_bytes() if self.part and f.exists() else None

    def note(self, **what) -> None:
        """One line per objective, for whoever wants to see how it went."""
        with (self.folder / "history.jsonl").open("a") as f:
            f.write(json.dumps(what) + "\n")


def _replace(path: Path, data: bytes) -> None:
    """Write beside it first: stopping him half way through must not cost what he knows."""
    beside = path.with_name(path.name + ".new")
    beside.write_bytes(data)
    beside.replace(path)
