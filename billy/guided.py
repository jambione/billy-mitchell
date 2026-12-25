"""Playing a game by its guide, without a window unless somebody asks for one.

`python run.py --game psii` comes here. Billy works through the guide's objectives as fast as the machine allows and
saves as he goes. In his terminal, the w key opens a window on the game (`watch.py`; it plays the film he makes, so
neither has to wait for the other) and q stops him at his next save.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import config, watching
from .abstractions import Game
from .skills import NeedsHelp

ROOT = Path(__file__).resolve().parents[1]


def folder_for(name: str) -> Path:
    """Where his place in the guide and what he has learned are kept."""
    return config.DATA_DIR / "adventure" / name


def forget(name: str) -> None:
    """Start over: from the first objective, knowing nothing. What was there is kept beside it, just in case."""
    folder = folder_for(name)
    if folder.exists():
        folder.rename(old := _beside(folder))
        print(f"[run] Billy starts from scratch; what he knew is kept in {old}.")


def _beside(folder: Path) -> Path:
    n = 1
    while (old := folder.with_name(f"{folder.name}.old{n}")).exists():
        n += 1
    return old


class Desk:
    """What goes on around the game: what he says, what is typed at him, and the film for a window."""

    def __init__(self, name: str, film: watching.Film, minutes: float | None = None) -> None:
        self.name, self.film = name, film
        self.until = time.monotonic() + 60 * minutes if minutes else None
        self.stopping = False
        self.headline = ""
        self.window: subprocess.Popen | None = None
        self._log = film.path.with_suffix(".log")           # what a window had to say for itself

    def say(self, text: str) -> None:
        print(text, flush=True)
        if text.startswith("["):
            self.headline = text
        self.film.caption([self.headline, "" if text is self.headline else text.strip()])

    def enough(self) -> bool:
        return self.stopping or self.until is not None and time.monotonic() > self.until

    def open_window(self) -> None:
        if self.window is not None and self.window.poll() is None:
            return                                          # there is one already
        with self._log.open("w") as log:
            self.window = subprocess.Popen([sys.executable, str(ROOT / "watch.py"), self.name], cwd=ROOT,
                                           stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        threading.Thread(target=self._see_it_open, args=(self.window,), daemon=True).start()

    def _see_it_open(self, window: subprocess.Popen) -> None:
        if window.wait():
            said = self._log.read_text().strip().splitlines()
            print(f"(the window didn't work: {said[-1] if said else 'no idea why'})", flush=True)

    def press(self, key: str) -> None:
        if key.lower() == "w":
            self.open_window()
        elif key.lower() == "q":
            self.stopping = True
            print("(he'll stop at his next save)", flush=True)

    @contextmanager
    def listening(self) -> Iterator[None]:
        """Take single keys from the terminal while he plays, if he is playing in one."""
        if not (sys.stdin and sys.stdin.isatty()):
            yield
            return
        import termios
        import tty
        before = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin)
        print("Keys:  w  open a window on the game     q  stop at his next save")
        threading.Thread(target=lambda: [self.press(k) for k in iter(lambda: sys.stdin.read(1), "")],
                         daemon=True).start()
        try:
            yield
        finally:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, before)


def run(game: Game, name: str, playthroughs: int = 1, minutes: float | None = None, watch: bool = False,
        again: bool = False) -> int:
    """Play on from where he left off, or `again` from the start, knowing all he has learned. 0: done or stopped; 2: he needs help."""
    os.environ.setdefault("BILLY_HEADLESS", "1")
    session = game.system.connect()
    session.wait_until_live()
    session.film = film = watching.Film(watching.film_of(name))
    desk = Desk(name, film, minutes)
    player = game.by_the_guide(session, folder_for(name), desk.say)
    if player is None:
        print(f"{game.name} has no guide Billy can play by yet.")
        return 1
    if again and not player.journal.starts_afresh:
        shutil.copytree(folder_for(name), old := _beside(folder_for(name)))
        player.journal.begin_again()
        print(f"[run] Billy starts from the beginning, with all he has learned; where he was is kept in {old}.")
    if player.journal.starts_afresh:
        film.start_again()
    if watch:
        desk.open_window()
    try:
        with desk.listening():
            for _ in range(playthroughs):
                if not player.play(enough=desk.enough):
                    break
                film.done(best=player.journal.finished[-1] == min(player.journal.finished))
    except NeedsHelp as e:
        print(f"\nBilly needs help. {e}")
        return 2
    except KeyboardInterrupt:
        print("\nStopped. Next time he goes on from his last save.")
        return 130
    finally:
        player.close()
        film.close()
        session.close()
    return 0
