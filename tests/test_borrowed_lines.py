"""Borrowed lines: replaying a banked line that is keyed somewhere other than Billy's exact spot.

The regression these guard: SMB 4-2 died at x=322 on every life for 18 straight attempts, right
after replaying the human's demo perfectly. Reachback verified a long line from the live state at
x=346, then the taught-demo lookup verified ANOTHER demo on the live session and left the game at
that demo's end (x=315) — so the proven line replayed from the wrong place. The death was then
charged to Billy's position rather than to the line, so nothing was dropped and it repeated forever.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from billy import config  # noqa: E402
from billy.abstractions import Observation, Step  # noqa: E402
from billy.director import Director  # noqa: E402
from billy.hazard_hooks import NullHazardHooks  # noqa: E402
from billy.knowledge.cache import SolutionCache  # noqa: E402
from billy.knowledge.paths import LifePath, PathLessons  # noqa: E402
from billy.systems.nes import controller as c  # noqa: E402

LK = (3, 1, 2)
DEATH = c.SELECT   # a plan holding this button dies in the fake world


class _Raw:
    on_ground = True


class _Session:
    """State is (progress, dead). Every frame moves one px; DEATH kills."""

    def __init__(self, progress: int):
        self.state = (progress, False)

    @contextlib.contextmanager
    def search_mode(self):
        yield

    def clone_state(self) -> bytes:
        return json.dumps(self.state).encode()

    def restore(self, snap: bytes) -> None:
        self.state = tuple(json.loads(snap))

    def send_plan(self, plan) -> None:
        for s in plan:
            x, dead = self.state
            self.state = (x + s.frames, dead or bool(s.buttons & DEATH))

    def read_state(self):
        return type("St", (), {"frame": 0, "ram": b"", "rgb": None})()


class _Game:
    cli_name = "smb"

    def __init__(self, session: _Session):
        self.session = session
        self.elevation = 192

    def observe(self, frame, ram, rgb=None) -> Observation:
        x, dead = self.session.state
        return Observation(frame=frame, progress=x, score=0, level_label="4-2", level_key=LK,
                           dead=dead, summary="", ascii_map="", raw=_Raw(),
                           elevation=self.elevation)

    def search_area_advance(self, start_key, end_key) -> bool:
        return False

    remix_moved_on = search_area_advance


class _Reflex:
    def advance_plan(self, obs):
        return [Step(4, 0)]


class _Ledger:
    def __init__(self):
        self.drops: list = []

    def drop(self, lk, x, reason="fail"):
        self.drops.append((x, reason))


def _director(tmp_path, progress: int) -> Director:
    d = Director.__new__(Director)
    d.session = _Session(progress)
    d.game = _Game(d.session)
    d.reflex = _Reflex()
    d.hooks = NullHazardHooks()
    d.sections = None
    d.ledger = _Ledger()
    d.cache = SolutionCache(path=tmp_path / "solutions.jsonl")
    d.lessons = PathLessons(path=tmp_path / "lesson_paths.jsonl")
    d._life = LifePath()
    d._taught_demo_used = set()
    d._reachback_miss = set()
    d._reachback_reported = set()
    d._observe = lambda: d.game.observe(0, b"")
    return d


def _write_demo(root, start_x: int, frames: int, buttons: int = c.RIGHT) -> None:
    demos = root / "rl" / "demos" / "smb"
    demos.mkdir(parents=True, exist_ok=True)
    (demos / f"4_2_x{start_x}.demo.json").write_text(json.dumps({"steps": [[frames, buttons]]}))
    (demos / f"4_2_x{start_x}.state").write_bytes(json.dumps((start_x, False)).encode())


# --- looking at demos must not move the live game ------------------------------------------

def test_rejected_demo_leaves_live_game_where_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    _write_demo(tmp_path, start_x=235, frames=80)      # ends at 315, behind Billy at 346
    d = _director(tmp_path, progress=346)
    assert d._try_taught_demo(d._observe()) is None
    assert d.session.state == (346, False), "the demo check teleported the live game"


def test_unbankable_demo_leaves_live_game_where_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    _write_demo(tmp_path, start_x=300, frames=200, buttons=DEATH)
    d = _director(tmp_path, progress=346)
    assert d._try_taught_demo(d._observe()) is None
    assert d.session.state == (346, False)


def test_accepted_demo_still_warps_to_its_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    _write_demo(tmp_path, start_x=300, frames=200)     # ends at 500, past Billy
    d = _director(tmp_path, progress=346)
    assert d._try_taught_demo(d._observe()) == [Step(200, c.RIGHT)]
    assert d.session.state == (300, False)


# --- a line banked at another height is a guess until a clone proves it ---------------------

def test_other_height_line_that_dies_here_is_not_replayed(tmp_path):
    d = _director(tmp_path, progress=346)
    d.cache.put(LK, 346, [Step(60, DEATH)], reach_after=360, y=0)
    obs = d._observe()
    cached = d._cached_at(obs, on_ground=True, in_special=False)
    assert cached is not None, "still a known hazard — it should trigger a search"
    assert not d._replay_ok(obs, cached)
    assert d.session.state == (346, False)


def test_other_height_line_that_survives_here_is_replayed(tmp_path):
    d = _director(tmp_path, progress=346)
    d.cache.put(LK, 346, [Step(60, c.RIGHT)], reach_after=406, y=0)
    obs = d._observe()
    assert d._replay_ok(obs, d._cached_at(obs, on_ground=True, in_special=False))
    assert d.session.state == (346, False)


def test_exact_spot_line_replays_without_a_check(tmp_path):
    # Verifying exact hits injects timing drift (see run_attempt), so they must stay unchecked.
    d = _director(tmp_path, progress=346)
    d.cache.put(LK, 346, [Step(60, c.RIGHT)], reach_after=406, y=192)
    d._verify = lambda *a, **k: (_ for _ in ()).throw(AssertionError("verified an exact hit"))
    obs = d._observe()
    assert d._replay_ok(obs, d.cache.get(LK, 346, 192))


# --- a failure is charged to the line that ran ----------------------------------------------

def test_borrowed_failure_spares_the_innocent_local_line(tmp_path):
    d = _director(tmp_path, progress=346)
    local = d.cache.put(LK, 346, [Step(10, c.RIGHT)], reach_after=380, y=192)
    borrowed = d.cache.put(LK, 464, [Step(60, c.RIGHT)], reach_after=810, y=192)
    d._replay_failed(borrowed, LK, 346, 192)
    assert d.cache.get(LK, 346, 192) is local, "deleted a line that never ran"
    assert d.cache.get(LK, 464, 192) is borrowed, "it may still be right from its own spot"
    assert d._reachback(d._observe(), floor=local.reach_after) is None, "borrowed again after failing"


def test_exact_failure_still_drops_the_line(tmp_path):
    d = _director(tmp_path, progress=346)
    entry = d.cache.put(LK, 346, [Step(10, c.RIGHT)], reach_after=380, y=192)
    d._replay_failed(entry, LK, 346, 192)
    assert d.cache.get(LK, 346, 192) is None
    assert d.ledger.drops == [(346, "replay_fail")]


def test_hits_are_credited_to_the_line_that_ran(tmp_path):
    cache = SolutionCache(path=tmp_path / "solutions.jsonl")
    local = cache.put(LK, 346, [Step(10, c.RIGHT)], reach_after=380, y=192)
    borrowed = cache.put(LK, 464, [Step(60, c.RIGHT)], reach_after=810, y=192)
    cache.credit(borrowed)
    assert (local.hits, borrowed.hits) == (0, 1)
    assert SolutionCache(path=cache.path).get(LK, 464, 192).hits == 1
