"""Path lessons: a death lesson keeps the WHOLE input path that led to it, so the next life replays it.

The regression these guard: a lesson keyed only by position is found only if Billy happens to make a
decision on that exact tile. On SMB 4-2 he learned to pass x=1013 from x=873 on every life and never
used it once, because he crosses 873 in the middle of another move — 8 identical deaths, 8 "lessons".
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import sys
from collections import deque

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from billy import config  # noqa: E402
from billy.abstractions import Observation, Step  # noqa: E402
from billy.director import Director, _Limited  # noqa: E402
from billy.hazard_hooks import NullHazardHooks  # noqa: E402
from billy.knowledge.paths import LifePath, PathLessons  # noqa: E402
from billy.knowledge.perfect import TRIES  # noqa: E402
from billy.knowledge.tape import TapeLibrary  # noqa: E402
from billy.systems.nes import controller as c  # noqa: E402

LK = (3, 1, 2)
JUMP = c.A
GO = c.RIGHT


class _Raw:
    on_ground = True


class _Session:
    """One px per frame. A pit at `pit`: crossing it kills unless the player is holding JUMP."""

    def __init__(self, progress: int = 0, pit: int = 100):
        self.x, self.dead, self.pit = progress, False, pit
        self.drift = 0          # set non-zero to make replays land somewhere else
        self.noise = 0          # save-file bytes that differ without changing the game
        self._slot = self.clone_state()

    @contextlib.contextmanager
    def search_mode(self):
        yield

    @contextlib.contextmanager
    def thinking(self, lines):
        yield

    def clone_state(self) -> bytes:
        return json.dumps([self.x, self.dead, self.noise]).encode()

    def restore(self, snap: bytes) -> None:
        self.x, self.dead, _ = json.loads(snap)
        self.x += self.drift

    def save_state(self, slot=0):
        self._slot = self.clone_state()

    def load_state(self, slot=0):
        self.restore(self._slot)

    def send_plan(self, plan) -> None:
        for s in plan:
            for _ in range(s.frames):
                self.x += 1
                if self.x == self.pit and not s.buttons & JUMP:
                    self.dead = True


class _Game:
    cli_name = "smb"

    top_speed = 1.0

    def practice_moves(self):
        return []

    def explore_moves(self):
        return self.practice_moves()

    def level_cleared(self, a, b):
        return a[:2] != b[:2]

    def at_goal(self, obs):
        return False

    def leaving(self, obs):
        return False

    def search_area_advance(self, a, b):
        return False

    remix_moved_on = search_area_advance


def _director(tmp_path, session: _Session) -> Director:
    d = Director.__new__(Director)
    d.session, d.game, d.hooks, d.sections = session, _Game(), NullHazardHooks(), None
    d.reflex = type("R", (), {"advance_plan": lambda self, obs: [Step(4, GO)]})()
    d.tapes = TapeLibrary(path=tmp_path / "tapes.jsonl", game_id="smb")
    d.lessons = PathLessons(path=tmp_path / "lesson_paths.jsonl", game_id="smb")
    d._life = LifePath()
    d._tape_record, d._tape_replay, d._tape_mode = [], None, False
    d._tape_valid = True
    d._approach_trail = deque(maxlen=4)
    d._learned_buckets = set()
    d._bank_solution = lambda *a, **k: None
    d._observe = lambda: Observation(
        frame=0, progress=session.x, score=0, level_label="4-2", level_key=LK, dead=session.dead,
        summary="", ascii_map="", raw=_Raw(), elevation=0)
    return d


def _frames(plan) -> list[int]:
    return [s.buttons for s in plan for _ in range(s.frames)]


# --- the recorder -----------------------------------------------------------------------

def test_life_path_cuts_at_the_snapshot_even_inside_a_step():
    life = LifePath()
    life.begin(b"start")
    life.extend(Step(10, GO))
    life.mark(b"here")
    life.extend(Step(10, GO))       # merges into the same step — the cut must still be exact
    assert _frames(life.to(b"here")) == [GO] * 10
    assert life.to(b"some other life") is None


def test_new_leg_forgets_the_old_marks():
    life = LifePath()
    life.begin(b"start")
    life.mark(b"here")
    life.begin(b"warped")
    assert life.to(b"here") is None


# --- learning -> saving -> replaying -------------------------------------------------------

def test_lesson_learned_mid_move_is_replayed_next_life(tmp_path):
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d._begin_leg(d._observe())
    trail: deque = deque(maxlen=48)
    obs, _ = d._commit([Step(300, GO)], trail, last_snap_x=0)   # ONE move, over the lesson spot
    assert obs.dead and obs.progress <= 105

    d._candidates = lambda o: [[Step(8, GO)], [Step(60, GO | JUMP)]]
    assert d._learn_from_death(trail, obs.progress, "4-2", level_key=LK) is not None
    d._keep_lesson(obs, trail)

    s.load_state(0)
    d._begin_leg(d._observe())
    assert d._tape_mode, "the lesson was forgotten"
    while (chunk := d._tape_consume()):
        obs, _ = d._commit(chunk, trail, last_snap_x=0)
        assert not obs.dead
    assert s.x > 100


def test_lessons_survive_a_restart(tmp_path):
    lib = PathLessons(path=tmp_path / "p.jsonl", game_id="smb")
    lib.add(b"start", LK, [Step(5, GO), Step(9, JUMP)], reach=140, at=b"snap", move=[Step(9, JUMP)])
    again = PathLessons(path=tmp_path / "p.jsonl", game_id="smb")
    assert again.get(b"start").plan == [Step(5, GO), Step(9, JUMP)]
    assert again.get(b"start").reach == 140
    assert again.get(b"a different state") is None


def test_path_that_does_not_reproduce_is_not_saved(tmp_path):
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d._begin_leg(d._observe())
    trail: deque = deque(maxlen=48)
    obs, _ = d._commit([Step(300, GO)], trail, last_snap_x=0)
    d._candidates = lambda o: [[Step(60, GO | JUMP)]]
    d._learn_from_death(trail, obs.progress, "4-2", level_key=LK)
    s.drift = 45            # the replay is somewhere else when it jumps, and falls in
    d._keep_lesson(obs, trail)
    assert len(d.lessons) == 0


def test_lesson_includes_the_landing_that_made_it_survive(tmp_path):
    """The search proves "move, THEN coast". Saving only the move leaves live play to improvise the
    landing, which is how Lost Levels 1-2 died right after every lesson."""
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d.reflex.__class__.advance_plan = lambda self, obs: [Step(4, GO | JUMP)]   # clears it by coasting
    d._begin_leg(d._observe())
    trail: deque = deque(maxlen=48)
    obs, _ = d._commit([Step(300, GO)], trail, last_snap_x=0)
    d._candidates = lambda o: [[Step(2, GO)]]            # far too short to clear the pit by itself
    assert d._learn_from_death(trail, obs.progress, "4-2", level_key=LK) is not None
    d._keep_lesson(obs, trail)
    s.load_state(0)
    s.send_plan(d.lessons.get(s._slot).plan)
    assert s.x > 100 and not s.dead


def test_learning_the_same_path_twice_is_a_dead_end(tmp_path):
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d._candidates = lambda o: [[Step(60, GO | JUMP)]]
    trail: deque = deque(maxlen=48)
    for _ in range(2):
        s.load_state(0)
        d._begin_leg(d._observe())
        d._tape_mode = False
        trail.clear()
        d._learned_buckets.clear()
        obs, _ = d._commit([Step(300, GO)], trail, last_snap_x=0)
        d._learn_from_death(trail, obs.progress, "4-2", level_key=LK)
        d._keep_lesson(obs, trail)
    assert d.lessons.get(s._slot) is None


def test_harmless_differences_in_the_save_do_not_reject_a_lesson(tmp_path):
    """4-2 again: the replay put Mario on the same pixel, but the emulator's save had other bytes in
    it, so every lesson after x=717 was thrown away."""
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d._begin_leg(d._observe())
    trail: deque = deque(maxlen=48)
    obs, _ = d._commit([Step(300, GO)], trail, last_snap_x=0)
    d._candidates = lambda o: [[Step(60, GO | JUMP)]]
    d._learn_from_death(trail, obs.progress, "4-2", level_key=LK)
    s.noise = 7
    d._keep_lesson(obs, trail)
    assert len(d.lessons) == 1


# --- when the quick search has no answer -----------------------------------------------------

def _die_with_no_quick_answer(d, s):
    trail: deque = deque(maxlen=48)
    s.load_state(0)
    d._begin_leg(d._observe())
    d._tape_mode = False
    obs, _ = d._commit([Step(300, GO)], trail, last_snap_x=0)
    d._candidates = lambda o: []
    assert d._learn_from_death(trail, obs.progress, "4-2", level_key=LK) is None
    d._keep_lesson(obs, trail)
    return obs


def test_a_death_with_no_quick_answer_is_worked_out_and_kept(tmp_path):
    """Lost Levels 1-1: four attempts died at x=2258 sixteen times, trying the same nothing."""
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d.game.practice_moves = lambda: [GO, GO | JUMP]
    obs = _die_with_no_quick_answer(d, s)
    lesson = d.lessons.get(s._slot)
    assert lesson is not None and lesson.reach > obs.progress
    s.load_state(0)
    s.send_plan(lesson.plan)
    assert s.x > 100 and not s.dead


def test_a_pipe_counts_as_the_way_past_a_dead_end(tmp_path):
    """4-2 x=3006: the way on is a pipe, so walking further right could never be the answer."""
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d.game.explore_moves = lambda: [GO, c.DOWN]
    walk = s.send_plan

    def send_plan(plan):
        for step in plan:
            if step.buttons == c.DOWN and 60 <= s.x < 100:
                s.x = 5000                                    # out of the pipe, in another area
            else:
                walk([step])
    s.send_plan = send_plan
    observe = d._observe
    d._observe = lambda: dataclasses.replace(observe(), level_key=(3, 1, 9)) if s.x >= 5000 else observe()
    _die_with_no_quick_answer(d, s)
    s.load_state(0)
    s.send_plan(d.lessons.get(s._slot).plan)
    assert s.x >= 5000


@pytest.mark.parametrize("pull, dark", [(50, 50), (400, 400), (50, 400)])
def test_being_pulled_into_a_pipe_is_a_way_out_even_before_the_next_area_loads(tmp_path, pull, dark):
    """4-2 x=2990: he stood on top of the exit pipe. The pipe takes a second to swallow him, with no
    progress at all, so the search never looked twice at it. Then the screen goes dark for longer than
    a landing is watched, so the path was worked out and not kept."""
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d.game.explore_moves = lambda: [GO, c.DOWN]
    pulled = [0]
    walk, load = s.send_plan, s.restore

    def restore(snap):
        pulled[0] = 0
        load(snap)

    def send_plan(plan):
        for step in plan:
            if pulled[0] or (step.buttons == c.DOWN and 60 <= s.x < 100):
                pulled[0] += step.frames
                if pulled[0] > dark:
                    s.x = 5000
            else:
                walk([step])
    s.send_plan, s.restore = send_plan, restore
    d.game.leaving = lambda obs: 0 < pulled[0] <= pull
    observe = d._observe
    d._observe = lambda: dataclasses.replace(observe(), level_key=(3, 1, 9)) if s.x >= 5000 else observe()
    _die_with_no_quick_answer(d, s)
    s.load_state(0)
    s.send_plan(d.lessons.get(s._slot).plan)
    s.send_plan([Step(dark, 0)])                # in the pipe, there is nothing left to do but wait
    assert s.x >= 5000


def test_coming_out_of_a_pipe_further_back_is_past_the_dead_end(tmp_path):
    """4-2's exit goes from x=2990 to x=2872, and the level_key stays the same."""
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d.game.explore_moves = lambda: [GO, c.DOWN]
    walk = s.send_plan

    def send_plan(plan):
        for step in plan:
            if step.buttons == c.DOWN and 60 <= s.x < 100:
                s.x = 5000
            elif s.x < 5000:                                  # out there, he stands before a wall
                walk([step])
    s.send_plan = send_plan
    observe = d._observe
    d._observe = lambda: (dataclasses.replace(observe(), progress=s.x - 4980, part=1)
                          if s.x >= 5000 else observe())
    _die_with_no_quick_answer(d, s)
    s.load_state(0)
    s.send_plan(d.lessons.get(s._slot).plan)
    assert s.x >= 5000


