"""Playing without a window, and the film he makes for whoever wants to watch (`billy/watching.py`, `billy/guided.py`)."""
import json
import os
import random
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
import pytest

import toy_rpg as toy
from billy import config, guided, sound, watching
from billy.controls import Controls
from billy.display import Display
from billy.knowledge.objectives import EXPLORE, Find, Objective


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sound, "OpenAL", None)                          # no test makes a noise
    monkeypatch.setattr(watching, "A_WHILE", 50)
    return tmp_path


class Console:
    """A made-up one. What is in its memory comes from everything that was pressed since it was switched on."""

    def __init__(self, stumbles_at: int | None = None):
        self.memory = self.shown = self.frames = 0
        self.stumbles_at = stumbles_at

    def skim(self, plan):
        for step in plan:
            assert step.frames > 0
            for _ in range(step.frames):
                self.memory = (self.memory * 31 + step.buttons + 1) % 2 ** 32
                self.frames += 1
                if self.frames == self.stumbles_at:
                    self.memory += 1

    def send_plan(self, plan):
        self.skim(plan)
        self.shown += 1

    def read_state(self):
        return SimpleNamespace(ram=self.clone_state())

    def clone_state(self):
        return self.memory.to_bytes(4, "big")

    def restore(self, state):
        self.memory = int.from_bytes(state, "big")

    def reset(self):
        self.memory = 0

    @contextmanager
    def search_mode(self):
        yield


@pytest.fixture
def him():
    """Billy, with his hands on a console."""
    session = Console()
    session.film = watching.Film(watching.film_of("toy"))
    hands = Controls(session)
    hands.reset()
    yield hands
    session.film.close()


def plays(hands, seed: int, times: int = 40) -> list[tuple[int, int]]:
    """He does something or other. The state after every frame of it."""
    dice, memories = random.Random(seed), []
    for _ in range(times):
        frames, buttons = dice.randint(1, 20), dice.randint(0, 255)
        looks_on = Console()
        looks_on.restore(hands.save())
        for _ in range(frames):
            looks_on.skim([watching.Step(1, buttons)])
            memories.append(looks_on.memory)
        hands.do((frames, buttons))
    return memories


def watch(name="toy", session=None, still_at_it=False) -> watching.Projector:
    show, = watching.in_the_can(name)
    return watching.Projector(show, session or Console(), still_at_it)


# --- the film -----------------------------------------------------------------------------------------------
def test_the_film_has_what_he_did_and_nothing_of_what_he_only_tried(him):
    was = plays(him, 1)
    before = him.save()
    with him.imagining():
        plays(him, 2)
        him.load(before)
        plays(him, 3)
    was += plays(him, 4)
    copy = Controls(Console())                                          # somebody else finds out how to go on
    copy.load(him.save())
    was += plays(copy, 5)
    him.carry_on_from(copy.save(), copy.pressed)
    him.load(before)                                                    # that was no good: once more from here
    was += plays(him, 6)
    film = watch()
    for n, memory in enumerate(was, 1):
        assert film.play(1) == 1 and film.frame == n and film.session.memory == memory
    assert film.play(1) == 0 and film.astray == 0 and film.show.frames == len(was)


def test_a_window_can_go_anywhere_in_it(him):
    was = plays(him, 1)
    him.load(him.save())
    was += plays(him, 2)
    film = watch()
    for frame in random.Random(3).sample(range(1, len(was)), 60):
        film.go_to(frame)
        assert film.frame == frame and film.session.memory == was[frame - 1]
    film.session.shown = 0
    film.go_to(100)
    assert film.session.shown == 0 and film.play(16) == 16 and film.session.shown == 1      # only what is to be seen
    film.go_to(-5)
    assert film.frame == 0
    film.go_to(10 ** 6)
    assert film.frame == len(was)


def test_the_film_is_still_getting_longer(him):
    was = plays(him, 1, times=3)
    film = watch()
    assert film.play(10 ** 6) == len(was)
    was += plays(him, 2, times=3)
    assert film.play(1) == 0
    whole = film.show.path.read_bytes()
    film.show.path.write_bytes(whole[:-3])                              # he is just writing down the last bit
    film.show.read_on()
    assert 0 < film.play(10 ** 6) and film.frame < len(was)
    film.show.path.write_bytes(whole)
    film.show.read_on()
    film.play(10 ** 6)
    assert film.frame == len(was) and film.session.memory == was[-1]


