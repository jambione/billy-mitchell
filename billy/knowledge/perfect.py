"""Perfecting — turn a clear into the best run Billy can find, a little more on every playthrough.

A cleared level has a tape: the exact start state plus every input to the finish. The emulator is
deterministic, so practice can happen off-screen from that start. It is a best-first search over
short button presses where the cost is TIME LOST against the character's top speed. Running flat out
costs nothing, so the search races forward and only backtracks where something (a wall, a pit, an
enemy) actually costs time.

`pull` trades quality for speed: a strong pull towards the goal finds a good run quickly, a weak one
looks harder for the last few frames. SETTINGS goes from strong to weak, and changes the length of a
press so later rounds can reach timings earlier ones couldn't. Each setting is tried from several
points in the run (STARTS): practising only the end is a smaller problem, and nothing after it can
break. ROUNDS is every pairing; once a full pass finds nothing, the level is as good as Billy can
make it.

The same search works out a death that the quick search beside it couldn't (`Director._work_past`). There it has to spread
out (SPREAD): hundreds of falls into the same pit, all a little different, all look further on than the way round it.

Emulator-free: the caller supplies `restore`/`play`/`clone` and the goal test, and proves the result
by replaying the whole level before it replaces anything.
"""
from __future__ import annotations

import heapq
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from ..abstractions import Observation, Plan, Step
from .tape import append_plan

# (frames per press, pull towards the goal)
SETTINGS: tuple[tuple[int, float], ...] = (
    (8, 0.50), (12, 0.50), (8, 0.30), (6, 0.15), (5, 0.20), (4, 0.15),
)
STARTS = (0.0, 0.5, 0.25, 0.75)      # how far into the run to start practising
TRIES = 2                            # rounds per practice session, stopping at the first gain
ROUNDS = tuple((start, *setting) for setting in SETTINGS for start in STARTS)
SPREAD = 16.0                        # what every earlier visit to the same small area costs, in frames
_AREA_PX = 16
_JUMP_PX = 48          # further than anyone runs in one frame: a pipe, a warp, a new area


@dataclass
class _Node:
    state: bytes
    x: int
    frames: int
    parent: "_Node | None"
    press: int
    y: int = 0


def stretches(xs: list[int], *, min_frames: int = 60) -> list[tuple[int, int]]:
    """Split a run (progress after each frame) wherever progress jumps. Short pieces are loading
    screens and pipe animations, where input does nothing."""
    cuts = [0] + [i for i in range(1, len(xs)) if abs(xs[i] - xs[i - 1]) > _JUMP_PX] + [len(xs)]
    return [(a, b) for a, b in zip(cuts, cuts[1:]) if b - a >= min_frames]


def faster_run(start: bytes, x0: int, *, goal_x: int, beat: int, speed: float, presses: list[int],
               chunk: int, pull: float, budget: int, restore: Callable[[bytes], None],
               play: Callable[[Plan], Observation], clone: Callable[[], bytes],
               at_goal: Callable[[int, Observation], bool],
               first: bool = False, spread: float = 0.0) -> tuple[Plan, int] | None:
    """Inputs from `start` that reach the goal in fewer than `beat` frames, or None.

    `at_goal(x before the press, observation after it)`. Spends at most about `budget` emulated frames
    and keeps improving on its own finds until then, unless `first` is good enough. `spread` makes places he has
    been to often less attractive: better for finding any way at all, worse for finding the fastest."""
    heap: list[tuple[float, int, _Node]] = [(0.0, 0, _Node(start, x0, 0, None, 0))]
    seen: set[tuple] = set()
    best: _Node | None = None
    visits: Counter = Counter()
    used = made = 0
    while heap and used < budget and not (first and best is not None):
        node = heapq.heappop(heap)[2]
        if node.frames + (goal_x - node.x) / speed >= beat:
            continue
        for press in presses:
            restore(node.state)
            obs = play([Step(chunk, press)])
            used += chunk
            frames = node.frames + chunk
            if obs.dead:
                continue
            if at_goal(node.x, obs):
                if frames < beat:
                    best, beat = _Node(b"", obs.progress, frames, node, press), frames
                continue
            x = obs.progress
            if abs(x - node.x) > _JUMP_PX or frames + (goal_x - x) / speed >= beat:
                continue   # left this stretch, or can't beat the best run from here
            key = (frames, x, obs.elevation, press, getattr(obs.raw, "on_ground", True))
            if key in seen:
                continue
            seen.add(key)
            made += 1
            y = obs.elevation
            area = (x // _AREA_PX, y // _AREA_PX, (y > node.y) - (y < node.y), key[-1])
            visits[area] += 1
            lost = frames - (x - x0) / speed
            heapq.heappush(heap, (lost - pull * (x - x0) + spread * visits[area], made,
                                  _Node(clone(), x, frames, node, press, y)))
    if best is None:
        return None
    presses_made: list[int] = []
    node = best
    while node.parent is not None:
        presses_made.append(node.press)
        node = node.parent
    plan: list[Step] = []
    append_plan(plan, [Step(chunk, p) for p in reversed(presses_made)])
    return plan, best.frames