def test_a_search_that_would_run_for_hours_is_cut_short(tmp_path):
    """1-3's lift: one death searched for over 13 minutes with the picture frozen."""
    s = _Session(progress=40, pit=1000)
    d = _director(tmp_path, s)

    def endless(session, observe, obs, **_):
        while True:
            session.restore(before)
            session.send_plan([Step(500, GO)])
    d.hooks.try_frame_search = endless
    before = s.clone_state()
    limited = _Limited(s, 20_000)
    assert d._lift_search(limited, d._observe(), deep=True) == (None, 40, False)
    assert s.clone_state() == before, "the cut-short search left the live game somewhere else"
    assert d._lift_search(limited, d._observe(), deep=True)[0] is None    # none left for this death


def test_every_failed_try_moves_on_to_a_different_one(tmp_path):
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d.game.practice_moves = lambda: [GO]                 # can't be solved with this
    tried = []
    real = d._work_past
    d._work_past = lambda *a: (tried.append(d.lessons.tries(d._life.start, a[1])), real(*a))[1]
    for _ in range(3):
        _die_with_no_quick_answer(d, s)
    assert tried == list(range(3 * TRIES))
    assert PathLessons(path=tmp_path / "lesson_paths.jsonl", game_id="smb").tries(
        d._life.start, 100) == 3 * TRIES