def test_after_a_break_he_goes_on_with_the_film(him):
    was = plays(him, 1)
    saved = him.save()
    film = watch()                                                      # somebody leaves the window open
    him._film.close()
    film.show.read_on()
    assert film.show.ended and not film.show.playing and watching.on_air() == []
    path = watching.film_of("toy")
    path.write_bytes(path.read_bytes() + b"P\x99")                      # as if he had been cut off in mid-word
    session = Console()
    session.film = watching.Film(path)
    again = Controls(session)
    again.load(saved)
    was += plays(again, 2)
    film.show.read_on()
    assert film.show.playing and len(watching.on_air()) == 1
    assert film.play(10 ** 6) == len(was) and film.session.memory == was[-1] and film.astray == 0
    session.film.close()


def test_a_console_that_goes_astray_is_put_right(him):
    was = plays(him, 1)
    film = watch(session=Console(stumbles_at=30))
    film.play(40)
    assert film.session.memory != was[39]
    film.play(100)
    assert film.session.memory == was[139] and film.astray == 1


def test_every_playthrough_is_a_film_of_its_own_and_the_best_one_stays(him):
    first = plays(him, 1)
    old = watch()
    him._film.done(best=True)
    assert not old.show.replaced                                        # nothing new yet
    him.reset()
    second = plays(him, 2)
    him._film.done(best=False)
    him.reset()
    plays(him, 3, times=5)
    best, = watching.in_the_can("toy", best=True)
    assert best.path.name == "toy.best.film" and best.frames == len(first) and not best.playing
    assert best.frames != len(second) != watch().show.frames
    assert old.show.replaced and old.play(10 ** 6) == len(first) and old.session.memory == first[-1]


# --- watching it --------------------------------------------------------------------------------------------
def test_a_window_begins_a_little_behind_him(him, monkeypatch):
    was = plays(him, 1)
    monkeypatch.setattr(watching, "BEHIND", 100)
    film = watch(still_at_it=True)
    assert film.next_picture() and film.frame == len(was) - 100 + 1
    film = watch()                                                      # an old one from the beginning
    assert film.next_picture() and film.frame == 1


def test_it_goes_faster_and_waits_if_it_has_caught_up(him, monkeypatch):
    was = plays(him, 1)
    monkeypatch.setattr(watching, "ENOUGH", 30)
    film = watch()
    film.change_speed()
    assert film.next_picture() and film.frame == 4
    while film.next_picture():
        pass
    assert film.frame == len(was) and film.about()[1].endswith("he is thinking")
    him.do((10, 1))
    film.show.read_on()
    assert not film.next_picture()                                      # that would be over in no time
    him.do((25, 1))
    film.show.read_on()
    assert film.next_picture() and "thinking" not in film.about()[1]
    him._film.close()
    him.do((3, 1))                                                      # nobody writes that down any more
    film.show.read_on()
    while film.next_picture():
        pass
    assert film.frame == len(was) + 35 and film.about()[1].endswith("that was it")


def test_from_one_goal_to_the_next(him, monkeypatch):
    monkeypatch.setattr(watching, "JUST_NOW", 5)
    monkeypatch.setattr(watching, "CLOSE", 20)
    at = []
    for n in range(4):
        him._film.caption([f"[{n + 1}/4] Goal", ""])
        him._film.caption([f"[{n + 1}/4] Goal", "looking around"])
        at.append(him.frames)
        plays(him, n, times=10)
    film = watch()
    assert film.show.chapters() == at
    film.next_picture()
    assert film.about() == ("[1/4] Goal", "0:00   looking around")
    for ask, frame in ((film.turn_on, at[1]), (film.turn_on, at[2]), (film.turn_back, at[1]), (film.turn_back, at[0]),
                       (film.turn_back, 0), (film.to_now, him.frames - 20)):
        ask()
        assert film.next_picture() and film.frame == frame + 1
    assert film.about()[0] == "[4/4] Goal"
    film.turn_on()                                                      # there is nothing after that
    assert film.next_picture() and film.frame == him.frames - 20 + 2


def test_a_game_that_has_stopped_is_not_on_air(him):
    assert watching.on_air() == [] or not watching.on_air()[0].ended
    plays(him, 1, times=2)
    assert [show.path.stem for show in watching.on_air()] == ["toy"] and watching.on_air("other") == []
    path = watching.film_of("toy")
    os.utime(path, (time.time() - 60,) * 2)                             # he was killed a while ago
    assert not watching.Show(path).playing


