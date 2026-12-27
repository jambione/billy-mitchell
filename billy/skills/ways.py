"""The ways he knows by heart: how he stood, what he did then, and what the rest of the way cost him from there.

It is an exact memory. Standing as he did then, the same move takes him the same way again, unless somebody gets in it.
So he never goes by it blindly: every time he plays it through on a copy of the game first, and only then for real
(`leaping.py`). What it saves him is looking for the way again. The time goes into looking for a quicker one.

A way is not kept as a whole but move by move, so two of them that cross each other come to one that has the better part
of each, and he can pick up a way in the middle.
"""
from __future__ import annotations

import json
import re
from collections.abc import Hashable, Iterable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

KEPT = 3                       # moves that he remembers for one stance, the quickest ones


class Step(NamedTuple):
    """One move on the way."""
    stance: Hashable           # how he stood before it: see `Leaping.stance`
    move: Any
    left: float                # what the rest of the way cost him, this move included: frames, and losses as frames
    then: Hashable             # how he stood after it


class ByHeart:
    """What he knows about getting to one place."""

    def __init__(self, steps: Iterable[Step] = ()) -> None:
        self.steps: dict[Hashable, list[Step]] = {}
        for step in steps:
            self._note(step)

    def __bool__(self) -> bool:
        return bool(self.steps)

    def __iter__(self) -> Iterable[Step]:
        return (step for steps in self.steps.values() for step in steps)

    def after(self, stance: Hashable) -> Sequence[Step]:
        """What he did when he stood like that, the quickest first."""
        return self.steps.get(stance, ())

    def left(self, stance: Hashable) -> float | None:
        """How far it was from there, at best. None: he hasn't stood like that on the way there."""
        return self.steps[stance][0].left if stance in self.steps else None

    def learn(self, legs: Iterable[Sequence[Step]]) -> None:
        """He has just got there, by these legs, one after the other. What it was like this time counts, for the moves he
        has made before as well."""
        beyond = 0.0
        for steps in reversed([leg for leg in legs if leg]):
            for step in steps:
                self._note(step._replace(left=step.left + beyond))
            beyond += steps[0].left

    def _note(self, step: Step) -> None:
        if step.stance is not None:
            others = [known for known in self.steps.get(step.stance, ()) if known.move != step.move]
            self.steps[step.stance] = sorted([step, *others], key=lambda known: known.left)[:KEPT]


class Ways:
    """All the ways he knows, by where they lead. With a folder, for good."""

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder
        self._known: dict[str, ByHeart] = {}

    def __bool__(self) -> bool:
        return True

    def to(self, goal: str) -> ByHeart:
        if goal not in self._known:
            file = self._file(goal)
            self._known[goal] = ByHeart(Step(*map(_as_it_was, step)) for step in json.loads(file.read_text())
                                        ) if file and file.exists() else ByHeart()
        return self._known[goal]

    def learn(self, goal: str, legs: Iterable[Sequence[Step]]) -> None:
        (known := self.to(goal)).learn(legs)
        if known and (file := self._file(goal)):
            file.parent.mkdir(parents=True, exist_ok=True)
            beside = file.with_name(file.name + ".new")
            beside.write_text(json.dumps(list(known), separators=(",", ":")))
            beside.replace(file)

    def _file(self, goal: str) -> Path | None:
        return self.folder and self.folder / (re.sub(r"[^\w-]+", "_", goal).strip("_") + ".json")


def _as_it_was(read: Any) -> Any:
    """Stances are tuples, and JSON only knows lists."""
    return tuple(map(_as_it_was, read)) if isinstance(read, list) else read
