"""Thinking before acting: playing something through on copies of the game, then doing what went best.

An emulator run is deterministic: from the same moment, the same buttons give the same result, dice included. So
a fight that went well on a copy goes exactly as well for real, and carrying on from the state the copy ended in is
the same as having pressed its buttons. They are only pressed again when somebody is watching.

stable-retro allows one emulator per process, so each copy is a small worker process with a game of its own. There are two
ways to put them to work: many small tries, shared out among them (`rehearse`), or a race, where each goes about the whole
job in its own way (`Copies.race`).
"""
from __future__ import annotations

import logging
import multiprocessing as mp
import os
import pickle
import threading
import time
from abc import abstractmethod
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from typing import Any, NamedTuple, Protocol

from ..controls import Presses
from . import Skill

log = logging.getLogger(__name__)

MODEST = 10                    # thinking uses whatever the machine has to spare, but whatever else goes on comes first
START_LIMIT = 30               # seconds for the copies to come up
PLAY_LIMIT = 120               # seconds for a round of rehearsals ...
RACE_LIMIT = 1200              # ... and for a race

class Stage(Protocol):
    """A game things can be tried out in. A real one has `controls.Controls`."""
    pressed: Presses           # everything pressed so far
    watched: bool              # is somebody looking?

    def do(self, *presses: tuple[int, int]) -> None: ...
    def save(self) -> bytes: ...
    def load(self, state: bytes) -> None: ...
    def imagining(self) -> AbstractContextManager: ...      # whatever happens inside is undone afterwards, unseen
    def carry_on_from(self, state: bytes, pressed: Presses) -> None: ...


class Take(NamedTuple):
    """One way of playing it, how it went, and the game as it was at the end. A piece that went on from another
    take has everything that was pressed for that one too."""
    line: Any
    outcome: Any
    state: bytes
    pressed: Presses
    steps: tuple = ()          # what it was made of, if somebody wants to go the same way again: see `leaping.py`


class Rehearsing(Skill):
    """Play it through on copies of the game first, then do what went best."""

    name = "rehearse"

    stage: Stage
    copies: Copies | None = None

    @abstractmethod
    def play(self, line: Any) -> Any:
        """Play it this way from where the game stands, and say how it went."""

    @abstractmethod
    def worth(self, outcome: Any) -> Any:
        """How good that was: anything that can be compared, bigger is better."""

    def will_do(self, outcome: Any) -> bool:
        """With no copies to play side by side: is this good enough to stop looking?"""
        return False

    race: Race | None = None   # the one he is in, if he is one of the copies

    def best_of(self, lines: Sequence[Any], so_far: Take | None = None) -> Take:
        """The best way to play it among these (and the one before)."""
        takes = [so_far] if so_far else []
        for take in self.rehearse([(None, line) for line in lines]):
            takes.append(take)
            if not self.copies and self.will_do(take.outcome):
                break
        return max(takes, key=lambda t: self.worth(t.outcome))

    def do(self, take: Take) -> Any:
        """Do for real what a rehearsal did: button for button if somebody is looking."""
        if self.stage.watched:
            self.stage.do(*take.pressed)
        else:
            self.stage.carry_on_from(take.state, take.pressed)
        return take.outcome

    def rehearse(self, tries: Sequence[tuple[Take | None, Any]], how: str = "play") -> Iterator[Take]:
        """Play every line, each from the end of a take or (None) from where the game stands. `how` is the method
        that plays one."""
        if self.copies:
            here = self.stage.save()
            results = self.copies.run([(after.state if after else here, how, (line,)) for after, line in tries])
            if results is not None:
                for (after, line), (outcome, state, pressed) in zip(tries, results):
                    yield Take(line, outcome, state, (after.pressed if after else []) + pressed)
                return
        for after, line in tries:
            before = len(self.stage.pressed)
            with self.stage.imagining():
                if after:
                    self.stage.load(after.state)
                outcome = getattr(self, how)(line)
                take = Take(line, outcome, self.stage.save(),
                            (after.pressed if after else []) + self.stage.pressed[before:])
            yield take


# --- the copies ----------------------------------------------------------------------------------------------
_player: Any = None            # in a worker: whoever plays on this copy of the game
_trouble = ""
_board: Any = None             # where the racers see how the race stands: its number, when it ends, the best so far
NUMBER, ENDS, BEST = range(3)


class Race:
    """What one of the copies knows of the race it is in."""

    def __init__(self, number: int, began: float, grace: float, a_moment: float) -> None:
        self.number, self.began, self.grace, self.a_moment = number, began, grace, a_moment

    @property
    def over(self) -> bool:
        return _board[NUMBER] != self.number or time.monotonic() > _board[ENDS]

    @property
    def best(self) -> float:
        """The least that anybody has done it for so far."""
        return _board[BEST]

    def done(self, cost: float) -> None:
        """One way of doing it, for that much. From the first one on there is a little time left to do better."""
        now = time.monotonic()
        _board[BEST] = min(cost, _board[BEST])
        _board[ENDS] = min(_board[ENDS], now + max(self.a_moment, self.grace * (now - self.began)))