def test_a_good_lesson_is_not_dropped_after_one_failed_follow_up(tmp_path):
    """4-3: the lesson past x=572 was right, but one failure at x=1346 threw it away, every life."""
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    d.game.practice_moves = lambda: [GO]                 # the next spot can't be solved with this
    start = s.clone_state()
    d.lessons.add(start, LK, [Step(5, GO)], reach=90, at=b"a", move=[Step(5, GO)])
    for life in range(1, 2 * 4 // TRIES + 1):
        assert d.lessons.get(start) is not None, f"dropped after {life - 1} tries"
        _die_with_no_quick_answer(d, s)
    assert d.lessons.get(start) is None


def test_a_lesson_outranks_a_shorter_unfinished_tape_but_not_a_clear(tmp_path):
    s = _Session(pit=1000)
    d = _director(tmp_path, s)
    start = s.clone_state()
    d.lessons.add(start, LK, [Step(5, GO)], reach=500, at=b"a", move=[Step(5, GO)])
    for clears, uses_lesson in ((False, True), (True, False)):
        d.tapes.entries.clear()
        d.tapes.put(LK, [Step(9, GO)], 200, clears_level=clears)
        d._tape_mode, d._tape_replay = True, [Step(9, GO)]
        d._begin_leg(d._observe())
        assert (d._tape_replay == [Step(5, GO)]) is uses_lesson


# --- undoing a lesson that leads nowhere ---------------------------------------------------

def test_dead_end_lesson_falls_back_to_the_one_before(tmp_path):
    lib = PathLessons(path=tmp_path / "p.jsonl", game_id="smb")
    lib.add(b"start", LK, [Step(5, GO)], reach=140, at=b"s1", move=[Step(5, GO)])
    lib.add(b"start", LK, [Step(9, JUMP)], reach=300, at=b"s2", move=[Step(9, JUMP)])
    assert lib.get(b"start").reach == 300
    lib.drop(b"start")
    assert lib.get(b"start").reach == 140
    again = PathLessons(path=tmp_path / "p.jsonl", game_id="smb")
    assert again.failed(b"s2", [Step(9, JUMP)]), "forgot that this move leads nowhere"
    assert not again.failed(b"s1", [Step(5, GO)])


def test_unsolved_death_after_a_lesson_drops_it_and_tries_another_move(tmp_path):
    s = _Session(pit=100)
    d = _director(tmp_path, s)
    trail: deque = deque(maxlen=48)
    good, best = [Step(50, GO | JUMP)], [Step(60, GO | JUMP)]
    d._candidates = lambda o: [good, best]
    d._begin_leg(d._observe())
    obs, _ = d._commit([Step(300, GO)], trail, last_snap_x=0)
    d._learn_from_death(trail, obs.progress, "4-2", level_key=LK)
    first = d._found.move
    d._keep_lesson(obs, trail)

    s.load_state(0)
    d._begin_leg(d._observe())
    d._keep_lesson(obs, trail)                 # died again and learned nothing: the lesson is a dead end
    assert d.lessons.get(s._slot) is None

    s.load_state(0)
    d._begin_leg(d._observe())
    trail.clear()
    d._learned_buckets.clear()
    obs, _ = d._commit([Step(300, GO)], trail, last_snap_x=0)
    d._learn_from_death(trail, obs.progress, "4-2", level_key=LK)
    assert d._found is not None and d._found.move != first


# --- starting from a taught demo -----------------------------------------------------------

def test_lesson_after_a_demo_extends_that_demo(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    s = _Session(progress=40, pit=1000)
    d = _director(tmp_path, s)
    demos = tmp_path / "rl" / "demos" / "smb"
    demos.mkdir(parents=True)
    demo_state = json.dumps([30, False, 0]).encode()
    (demos / "4_2_x30.demo.json").write_text(json.dumps({"steps": [[100, GO]]}))
    (demos / "4_2_x30.state").write_bytes(demo_state)
    d.game.observe = lambda *a: d._observe()
    s.read_state = lambda: type("St", (), {"frame": 0, "ram": b"", "rgb": None})()
    longer = [Step(100, GO), Step(70, GO | JUMP)]
    d.lessons.add(demo_state, LK, longer, reach=200, at=b"s", move=[Step(70, GO | JUMP)])
    d._taught_demo_used = set()
    d._begin_leg(d._observe())
    assert d._try_taught_demo(d._observe()) == longer
    assert d._life.start == demo_state
    # A jump to the demo's state is not input: the level tape can no longer reproduce this run.
    d._tape_record, d._tape_key = [Step(5, GO)], LK
    d._tape_finish_level(500, cleared=True, anchor=True)
    assert d.tapes.get(LK) is None


# --- games never share memories ------------------------------------------------------------

def test_lessons_and_tapes_are_kept_per_game(tmp_path):
    p, t = tmp_path / "p.jsonl", tmp_path / "t.jsonl"
    PathLessons(path=p, game_id="smb").add(b"s", LK, [Step(1, GO)], reach=9, at=b"a", move=[])
    other = PathLessons(path=p, game_id="smb_lost")
    assert other.get(b"s") is None
    other.add(b"t", LK, [Step(2, GO)], reach=9, at=b"a", move=[])
    assert PathLessons(path=p, game_id="smb").get(b"s") is not None

    TapeLibrary(path=t, game_id="smb").put(LK, [Step(1, GO)], 500, clears_level=True,
                                           entry_state=b"MARIO1")
    lost = TapeLibrary(path=t, game_id="smb_lost")
    assert lost.get(LK) is None
    lost.put(LK, [Step(2, GO)], 900, clears_level=True, entry_state=b"LOST")
    mario = TapeLibrary(path=t, game_id="smb").get(LK)
    assert (mario.frontier, mario.entry_state) == (500, b"MARIO1")


def test_tapes_saved_before_games_were_separated_belong_to_mario_1(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"level_key": [0, 0, 0], "plan": [[5, GO]], "frontier": 3266,
                             "clears_level": True}) + "\n"
                 + json.dumps({"level_key": ["overworld", 119], "plan": [[5, GO]], "frontier": 9,
                               "clears_level": True}) + "\n")
    assert TapeLibrary(path=t, game_id="smb").get((0, 0, 0)) is not None
    assert TapeLibrary(path=t, game_id="smb_lost").get((0, 0, 0)) is None
    assert TapeLibrary(path=t, game_id="zelda").get(("overworld", 119)) is not None
