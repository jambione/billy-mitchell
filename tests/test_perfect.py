"""Perfecting: once a level is cleared, every playthrough practises it off-screen and keeps only a
faster run that still clears it. Before this, Billy repeated his first clear forever (1-1: 57.5s, ten
times in a row, against a floor of 20.8s)."""
from __future__ import annotations

import contextlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from billy import config  # noqa: E402
from billy.abstractions import Observation, Step, plan_frames  # noqa: E402
from billy.director import Director  # noqa: E402
from billy.knowledge.perfect import ROUNDS, SPREAD, faster_run, stretches  # noqa: E402
from billy.knowledge.tape import TapeLibrary  # noqa: E402

LK, NEXT = (0, 0, 0), (0, 1, 0)
RUN, JUMP = 1, 2
WALK_SLOW = [Step(300, RUN), Step(200, 0), Step(8, RUN | JUMP), Step(400, RUN)]   # dawdles 200 frames


class _Session:
    """1px per RUN frame; a pit at x=304..306 needs JUMP; the level ends at x=600."""

    def __init__(self):
        self.x, self.dead, self.level = 0, False, 0
        self.frames = 0
        self.at = 0              # frames since the level began (part of the saved state)
        self.fireworks = lambda frame: 0   # extra frames of ceremony after finishing on `frame`
        self.party = 0

    @contextlib.contextmanager
    def search_mode(self):
        yield

    @contextlib.contextmanager
    def thinking(self, lines):
        yield

    def clone_state(self) -> bytes:
        return json.dumps([self.x, self.dead, self.level, self.at, self.party]).encode()

    def restore(self, snap: bytes) -> None:
        self.x, self.dead, self.level, self.at, self.party = json.loads(snap)

    def save_state(self, slot=0): ...

    def send_plan(self, plan) -> None:
        for s in plan:
            for _ in range(s.frames):
                self.frames += 1
                if self.dead or self.level:
                    continue
                self.at += 1
                if self.x >= 600:
                    self.party -= 1
                    if self.party <= 0:
                        self.x, self.level = 0, 1
                    continue
                self.x += bool(s.buttons & RUN)
                if 304 <= self.x <= 306 and not s.buttons & JUMP:
                    self.dead = True
                if self.x >= 600:
                    self.party = 5 + self.fireworks(self.at)


class _Game:
    cli_name = "smb"
    top_speed = 1.0

    def __init__(self, moves=(RUN, RUN | JUMP, 0)):
        self.moves = list(moves)

    def practice_moves(self):
        return self.moves

    def at_goal(self, obs):
        return obs.progress >= 600

    def level_cleared(self, a, b):
        return a[:2] != b[:2]

    def search_area_advance(self, a, b):
        return False


def _director(tmp_path, game=None) -> Director:
    d = Director.__new__(Director)
    d.session, d.game = _Session(), game or _Game()
    s = d.session
    tmp_path.mkdir(exist_ok=True)
    d.tapes = TapeLibrary(path=tmp_path / "tapes.jsonl", game_id="smb")
    d._observe = lambda: Observation(
        frame=0, progress=s.x, score=0, level_label="1-1", level_key=(0, s.level, 0), dead=s.dead,
        summary="", ascii_map="", raw=None, elevation=0)
    d.tapes.put(LK, WALK_SLOW, 599, clears_level=True, entry_state=s.clone_state())
    return d


def _clears(d: Director, plan) -> bool:
    probe = _Session()
    probe.send_plan(plan)
    return probe.level == 1 and not probe.dead


def test_practice_finds_a_faster_run_that_still_clears(tmp_path):
    d = _director(tmp_path)
    d.session.x, d.session.level = 77, 1        # Billy is already in the next level
    live = d.session.clone_state()
    before = plan_frames(d.tapes.get(LK).plan)
    assert d._practice(LK, "1-1")
    better = d.tapes.get(LK)
    assert _clears(d, better.plan)
    assert plan_frames(better.plan) <= before - 150
    assert better.entry_state is not None
    assert d.session.clone_state() == live, "practice moved the live game"


def test_every_practice_is_at_least_as_good_and_stops_when_perfect(tmp_path):
    d = _director(tmp_path)
    best = plan_frames(d.tapes.get(LK).plan)
    for _ in range(4 * len(ROUNDS)):
        d._practice(LK, "1-1")
        now = plan_frames(d.tapes.get(LK).plan)
        assert now <= best and _clears(d, d.tapes.get(LK).plan)
        best = now
    assert best <= 617       # floor is 605: no dawdling left
    used = d.session.frames
    d._practice(LK, "1-1")
    assert d.session.frames == used, "kept practising a level he can't improve"