def test_an_emulator_without_a_window_shows_nothing():
    from billy.systems.nes.retro_session import RetroSession
    s = RetroSession.__new__(RetroSession)                              # no emulator needed for this
    s.env = SimpleNamespace(step=lambda action: (None, 0, False, False, {}), render=lambda: picture(s._frame),
                            em=SimpleNamespace(get_audio=lambda: beep(s._frame), get_audio_rate=lambda: 6000))
    s._viewer, s._show, s._frame, s._realtime = None, True, 0, True
    s._step_once(None)
    assert not s.watched and (s.sound().samples == beep(1)).all()
    shown = []
    s._viewer = SimpleNamespace(show=lambda frame, paced, sound: shown.append((frame[0, 0, 0], paced, sound.rate)))
    s._step_once(None)
    with s.search_mode():                                               # what he only tries out isn't shown
        s._step_once(None)
    assert s.watched and shown == [(2, True, 6000)]


def picture(n: int) -> np.ndarray:
    return np.full((224, 320, 3), n, np.uint8)


# --- the sound ----------------------------------------------------------------------------------------------
def beep(n: int, length: int = 100) -> np.ndarray:
    return np.full((length, 2), n, np.int16)


class Device:
    """A sound device that plays in real time, for nobody to hear. Its idea of a second may be off a bit."""

    def __init__(self, second: float = 1.0):
        self.heard, self.queued, self.since, self.closed = [], [], None, False
        self.second, self.speeds = second, [1.0]

    def lean(self, speed):
        self.speeds.append(speed)

    def _pass(self):
        while self.since is not None and self.queued and time.perf_counter() - self.since >= self.queued[0]:
            self.since += self.queued.pop(0)
        if not self.queued:
            self.since = None

    def queue(self, samples, rate):
        self._pass()
        self.heard.append(int(samples[0, 0]))
        self.queued.append(len(samples) / rate * self.second / self.speeds[-1])

    def waiting(self):
        self._pass()
        return sum(self.queued) - (time.perf_counter() - self.since if self.since is not None else 0)

    def playing(self):
        self._pass()
        return self.since is not None

    def start(self):
        self.since = time.perf_counter()

    def close(self):
        self.closed = True


def test_every_frame_is_heard_at_normal_speed():
    device = Device()
    speaker = sound.Speaker(lambda: device)
    began = time.perf_counter()
    for n in range(30):
        speaker.frame(sound.Sound(beep(n), 6000))
    assert device.heard == list(range(30)) and 0.35 < time.perf_counter() - began < 0.8
    assert device.playing() and sound.LAG / 2 < device.waiting() < 2 * sound.LAG
    time.sleep(2 * sound.LAG)                                           # he has to think for a moment
    assert not device.playing()
    for n in range(8):
        speaker.frame(sound.Sound(beep(n), 6000))
    assert device.playing()


@pytest.mark.parametrize("second", [0.99, 1.01])
def test_the_picture_sets_the_pace_and_the_sound_follows(second):
    device = Device(second)
    speaker = sound.Speaker(lambda: device)
    shown = []
    for n in range(90):
        speaker.frame(sound.Sound(beep(n), 6000))
        shown.append(time.perf_counter())
    assert abs(np.median(np.diff(shown)) - 1 / sound.FPS) < 0.0005
    leant = np.mean(device.speeds[40:])                                 # its queue would run dry, or fill up, otherwise
    assert (leant > 1) == (second > 1) and all(abs(speed - 1) <= sound.LEAN for speed in device.speeds)
    assert len(device.heard) == 90 and device.playing()


def test_pictures_are_handed_over_midway_between_two_refreshes():
    display = Display.__new__(Display)                                  # none of the computer's
    display.period, display.at, display._link = 1 / 59.97, 1000.0, None
    lasts, due, then = 1 / 60, 1000.0001, []
    for _ in range(3000):
        due, at = display.next(due, lasts)
        then.append((at - display.at) / display.period)
        display.at += display.period                                    # it goes on, and is never exact to the last digit
        display.at *= 1 + random.uniform(-1, 1) * 1e-9
    assert np.allclose(then, 1.5, atol=0.001)                           # one refresh each, and not one left out
    display.period, due, then = 1 / 120, display.at, []
    for _ in range(50):
        due, at = display.next(due, lasts)
        then.append((at - display.at) / display.period)
    assert np.allclose(np.diff(then), 2, atol=0.001)
    display.period, due, then = 1 / 75, display.at, []                  # five of these for four pictures
    for _ in range(400):
        due, at = display.next(due, lasts)
        then.append((at - display.at) / display.period)
    assert set(np.diff(then).round(3)) == {1, 2} and abs(due - display.at - 400 * lasts) < 1e-6
    display.period = 0.0                                                # no clock to go by
    assert display.next(5.0, 0.25) == (5.25, 5.25)


def test_sound_that_falls_behind_the_picture_is_left_out():
    device = Device()
    speaker = sound.Speaker(lambda: device)
    for n in range(5):
        speaker.frame(sound.Sound(beep(n, 600), 6000))                  # far too much for one frame
    assert device.heard == [0, 1, 2]