def _start(open_copy: Callable[[], Rehearsing], board: Any) -> None:
    """Runs once in each worker. One that can't start says so when asked, or the pool would replace it for ever."""
    global _player, _trouble, _board
    os.environ["BILLY_HEADLESS"] = os.environ["BILLY_TURBO"] = "1"
    if hasattr(os, "nice"):
        os.nice(MODEST)
    if parent := mp.parent_process():
        threading.Thread(target=lambda: (parent.join(), os._exit(1)), daemon=True).start()     # not a minute longer
    _board = board
    try:
        _player = open_copy()
    except Exception as e:                # noqa: BLE001  (whatever it was, it is reported, not hidden)
        _trouble = f"{type(e).__name__}: {e}"


def _from(state: bytes) -> Any:
    """Whoever plays here, with the game at that moment."""
    if _player is None:
        raise RuntimeError(_trouble or "the copy of the game never started")
    _player.stage.load(state)
    _player.stage.pressed, _player.race = [], None
    return _player


def _run(job: tuple[bytes, str, tuple]) -> tuple[Any, bytes, Presses]:
    state, name, args = job
    player = _from(state)
    result = getattr(player, name)(*args)
    return result, player.stage.save(), player.stage.pressed


def _run_in_a_race(job: tuple[Race, bytes, Any]) -> Any:
    race, everything, way = job
    if race.over:
        return None
    state, name, args = pickle.loads(everything)
    player = _from(state)
    player.race = race
    return getattr(player, name)(*args, way)


class Copies:
    """A few copies of a game, started when first needed. `open_copy` opens one, in a process of its own, and
    returns whoever plays on it; it has to be a plain function of a module."""

    def __init__(self, open_copy: Callable[[], Rehearsing], workers: int | None = None, racing: bool = False) -> None:
        """`racing`: they won't have to wait for each other, so there can be more of them."""
        if workers is None:
            asked, cores = os.environ.get("BILLY_PARALLEL_SEARCH", ""), os.cpu_count() or 2
            workers = int(asked) if asked.isdigit() else max(2, min(8, cores - 2)) if racing else min(4, cores // 2)
        self.open_copy, self.workers = open_copy, workers
        self._pool = self._board = None

    def __bool__(self) -> bool:
        return self.workers > 1

    def run(self, jobs: list[tuple[bytes, str, tuple]]) -> list[tuple[Any, bytes, Presses]] | None:
        """Play every job (a state to start from, a method, its arguments); for each, its result, the state it
        ended in and what was pressed. None if the copies aren't working: they are given up on, and the caller goes
        on alone."""
        try:
            return self._open().map_async(_run, jobs, chunksize=1).get(PLAY_LIMIT + START_LIMIT)
        except Exception as e:            # noqa: BLE001
            return self._give_up(e)

    def race(self, state: bytes, name: str, args: tuple, ways: Sequence[Any], grace: float = 0.5,
             a_moment: float = 0.0) -> list | None:
        """The same job for every copy, each in its own way: from this state, the method with these arguments and one of
        `ways` as the last. Whoever has done it tells the others for how much (`Race.done`), and from the first one on
        they all have a little longer to do better: `grace` times as long as it took, or `a_moment`, in seconds.
        Everything they got except for None, or None if the copies aren't working."""
        try:
            pool, board, began = self._open(), self._board, time.monotonic()
            board[ENDS], board[BEST] = began + RACE_LIMIT, float("inf")
            board[NUMBER] += 1
            race, everything = Race(int(board[NUMBER]), began, grace, a_moment), pickle.dumps(
                (state, name, args), pickle.HIGHEST_PROTOCOL)
            got = pool.map_async(_run_in_a_race, [(race, everything, way) for way in ways[:self.workers]], chunksize=1)
            return [result for result in got.get(RACE_LIMIT + START_LIMIT) if result is not None]
        except Exception as e:            # noqa: BLE001
            return self._give_up(e)

    def _open(self) -> Any:
        if self._pool is None:
            context = mp.get_context("spawn")
            self._board = context.Array("d", 3, lock=False)
            self._pool = context.Pool(self.workers, _start, (self.open_copy, self._board))
        return self._pool

    def _give_up(self, why: Exception) -> None:
        log.warning("rehearsing side by side doesn't work here (%s: %s); going on with one copy", type(why).__name__, why)
        self.close()
        self.workers = 0

    def close(self) -> None:
        if self._pool is not None:
            self._pool.terminate()
            self._pool.join()
            self._pool = None