def test_practice_progress_survives_a_restart(tmp_path):
    d = _director(tmp_path)
    for _ in range(3):
        d._practice(LK, "1-1")
    e = d.tapes.get(LK)
    again = TapeLibrary(path=tmp_path / "tapes.jsonl", game_id="smb").get(LK)
    assert (again.plan, again.practice, again.dry) == (e.plan, e.practice, e.dry) and e.practice >= 3


def test_a_run_that_fails_its_final_proof_is_not_kept(tmp_path):
    d = _director(tmp_path)
    d._clears_from = lambda *a, **k: None        # the whole-level replay didn't clear
    d._practice(LK, "1-1")
    assert d.tapes.get(LK).plan == WALK_SLOW


def test_reaching_the_goal_sooner_is_no_use_if_the_level_takes_longer(tmp_path):
    """1-1: a flag 0.4s sooner landed on a time that sets off the fireworks, and the clear went from
    33.0s to 35.5s."""
    d = _director(tmp_path)
    d.session.fireworks = lambda frame: 0 if frame >= 800 else 500
    d._practice(LK, "1-1")
    assert d.tapes.get(LK).plan == WALK_SLOW


def test_a_slower_clear_never_replaces_a_faster_one(tmp_path):
    d = _director(tmp_path)
    d._practice(LK, "1-1")
    fast = list(d.tapes.get(LK).plan)
    d._tape_key, d._tape_record, d._tape_valid = LK, list(WALK_SLOW), True
    d._tape_proven, d._tape_entry_state = True, d.tapes.get(LK).entry_state
    d._tape_finish_level(599, cleared=True, anchor=True)
    assert d.tapes.get(LK).plan == fast


def test_a_run_that_no_longer_works_can_be_replaced_by_a_slower_one(tmp_path):
    d = _director(tmp_path)
    d.tapes.get(LK).plan = [Step(5, RUN)]
    d._tape_key, d._tape_record, d._tape_valid = LK, list(WALK_SLOW), True
    d._tape_proven, d._tape_entry_state = False, d.tapes.get(LK).entry_state
    d._tape_finish_level(599, cleared=True, anchor=True)
    assert d.tapes.get(LK).plan == WALK_SLOW


def test_no_practice_without_a_move_set_a_clear_or_a_budget(tmp_path, monkeypatch):
    assert not _director(tmp_path / "a", _Game(moves=()))._practice(LK, "1-1")
    assert not _director(tmp_path / "b")._practice(NEXT, "1-2")
    monkeypatch.setattr(config, "PRACTICE_FRAMES", 0)
    d = _director(tmp_path / "c")
    d._practice(LK, "1-1")
    assert d.tapes.get(LK).plan == WALK_SLOW and d.session.frames == 0


def test_stretches_split_where_the_level_jumps():
    """A pipe, or a saved start that is still in the loading screen, re-bases x: distance covered only
    means something between two jumps."""
    xs = [2429] * 5 + [40 + 2 * i for i in range(100)] + [0] * 5 + [500 + 2 * i for i in range(100)]
    assert [(a, b) for a, b in stretches(xs, min_frames=30)] == [(5, 105), (110, 210)]


def test_a_wide_pit_does_not_swallow_the_whole_search():
    # Every drop into the pit at x=200 gets him further than the way round: up the ladder at x=100, which costs time, and
    # over the top. Looking only at how far he got, he tries hundreds of drops that are all alike and never the ladder.
    right, up, wait, back = 1, 2, 0, 4
    now = [0, 100]

    def play(plan):
        x, y = now
        for step in plan:
            for _ in range(step.frames):
                falling = x > 200 and y < 180
                if y > 0:
                    x += {right: 2, back: -2}.get(step.buttons, 0) if not falling or step.buttons != back else -1
                    y += (step.buttons == up and 90 <= x <= 110 and y < 180) - falling
        now[:] = x, y
        return Observation(frame=0, progress=x, score=0, level_label="1-1", level_key=LK, dead=y <= 0, summary="",
                           ascii_map="", raw=None, elevation=y)

    def found(**how):
        return faster_run(json.dumps([0, 100]).encode(), 0, goal_x=600, beat=3600, speed=2.0, presses=[right, up, wait, back],
                          chunk=8, pull=0.5, budget=80000, restore=lambda s: now.__setitem__(slice(None), json.loads(s)),
                          play=play, clone=lambda: json.dumps(now).encode(),
                          at_goal=lambda _, obs: obs.progress > 600 and obs.elevation >= 180, first=True, **how)
    assert found() is None
    assert found(spread=SPREAD) is not None