def test_a_machine_without_sound_still_plays_at_the_right_speed(capsys):
    def nothing():
        raise OSError("no sound device")
    speaker = sound.Speaker(nothing)
    began = time.perf_counter()
    for n in range(18):
        speaker.frame(sound.Sound(beep(n), 6000))
    assert 0.2 < time.perf_counter() - began < 0.6
    assert capsys.readouterr().out.count("[sound] off") == 1


# --- a session without a window ------------------------------------------------------------------------------
class ToyGame:
    """A game with a guide, on a console that has to be switched on before use."""
    name = "The Crown of the Moor"
    todo = None

    def __init__(self):
        self.log = []
        self.system = SimpleNamespace(connect=lambda: SimpleNamespace(
            wait_until_live=lambda: self.log.append("on"), close=lambda: self.log.append("off")))

    def by_the_guide(self, session, folder, say):
        assert self.log == ["on"] and isinstance(session.film, watching.Film)
        self.player = toy.Player(folder, todo=self.todo)
        self.player.say = say
        return self.player


def test_he_plays_the_guide_without_a_window(scratch, capsys):
    game = ToyGame()
    assert guided.run(game, "toy", playthroughs=2) == 0
    assert game.player.journal.playthrough == 3 and game.log[-1] == "off"
    out = capsys.readouterr().out
    assert "[1/" in out and "Playthrough 2 done" in out
    assert (scratch / "adventure" / "toy" / "journal.json").exists() and watching.on_air() == []
    assert sorted(f.name for f in (scratch / "watch").iterdir()) == ["toy.best.film", "toy.film"]


def test_asked_to_stop_he_goes_on_from_there_next_time():
    game = ToyGame()
    guided.run(game, "toy", minutes=1e-9)
    assert game.player.journal.playthrough == 1
    assert guided.run(ToyGame(), "toy") == 0


def test_a_window_is_told_what_he_is_at(him):
    desk = guided.Desk("toy", him._film)
    desk.say("[2/9] Train near Paseo")
    desk.say("      too hard for level 3")
    him.do((100, 0))
    desk.say("[3/9] Rest")
    show, = watching.on_air()
    assert show.caption(99) == ["[2/9] Train near Paseo", "too hard for level 3"]
    assert show.caption(100) == ["[3/9] Rest", ""]


def test_the_keys_open_a_window_and_stop_him(monkeypatch, him):
    opened = []

    class Window:
        def __init__(self, what, **_):
            opened.append(what[-1])

        def poll(self):
            return None

        def wait(self):
            return 0
    monkeypatch.setattr(guided.subprocess, "Popen", Window)
    desk = guided.Desk("toy", him._film)
    for key in "xww":
        desk.press(key)
    assert opened == ["toy"] and not desk.enough()                      # a second w doesn't open a second one
    desk.press("q")
    assert desk.enough()


def test_when_he_needs_help_he_says_with_what(capsys):
    game = ToyGame()
    game.todo = [Objective(EXPLORE, "cave", finds=(Find("F1", "Pearl"),), line=1)]          # it is somewhere else
    assert guided.run(game, "toy") == 2
    assert "Billy needs help" in capsys.readouterr().out


def test_starting_from_scratch_keeps_what_he_knew_beside_it(scratch):
    guided.run(ToyGame(), "toy")
    guided.forget("toy")
    guided.run(ToyGame(), "toy")
    guided.forget("toy")
    assert sorted(f.name for f in (scratch / "adventure").iterdir()) == ["toy.old1", "toy.old2"]
    guided.forget("toy")                                                # nothing there: nothing to do


def test_from_the_start_he_still_knows_what_he_has_learned(scratch):
    game = ToyGame()
    guided.run(game, "toy")
    book = scratch / "adventure" / "toy" / "journal.json"
    written = json.loads(book.read_text())
    book.write_text(json.dumps(written | {"next": 1, "frames": 500, "left_out": ["something"]}))        # half way
    again = guided.run(ToyGame(), "toy", again=True)
    after = json.loads(book.read_text())
    assert again == 0 and after["playthrough"] == written["playthrough"] + 1 and set(after["best"]) == set(written["best"])
    assert max(after["finished"]) == max(written["finished"])                      # the 500 don't count
    assert json.loads((scratch / "adventure" / "toy.old1" / "journal.json").read_text())["next"] == 1


def test_nothing_is_left_running(scratch, monkeypatch):
    monkeypatch.setattr(watching, "STALE", 0.01)
    before = set(threading.enumerate())
    guided.run(ToyGame(), "toy")
    time.sleep(0.1)
    assert set(threading.enumerate()) <= before
