"""Path lessons — what Billy learned from a death, kept as the WHOLE input path that uses it.

A position-keyed cache entry is only found if Billy makes a decision on that exact tile. A lesson is
usually learned from a snapshot he passed in the MIDDLE of another move, so it was banked, never
looked up, and re-learned on every life. The emulator is deterministic, so the dependable key is the
state the game was in when this stretch of play began (a "leg": a respawn, a new screen, or the jump
to a taught demo's entry). From that exact state, the recorded inputs up to the snapshot plus the
move that survived reproduce the lesson every time.

Lessons for one start state form a stack, each one extending the path of the lesson before it. When a
lesson leads to a death Billy can't solve, it is dropped, its move is remembered as a failure from
that spot, and the lesson underneath takes over so the next search tries something else.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..abstractions import Plan, Step
from .tape import append_plan

LevelKey = tuple


def state_id(state: bytes) -> str:
    return hashlib.sha1(state).hexdigest()[:20]


class LifePath:
    """Every live input since the current leg began, with the snapshots taken along the way."""

    def __init__(self) -> None:
        self.start: bytes | None = None
        self.steps: list[Step] = []
        self.frames = 0
        self._marks: dict[bytes, int] = {}

    def begin(self, state: bytes) -> None:
        self.start, self.steps, self.frames, self._marks = state, [], 0, {}

    def extend(self, step: Step) -> None:
        append_plan(self.steps, [step])
        self.frames += step.frames

    def mark(self, snap: bytes) -> None:
        self._marks[snap] = self.frames

    def to(self, snap: bytes) -> Plan | None:
        """The exact inputs from the start of this leg to `snap`; None if it isn't on this leg."""
        left = self._marks.get(snap)
        if left is None:
            return None
        plan: list[Step] = []
        for s in self.steps:
            if left <= 0:
                break
            take = min(s.frames, left)
            plan.append(Step(take, s.buttons))
            left -= take
        return plan


@dataclass
class Found:
    """A survivor learn-from-death just found: play `move` from `snap` and get to `reach`."""
    snap: bytes
    move: Plan
    reach: int


@dataclass
class PathLesson:
    level_key: LevelKey
    plan: list[Step]       # every input from the start state, ending with the move that survived
    reach: int
    at: str                # state_id of the snapshot the move was learned from
    move: list[Step]


@dataclass
class PathLessons:
    """Per-game stacks of path lessons, keyed by start state. Persisted to lesson_paths.jsonl."""
    path: Path = field(default_factory=lambda: config.LESSON_PATHS_FILE)
    game_id: str = "smb"
    stacks: dict[str, list[PathLesson]] = field(default_factory=dict)
    _failed: dict[str, list[list]] = field(default_factory=dict)   # state_id -> moves that led nowhere
    _tries: dict[str, int] = field(default_factory=dict)           # see `tries`
    _others: list[dict] = field(default_factory=list)              # other games' rows, kept verbatim

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        self._load()

    def get(self, start: bytes) -> PathLesson | None:
        stack = self.stacks.get(state_id(start))
        return stack[-1] if stack else None

    def add(self, start: bytes, level_key: LevelKey, plan: Plan, *, reach: int,
            at: bytes, move: Plan) -> PathLesson:
        lesson = PathLesson(tuple(level_key), [Step(s.frames, s.buttons) for s in plan], reach,
                            state_id(at), [Step(s.frames, s.buttons) for s in move])
        self.stacks.setdefault(state_id(start), []).append(lesson)
        self._save()
        return lesson

    def known(self, start: bytes, plan: Plan) -> bool:
        return any(x.plan == plan for x in self.stacks.get(state_id(start), []))

    def drop(self, start: bytes) -> PathLesson | None:
        """The newest lesson from here led to a death nothing could solve: undo it."""
        key = state_id(start)
        stack = self.stacks.get(key)
        if not stack:
            return None
        lesson = stack.pop()
        if not stack:
            del self.stacks[key]
        self._failed.setdefault(lesson.at, []).append(_raw(lesson.move))
        self._save()
        return lesson

    def failed(self, at: bytes, move: Plan) -> bool:
        return bool(self._failed) and _raw(move) in self._failed.get(state_id(at), [])

    # A death the quick search can't answer: how many different ways of working it out have failed.
    def tries(self, start: bytes, death_x: int) -> int:
        return self._tries.get(f"{state_id(start)}@{death_x // 16}", 0)

    def count_try(self, start: bytes, death_x: int) -> None:
        key = f"{state_id(start)}@{death_x // 16}"
        self._tries[key] = self._tries.get(key, 0) + 1
        self._save()

    def __len__(self) -> int:
        return sum(len(s) for s in self.stacks.values())

    def _load(self) -> None:
        if not self.path.exists():
            return
        for line in self.path.read_text().splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            if d["game"] != self.game_id:
                self._others.append(d)
            elif "tries" in d:
                self._tries = d["tries"]
            elif "failed" in d:
                self._failed[d["at"]] = d["failed"]
            else:
                self.stacks[d["start"]] = [
                    PathLesson(tuple(d["level_key"]), _steps(x["plan"]), x["reach"], x["at"],
                               _steps(x["move"])) for x in d["lessons"]]

    def _save(self) -> None:
        config.ensure_dirs()
        rows = list(self._others)
        rows += [{"game": self.game_id, "level_key": list(stack[0].level_key), "start": start,
                  "lessons": [{"plan": _raw(x.plan), "reach": x.reach, "at": x.at,
                               "move": _raw(x.move)} for x in stack]}
                 for start, stack in self.stacks.items()]
        rows += [{"game": self.game_id, "at": at, "failed": moves}
                 for at, moves in self._failed.items()]
        if self._tries:
            rows.append({"game": self.game_id, "tries": self._tries})
        self.path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def _raw(plan: Plan) -> list[list[int]]:
    return [[s.frames, s.buttons] for s in plan]


def _steps(raw: list) -> list[Step]:
    return [Step(f, b) for f, b in raw]
