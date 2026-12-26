"""Asking for help: Billy asks for a demo of the place that's stopping him NOW.

The regression these guard: the stuck log counted deaths for ever. Long after he had learned to pass
4-2 x=322 (64 deaths, all told) he went on asking about it, while every life was ending on 4-3. And at
most of the places he really was stuck, no state had been kept for a human to start from.
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import remix  # noqa: E402
from billy import config, stuck_trainer  # noqa: E402
from billy.abstractions import Decision, Game, Observation, ReflexPolicy, Step  # noqa: E402
from billy.director import Director  # noqa: E402
from billy.hazard_hooks import NullHazardHooks  # noqa: E402
from billy.knowledge import KnowledgeBase, SkillLibrary  # noqa: E402
from billy.stuck_trainer import StuckTracker, request_demo, withdraw_requests  # noqa: E402
from billy.systems.nes import controller as c  # noqa: E402

GO, KEY = c.RIGHT, c.SELECT      # KEY gets past anything in the toy world; only a human knows that
LK = (0, 1, 1)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every file Billy keeps, in a folder of its own."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    for name in ("LESSONS", "SOLUTIONS", "TAPES", "SKILLS", "LESSON_PATHS", "METRICS", "ROUTES"):
        monkeypatch.setattr(config, f"{name}_FILE", tmp_path / f"{name.lower()}.jsonl")
    monkeypatch.setattr(config, "CHECKPOINTS_DIR", tmp_path / "checkpoints")
    monkeypatch.setattr(remix, "REQUESTS_FILE", tmp_path / "demo_requests.jsonl")
    monkeypatch.setattr(remix, "CLEARED_FILE", tmp_path / "remix_cleared.jsonl")
    monkeypatch.setattr(stuck_trainer, "_tell_the_mac", lambda message: None)
    return tmp_path


def _requests(home) -> list[dict]:
    f = home / "demo_requests.jsonl"
    return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []


# --- where he is stuck now ------------------------------------------------------------------

def _lives(tracker, level, *ends, game="smb", stood=None, **kw):
    for x in ends:
        tracker.note_death(game, level, x, x - 10 if stood is None else stood, **kw)


def test_the_wall_is_where_lives_end_now_not_the_most_deaths_ever():
    t = StuckTracker()
    _lives(t, "4-2", *[322] * 10)
    _lives(t, "4-3", *[889] * 4)
    wall = t.wall("smb", threshold=4)
    assert (wall.level_label, wall.last_death_x, wall.deaths) == ("4-3", 889, 4)
    assert t.wall("smb_lost", threshold=4) is None


def test_getting_past_a_spot_takes_it_off_the_list():
    t = StuckTracker()
    _lives(t, "4-3", 889, 889, 889, 889)
    _lives(t, "4-3", 1074)                       # stood on 1064 before this life ended
    assert t.wall("smb", threshold=4) is None
    _lives(t, "4-3", 889, 889, 889)              # it can come back, but it starts again from nothing
    assert t.wall("smb", threshold=4) is None
    _lives(t, "4-3", 889)
    assert t.wall("smb", threshold=4).last_death_x == 889


def test_a_life_that_ends_sooner_leaves_the_wall_standing():
    t = StuckTracker()
    _lives(t, "4-3", 889, 889, 889, 889, 572, 572)
    assert t.wall("smb", threshold=4).last_death_x == 889


def test_flying_over_a_spot_is_not_getting_past_it():
    t = StuckTracker()
    _lives(t, "2-3", 1099, 1099, 1099)
    _lives(t, "2-3", 1170, stood=1080)           # a longer jump into the same gap
    assert t.wall("smb", threshold=3).last_death_x == 1099


def test_lives_that_end_a_step_apart_are_one_wall():
    t = StuckTracker()
    _lives(t, "4-3", 1303, 1335, 1329, 1310, stood=1200)
    wall = t.wall("smb", threshold=4)
    assert wall.deaths == 4 and wall.last_death_x == 1329, "the demo has to get past the furthest"


def test_leaving_an_area_beats_everything_in_it():
    t = StuckTracker()
    _lives(t, "4-2", *[2990] * 4, area=(3, 1, 1))
    _lives(t, "4-2", *[200] * 4, area=(3, 1, 2))
    t.passed("smb", "4-2", area=(3, 1, 1))
    assert t.wall("smb", threshold=4).last_death_x == 200
    t.passed("smb", "4-2")                       # cleared the level
    assert t.wall("smb", threshold=4) is None


def test_the_same_spot_in_another_area_is_another_place():
    t = StuckTracker()
    _lives(t, "4-2", 200, 200, area=(3, 1, 1))
    _lives(t, "4-2", 200, 200, area=(3, 1, 2))
    assert t.wall("smb", threshold=4) is None
    t.note_death("smb", "4-2", 900, 890, area=(3, 1, 1))     # further along, but somewhere else
    assert t.wall("smb", threshold=2).last_death_x == 200


def test_deaths_logged_before_dates_were_kept_are_history(home):
    (home / "stuck.json").write_text(json.dumps([
        {"game": "smb", "level_label": "4-2", "death_bucket": 20, "deaths": 64,
         "last_death_x": 322, "frontier_at_first": 864, "remediated": False,
         "captured_states": []}]))
    t = StuckTracker()
    assert t.wall("smb", threshold=4) is None
    _lives(t, "4-2", 322)
    assert t.records[("smb", "4-2", 20)].deaths == 1


def test_a_spot_he_has_just_worked_out_gets_a_chance_first():
    t = StuckTracker()
    _lives(t, "4-3", 572, 572, 572, 572)
    t.note_solved("smb", "4-3", 572)
    assert t.wall("smb", threshold=4) is None
    _lives(t, "4-3", 572)                        # it didn't work after all
    assert t.wall("smb", threshold=4).deaths == 5


def test_the_log_survives_a_restart():
    t = StuckTracker()
    _lives(t, "4-2", 322, 322, area=(3, 1, 1))
    t.note_way_in("smb", "4-2", 322, "/somewhere/4_2_x200.state")
    wall = StuckTracker().wall("smb", threshold=2)
    assert wall.way_in == "/somewhere/4_2_x200.state" and tuple(wall.area) == (3, 1, 1)


# --- the request itself -----------------------------------------------------------------------

def _wall(level, x, lives=4, game="smb"):
    return stuck_trainer.StuckRecord(level_label=level, death_bucket=x // 16, game=game,
                                     deaths=lives, last_death_x=x, way_in=f"/s/{level}_x{x - 100}")


def test_a_new_wall_replaces_the_last_request_for_that_game(home):
    assert request_demo("zelda", _wall("overworld #121", 3433, game="zelda"))
    assert request_demo("smb", _wall("4-2", 322))
    assert request_demo("smb", _wall("4-3", 889))
    assert [(r["game"], r["level_label"], r["death_x"]) for r in _requests(home)] == [
        ("zelda", "overworld #121", 3433), ("smb", "4-3", 889)]
    inbox = (home / "remix_inbox.txt").read_text()
    assert "4-3" in inbox and "#121" in inbox and "4-2" not in inbox


def test_the_same_wall_is_asked_for_once_but_kept_fresh(home, monkeypatch):
    told = []
    monkeypatch.setattr(stuck_trainer, "_tell_the_mac", told.append)
    assert request_demo("smb", _wall("4-3", 889, lives=4))
    assert not request_demo("smb", _wall("4-3", 895, lives=8))
    row, = _requests(home)
    assert (row["deaths"], row["state"]) == (8, "/s/4-3_x795") and len(told) == 1


def test_a_request_is_withdrawn_for_that_game_only(home):
    request_demo("zelda", _wall("overworld #121", 3433, game="zelda"))
    request_demo("smb", _wall("4-3", 889))
    withdraw_requests("smb")
    assert [r["game"] for r in _requests(home)] == ["zelda"]
    withdraw_requests("zelda")
    assert _requests(home) == [] and not (home / "remix_inbox.txt").exists()


# --- whole attempts, on a toy game ------------------------------------------------------------

class _Raw:
    def __init__(self, on_ground, frame):
        self.on_ground, self.frame, self.x_speed, self.enemies = on_ground, frame, 0, []


class _World:
    """A corridor: one px a frame while RIGHT is held. Crossing `kills` ends a life, `blocks` just
    stops him, he can't set foot anywhere in `air`, standing around in `ambush` for a second ends a
    life too, and reaching `maze` puts him back 100px. A `pipe` (at, out) takes him to the far side of
    the level, where `far_kills` and `far_blocks` count instead."""

    def __init__(self, kills=None, blocks=None, air=range(0), ambush=range(0), maze=None,
                 pipe=None, far_kills=None, far_blocks=None):
        self.kills, self.blocks, self.air, self.ambush, self.maze = kills, blocks, air, ambush, maze
        self.pipe, self.far_kills, self.far_blocks = pipe, far_kills, far_blocks
        self.x, self.dead, self.idle, self.far, self.frame, self._slots = 40, False, 0, 0, 0, {}

    def reset(self):
        self.x, self.dead, self.idle, self.far = 40, False, 0, 0

    def blocked(self):
        return self.x + 1 == (self.far_blocks if self.far else self.blocks)

    def wait_until_live(self, timeout_s=0):
        pass

    @contextlib.contextmanager
    def search_mode(self):
        yield

    @contextlib.contextmanager
    def thinking(self, lines):
        yield

    def takeover_requested(self):
        return False

    def read_state(self):
        return SimpleNamespace(frame=self.frame, ram=b"", rgb=None)

    def clone_state(self) -> bytes:
        return json.dumps([self.x, self.dead, self.idle, self.far]).encode()

    def restore(self, snap: bytes) -> None:
        self.x, self.dead, self.idle, self.far = json.loads(snap)

    def save_state(self, slot=0):
        self._slots[slot] = self.clone_state()

    def load_state(self, slot=0):
        self.restore(self._slots[slot])

    def send_plan(self, plan) -> None:
        for s in plan:
            for _ in range(s.frames):
                self.frame += 1
                if self.dead or not s.buttons & GO:
                    self.idle += 1
                    self.dead = self.dead or (self.x in self.ambush and self.idle >= 60)
                    continue
                self.idle = 0
                knows = s.buttons & KEY
                if self.blocked() and not knows:
                    continue
                self.x += 1
                self.dead = self.x == (self.far_kills if self.far else self.kills) and not knows
                if self.x == self.maze:
                    self.x -= 100
                if self.pipe and not self.far and self.x == self.pipe[0]:
                    self.x, self.far = self.pipe[1], 1


class _Reflex(ReflexPolicy):
    def __init__(self, world):
        self.world = world

    def reset(self, obs):
        pass

    def note_level_advance(self, obs):
        pass

    def step(self, obs):
        stuck = self.world.blocked()
        return Decision([Step(4, GO)], needs_billy=stuck, note="stuck" if stuck else "go")

    def advance_plan(self, obs):
        return [Step(4, GO)]

    def danger_candidates(self, obs):
        return [[Step(8, GO)], [Step(8, GO | c.A)]]


class _Toy(Game):
    name = cli_name = "toy"

    def __init__(self, world, exempt=False):
        self.world, self._exempt = world, exempt
        self.system = SimpleNamespace(name="nes", controller=c, connect=lambda: world)

    def observe(self, frame, ram, rgb=None):
        w = self.world
        return Observation(frame=frame, progress=w.x, score=0, level_label="1-1", level_key=LK,
                           dead=w.dead, summary="", ascii_map="", raw=_Raw(w.x not in w.air, frame),
                           part=w.far)

    def boot(self, session):
        session.reset()
        return self.observe(0, b"")

    def make_reflex(self):
        return _Reflex(self.world)

    def hazard_hooks(self):
        hooks = NullHazardHooks()
        hooks.stall_break_exempt = lambda obs: self._exempt      # as Zelda's screen edges are
        return hooks


def _play(world, attempts=1, **kw) -> Director:
    kb = KnowledgeBase(path=config.LESSONS_FILE)
    d = Director(_Toy(world, **kw), kb, use_llm=False, skills=SkillLibrary())
    d.run_session(attempts)
    return d


def _start_state(row) -> tuple[int, bool]:
    x, dead, _idle, _far = json.loads(Path(row["state"]).read_bytes())
    return x, dead


def test_he_asks_about_the_spot_that_ended_his_lives(home):
    _play(_World(kills=400))                      # one attempt, so he must ask after the last one too
    row, = _requests(home)
    assert (row["game"], row["level_label"], row["death_x"], row["deaths"]) == ("toy", "1-1", 400, 4)
    x, dead = _start_state(row)
    assert not dead and 200 <= x <= 400 - 56, "alive, close by, and with room to run"


def test_there_is_always_somewhere_to_start_from(home):
    # He is in the air for the last 230px, so there is no footing in the usual range (2-3 x=1099).
    _play(_World(kills=400, air=range(170, 400)))
    row, = _requests(home)
    x, dead = _start_state(row)
    assert not dead and 130 <= x < 170


def test_you_start_where_nothing_gets_you_while_you_look_around(home):
    # 4-2 x=2990: from the nearest place to start, an enemy had you after one second.
    _play(_World(kills=400, ambush=range(230, 400)))
    row, = _requests(home)
    x, dead = _start_state(row)
    assert not dead and 150 <= x < 230


def test_he_stops_asking_once_he_gets_past_it(home):
    world = _World(kills=400)
    d = _play(world)
    assert len(_requests(home)) == 1
    world.kills = 700                             # he can do it now, and falls at the next thing
    d.run_session(1)
    row, = _requests(home)
    assert row["death_x"] == 700


def test_he_does_not_ask_about_a_spot_he_can_pass_even_if_nothing_else_stops_him(home, monkeypatch):
    monkeypatch.setattr(config, "MAX_ATTEMPT_FRAMES", 1500)
    world = _World(kills=400)
    d = _play(world)
    world.kills = None
    d.run_session(1)
    assert _requests(home) == []


def test_a_dead_end_is_a_wall_too(home):
    d = _play(_World(blocks=400))
    assert d.stuck.wall("toy", threshold=1).last_death_x == 399
    row, = _requests(home)
    assert row["death_x"] == 399 and _start_state(row)[0] <= 399 - 56


# 4-2's exit pipe goes from x=2990 to x=2872: another place, further back, under the same level_key.

def test_the_two_sides_of_a_pipe_are_two_places(home, monkeypatch):
    monkeypatch.setattr(config, "RESPAWNS_PER_ATTEMPT", 1)
    world = _World(kills=380, pipe=(400, 300), far_kills=390)
    d = _play(world)                              # two lives go before the pipe
    world.kills = None
    d.run_session(1)                              # he gets through it, and loses two after it
    assert _requests(home) == []
    d.run_session(1)
    assert _requests(home)[0]["death_x"] == 390, "four in the same place are a wall"


def test_mario_knows_which_side_of_the_pipe_he_is_on():
    ram = bytearray(2048)
    ram[0x000E], ram[0x0086], ram[0x075F], ram[0x075C], ram[0x0760], ram[0x07F8] = 8, 100, 3, 1, 2, 3
    game = remix._game("smb")
    ram[0xE7:0xE9] = 0xDA, 0xAC                   # 4-2 underground
    before = game.observe(0, bytes(ram))
    ram[0xE7:0xE9] = 0x90, 0xA6                   # its exit
    after = game.observe(0, bytes(ram))
    assert before.level_key == after.level_key and before.place != after.place


def test_you_start_on_his_side_of_the_pipe(home):
    _play(_World(pipe=(400, 300), far_kills=400))
    row, = _requests(home)
    x, dead, _idle, far = json.loads(Path(row["state"]).read_bytes())
    assert row["death_x"] == 400 and far and not dead and x <= 400 - 56


def test_looking_for_a_way_on_before_the_pipe_does_not_wear_out_his_patience_after_it(home, monkeypatch):
    monkeypatch.setattr(config, "MAX_ATTEMPT_FRAMES", 1500)
    looked = [0, 0]

    def candidates(self, obs):                    # it takes him six looks to find each way on
        looked[obs.part] += 1
        return [[Step(8, GO | KEY if looked[obs.part] >= 6 else GO)]]
    monkeypatch.setattr(_Reflex, "danger_candidates", candidates)
    _play(_World(blocks=390, pipe=(400, 300), far_blocks=390))
    assert looked[1] >= 6 and _requests(home) == []


def test_searching_in_vain_ends_the_attempt_and_he_asks(home, monkeypatch):
    # Zelda #121: exempt from the stall breaker at a screen's edge, he searched there for ever and
    # the attempt never ended, so he never asked.
    monkeypatch.setattr(config, "MAX_ATTEMPT_FRAMES", 100_000)
    d = _play(_World(blocks=400), exempt=True)
    assert d.session.frame < 20_000
    row, = _requests(home)
    assert row["death_x"] == 399


def test_going_round_in_circles_is_being_stuck_too(home, monkeypatch):
    # Phantasy Star: 35,284 of an attempt's 36,000 frames went by with nothing new, and he never asked.
    monkeypatch.setattr(config, "MAX_ATTEMPT_FRAMES", 100_000)
    d = _play(_World(maze=400))
    assert d.session.frame < 20_000
    row, = _requests(home)
    assert 390 <= row["death_x"] < 400, "the furthest he got, wherever he was when he gave up"
    assert _start_state(row)[0] <= 400 - 56


def test_giving_up_teaches_him_as_much_as_dying(home, monkeypatch):
    # Lost Levels 1-2 x=1698: he hung about until the clock killed him, and only then looked for the
    # answer: a jump from further back. Now that he gives up sooner, he has to look then.
    monkeypatch.setattr(_Reflex, "danger_candidates", lambda self, obs: [
        [Step(60, GO | KEY)] if 345 <= obs.progress < 375 else [Step(8, GO)]])
    _play(_World(blocks=400))
    assert _requests(home) == []


def test_he_does_not_ask_where_a_demo_cannot_teach_him(home, monkeypatch):
    monkeypatch.setattr(_Toy, "takes_demos", False, raising=False)
    _play(_World(kills=400))
    assert _requests(home) == []


def test_a_spot_he_works_out_himself_is_not_asked_about(home, monkeypatch):
    monkeypatch.setattr(Director, "_keep_lesson", lambda self, obs, trail: True)
    _play(_World(kills=400))
    assert _requests(home) == []


def test_the_trainer_cannot_search_for_ever(home, monkeypatch):
    # Now that he works on the right wall, the 1-3 lift trainer is within reach, and it has no limit.
    monkeypatch.setattr(config, "DEEP_SEARCH_FRAMES", 2_000)

    def endless(session, *args, **kw):
        while True:
            session.send_plan([Step(10, 0)])
    monkeypatch.setattr("billy.director.remediate", endless)
    monkeypatch.setattr(NullHazardHooks, "stuck_remedy", lambda self, label, x:
                        stuck_trainer.StuckRemedy("frame_search", label, x, x + 24))
    _play(_World(kills=400))
    assert len(_requests(home)) == 1, "the trainer gave up, so he asks"


# --- what Remix shows ---------------------------------------------------------------------------

def _way_in(home, name) -> str:
    p = home / "rl" / "states" / "auto" / "smb" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"STATE")
    return str(p)


def test_remix_shows_the_wall_he_is_at_and_drops_the_one_he_beat(home):
    request_demo("smb", _wall("4-2", 322))
    t = StuckTracker()
    _lives(t, "4-2", *[322] * 5)
    t.passed("smb", "4-2")
    _lives(t, "4-3", *[889] * 4)
    t.note_way_in("smb", "4-3", 889, _way_in(home, "4_3_d55_x769.state"))
    wall, = remix._open_walls(["smb"])
    assert (wall["level_label"], wall["death_x"]) == ("4-3", 889)
    assert wall["state"].endswith("4_3_d55_x769.state")
    assert [r["level_label"] for r in _requests(home)] == ["4-3"]


def test_remix_drops_a_request_whose_deaths_are_old_history(home):
    # The user's own files on the day this was fixed: nothing in them says he is stuck there now.
    (home / "stuck.json").write_text(json.dumps([
        {"game": "smb", "level_label": "4-2", "death_bucket": 20, "deaths": 64,
         "last_death_x": 322, "remediated": False, "captured_states": []},
        {"level_label": "overworld #120", "death_bucket": 141, "deaths": 141,
         "last_death_x": 2264, "remediated": False, "captured_states": []}]))
    (home / "demo_requests.jsonl").write_text(
        json.dumps({"game": "smb", "level_label": "4-2", "death_x": 322, "state": ""}) + "\n"
        + json.dumps({"game": "zelda", "level_label": "overworld #120", "death_x": 2264,
                      "state": ""}) + "\n")
    assert remix._open_walls(["smb", "zelda"]) == []
    assert _requests(home) == []


def test_scouting_stops_as_soon_as_he_is_stuck(home, monkeypatch):
    world = _World(kills=400)
    monkeypatch.setattr(remix, "_game", lambda key: _Toy(world))
    monkeypatch.setattr(world, "close", lambda: None, raising=False)
    played = []
    run_attempt = Director.run_attempt
    monkeypatch.setattr(Director, "run_attempt",
                        lambda self, n: played.append(n) or run_attempt(self, n))
    remix._scout("toy", 6)
    assert played == [1]


# --- a demo at a wall ------------------------------------------------------------------------------

def _smb_obs(progress, key=(3, 1, 1), on_ground=True):
    return Observation(frame=0, progress=progress, score=0, level_label="4-2", level_key=key,
                       dead=False, summary="", ascii_map="",
                       raw=SimpleNamespace(in_play=True, on_ground=on_ground))


def test_a_demo_is_done_when_you_land_not_while_you_are_over_the_pit():
    game = remix._game("smb")
    req, start = {"level_label": "4-2", "death_x": 889}, _smb_obs(780)
    assert not game.remix_win(_smb_obs(930, on_ground=False), req, start)
    assert game.remix_win(_smb_obs(930), req, start)


def test_going_down_the_exit_pipe_gets_past_a_dead_end():
    # 4-2 x=2990: the way on is a pipe, where progress starts again from nothing.
    game = remix._game("smb")
    req, start = {"level_label": "4-2", "death_x": 2990}, _smb_obs(2900)
    assert game.remix_win(_smb_obs(40, key=(3, 1, 2)), req, start)
    from billy.teleop import verify_demo
    session = SimpleNamespace(search_mode=contextlib.nullcontext, restore=lambda s: None,
                              send_plan=lambda p: seen.pop(0),
                              read_state=lambda: SimpleNamespace(frame=0, ram=b"", rgb=None))
    seen = [_smb_obs(2900), _smb_obs(40, key=(3, 1, 2))]
    game.observe = lambda *a: seen[0]
    assert verify_demo(session, game, b"", [Step(60, c.DOWN)]).bankable


def test_in_zelda_any_moment_he_is_alive_on_that_screen_will_do():
    # He fell the moment he walked onto #125: his score there never changed, so every place to start
    # looked "too close to the spot" and Remix had to turn you away.
    game = remix._game("zelda")
    req = {"level_label": "overworld #125", "death_x": 3997}

    def at(screen, dead=False):
        return Observation(frame=0, progress=3997, score=0, level_label=screen,
                           level_key=("overworld", 125), dead=dead, summary="", ascii_map="",
                           raw=SimpleNamespace(in_play=True))
    assert game.remix_dropin_is_safe(at("overworld #125"), req)
    assert not game.remix_dropin_is_safe(at("overworld #125", dead=True), req)
    assert not game.remix_dropin_is_safe(at("overworld #124"), req)


def test_crossing_to_the_next_screen_counts_in_zelda_even_if_the_score_does_not():
    # The demo of #124 ended safely on #125 with the score up by 1, and was thrown away.
    from billy.teleop import verify_demo

    def at(screen, progress):
        return Observation(frame=0, progress=progress, score=0, level_label=f"overworld #{screen}",
                           level_key=("overworld", screen), dead=False, summary="", ascii_map="",
                           raw=SimpleNamespace(in_play=True, map_location=screen))

    def verify(end):
        game, seen = remix._game("zelda"), [at(124, 3996), end]
        game.observe = lambda *a: seen[0]
        session = SimpleNamespace(search_mode=contextlib.nullcontext, restore=lambda s: None,
                                  send_plan=lambda p: seen.pop(0),
                                  read_state=lambda: SimpleNamespace(frame=0, ram=b"", rgb=None))
        return verify_demo(session, game, b"", [Step(60, c.RIGHT)],
                           min_progress=game.remix_min_progress())
    assert verify(at(125, 3997)).bankable
    assert not verify(at(124, 4010)).bankable, "a few steps on the same screen are still nothing"


def test_waiting_for_the_next_level_is_not_a_dead_end(home, monkeypatch):
    # After the flag, Mario stands at the castle door while the time that is left is counted: the quicker he was, the
    # longer. In 3-3 and 4-3 Billy took that for a dead end, gave up an attempt he had won, and dropped what got him there.
    monkeypatch.setattr(_Toy, "already_won", lambda self, obs: obs.level_key == LK and self.world.x == 399, raising=False)
    world = _World(blocks=400)
    ceremony = [0]
    send = world.send_plan

    def send_plan(plan):
        send(plan)
        ceremony[0] = ceremony[0] + sum(s.frames for s in plan) if world.x == 399 else 0
    monkeypatch.setattr(world, "send_plan", send_plan)
    observe = _Toy.observe
    monkeypatch.setattr(_Toy, "observe", lambda self, *a: dataclasses.replace(
        observe(self, *a), **({"level_key": (LK[0], LK[1] + 1, 0), "progress": 0} if ceremony[0] >= 2000 else {})))
    monkeypatch.setattr(config, "MAX_ATTEMPT_FRAMES", 5000)
    d = Director(_Toy(world), KnowledgeBase(path=config.LESSONS_FILE), use_llm=False, skills=SkillLibrary())
    d.repeat_level = True
    result, = d.run_session(1)
    assert result.outcome.lower() == "clear"


def test_mario_has_won_once_he_is_on_the_flag_or_on_his_way_into_the_castle():
    ram = bytearray(2048)
    game = remix._game("smb")
    won = {}
    for state in (4, 5, 7, 8):
        ram[0x000E], ram[0x0086], ram[0x07F8] = state, 100, 3
        won[state] = game.already_won(game.observe(0, bytes(ram)))
    assert won == {4: True, 5: True, 7: False, 8: False}
