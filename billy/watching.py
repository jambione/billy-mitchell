"""Watching Billy while he plays without a window.

He plays as fast as the machine allows, with pauses to think. Nobody wants to see that. So he makes a film: a file that
says which buttons he presses, with a saved game every now and then. A window (`watch.py`, or "w" in his terminal) plays
the film on a console of its own, at normal speed, with sound, a little behind him. He doesn't have to wait for it, and
it doesn't have to wait for him, however long he thinks.

The film of a playthrough stays there when it is over, and so does the one of his best.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import struct
import threading
import time
import zlib
from bisect import bisect_right
from compression import zstd
from pathlib import Path
from typing import NamedTuple

from . import config
from .abstractions import Session, Step

MAGIC = b"BMF1"
_HEAD = struct.Struct("<cI")                                # what kind of piece, and how many bytes of it follow
CUT, STATE, PRESSES, CAPTION, END = b"C", b"S", b"P", b"T", b"E"       # a cut: the game was put back to this
_PRESS = struct.Struct("<HH")
_CHECK = struct.Struct("<I")                                # goes before a saved game: the sum of its memory
FPS = 60
A_WHILE = 30 * FPS                                          # frames between two saved games
STALE = 1.0                                                 # seconds between two signs of life
SPEEDS = 1, 4, 16                                           # how many times normal speed a window can go
BEHIND = 60 * FPS                                           # how far behind him it begins: he may have to think a while
CLOSE = 10 * FPS                                            # ... and if somebody wants to see where he is now
ENOUGH = 5 * FPS                                            # if it has caught up with him, wait for so much more
JUST_NOW = 2 * FPS


def film_of(name: str, best: bool = False) -> Path:
    """Where the film of his latest playthrough of a game is, or of the best."""
    return config.DATA_DIR / "watch" / f"{name}{'.best' * best}.film"


class Film:
    """His side: everything he does for real, button by button."""

    def __init__(self, path: Path, afresh: bool = False) -> None:
        """Goes on with the film that is there, unless he starts `afresh`."""
        self.path = path
        self._closed = threading.Event()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._begin(afresh)
        threading.Thread(target=self._stay_alive, daemon=True).start()

    def _begin(self, afresh: bool) -> None:
        if afresh:
            self.path.unlink(missing_ok=True)               # a window that is still showing it has it open
        whole = _whole(self.path)
        self._file = self.path.open("r+b" if whole else "wb", buffering=0)
        self._file.truncate(whole)                          # he may have been cut off in the middle of a word
        self._file.seek(whole)
        if not whole:
            self._file.write(MAGIC)
        self._since, self._over = A_WHILE, False

    def _stay_alive(self) -> None:
        """He can be busy thinking for a while: say he's still there on the side."""
        while not self._closed.wait(STALE):
            with contextlib.suppress(FileNotFoundError):
                os.utime(self.path)

    def _write(self, kind: bytes, what: bytes) -> None:
        if self._over and kind != END:
            self.start_again()
        if not self._file.closed:
            self._file.write(_HEAD.pack(kind, len(what)) + what)

    def _save(self, kind: bytes, session: Session) -> None:
        self._write(kind, _CHECK.pack(_sum(session)) + zstd.compress(session.clone_state()))
        self._since = 0

    def cut(self, session: Session) -> None:
        """The game goes on from somewhere else: from where it is now."""
        self._save(CUT, session)

    def press(self, presses: list[tuple[int, int]], session: Session) -> None:
        """He has pressed this."""
        self._write(PRESSES, b"".join(_PRESS.pack(frames, buttons) for frames, buttons in presses))
        self._since += sum(frames for frames, _ in presses)
        if self._since >= A_WHILE:
            self._save(STATE, session)

    def caption(self, lines: list[str]) -> None:
        self._write(CAPTION, json.dumps(lines).encode())

    def done(self, best: bool) -> None:
        """That was a whole playthrough, and maybe the best so far. The next one will be another film."""
        self._write(END, b"")
        if best:
            shutil.copyfile(self.path, film_of(self.path.stem, best=True))
        self._over = True

    def start_again(self) -> None:
        self._file.close()
        self._begin(afresh=True)

    def close(self) -> None:
        self._closed.set()
        self._write(END, b"")
        self._file.close()


def _sum(session: Session) -> int:
    return zlib.crc32(session.read_state().ram)


def _whole(path: Path) -> int:
    """How much of a film is there, in whole pieces."""
    show = Show(path) if path.exists() else None
    return show.good if show is not None and show.read_on() else 0


class Mark(NamedTuple):
    """A saved game in a film."""
    frame: int                 # how far into it
    press: int                 # ... and which of the presses comes next
    at: int                    # where in the file, and how long
    size: int
    cut: bool                  # the game was put back to that


class Show:
    """A film as a window sees it. It may still be getting longer."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = path.open("rb")
        self.good = 0                                       # bytes that have been read, in whole pieces
        self.frames = 0                                     # how long it is
        self.presses: list[tuple[int, int, int]] = []       # when, how long, and what
        self.marks: list[Mark] = []
        self.captions: list[tuple[int, list[str]]] = []
        self.ended = False                                  # he said so, and hasn't gone on since

    def read_on(self) -> bool:
        """See what has come. True if there is something to show."""
        if not self.good:
            self._file.seek(0)
            if self._file.read(len(MAGIC)) != MAGIC:
                return False
            self.good = len(MAGIC)
        self._file.seek(self.good)
        new = self._file.read()
        at = 0
        while at + _HEAD.size <= len(new):
            kind, size = _HEAD.unpack_from(new, at)
            if (end := at + _HEAD.size + size) > len(new):
                break
            self._take_in(kind, new[at + _HEAD.size:end], self.good + at + _HEAD.size)
            at = end
        self.good += at
        return bool(self.marks)

    def _take_in(self, kind: bytes, what: bytes, at: int) -> None:
        self.ended = kind == END
        if kind == PRESSES:
            for frames, buttons in _PRESS.iter_unpack(what):
                self.presses.append((self.frames, frames, buttons))
                self.frames += frames
        elif kind in (CUT, STATE):
            self.marks.append(Mark(self.frames, len(self.presses), at, len(what), kind == CUT))
        elif kind == CAPTION:
            self.captions.append((self.frames, json.loads(what)))

    @property
    def playing(self) -> bool:
        """Is he still at it?"""
        return not self.ended and _signs_of_life(self.path)

    @property
    def replaced(self) -> bool:
        """Has he begun another one since?"""
        return self.path.exists() and os.fstat(self._file.fileno()).st_ino != self.path.stat().st_ino

    def state(self, mark: Mark) -> tuple[int, bytes]:
        """The sum of its memory, and the game."""
        self._file.seek(mark.at)
        what = self._file.read(mark.size)
        return _CHECK.unpack_from(what)[0], zstd.decompress(what[_CHECK.size:])

    def caption(self, frame: int) -> list[str]:
        """What he was at."""
        i = bisect_right(self.captions, frame, key=lambda c: c[0])
        return self.captions[i - 1][1] if i else []

    def chapters(self) -> list[int]:
        """Where he began with something new, going by the headline."""
        headlines = [(frame, lines[0]) for frame, lines in self.captions if lines]
        return sorted({frame for i, (frame, line) in enumerate(headlines) if i == 0 or line != headlines[i - 1][1]})


class Projector:
    """Plays a film on a console of its own. If he is `still_at_it` it begins a little behind him."""

    def __init__(self, show: Show, session: Session, still_at_it: bool = False) -> None:
        self.show, self.session = show, session
        self.frame = 0                                      # how far into the film
        self.speed = SPEEDS[0]
        self.waiting = False                                # for him, to do something
        self.astray = 0                                     # how often it went otherwise here than it did for him
        self._press = self._within = 0                      # which of the presses, and how many frames of it are over
        self._mark = 0                                      # the next saved game to come
        self._wanted: int | None = show.frames - BEHIND if still_at_it else 0          # where to go before anything else

    # --- what somebody watching can ask for ----------------------------------------------------------------
    def next_picture(self) -> bool:
        """Go on to it. False if there is nothing new to see (yet)."""
        if self._wanted is not None:
            self.go_to(self._wanted)
            self._wanted, self.waiting = None, False
        if self.waiting and self.show.playing and self.show.frames - self.frame < ENOUGH:
            return False                                    # rather one pause than one after every step he takes
        self.waiting = not self.play(self.speed)
        return not self.waiting

    def change_speed(self) -> None:
        self.speed = SPEEDS[(SPEEDS.index(self.speed) + 1) % len(SPEEDS)]

    def to_now(self) -> None:
        self._wanted = self.show.frames - CLOSE

    def turn_on(self) -> None:
        """To where he began with the next thing."""
        self._wanted = next((frame for frame in self.show.chapters() if frame > self.frame), None)

    def turn_back(self) -> None:
        """To where he began with this, or with the one before if this has only just begun."""
        self._wanted = max((frame for frame in self.show.chapters() if frame < self.frame - JUST_NOW), default=0)

    def about(self) -> tuple[str, str]:
        """What this is, and how it goes."""
        headline, *more = [*self.show.caption(self.frame), "", ""][:2]
        ahead = self.show.frames - self.frame
        how = ("" if not self.show.playing else "he is thinking" if self.waiting else
               f"he is {ahead // (60 * FPS)} min ahead" if ahead >= 60 * FPS else "")
        if ahead <= 0 and not self.show.playing:
            how = "that was it"
        when = f"{self.frame // (60 * FPS)}:{self.frame // FPS % 60:02}"
        return headline, "   ".join(filter(None, [when, *more, how]))

    # --- playing it ----------------------------------------------------------------------------------------
    def go_to(self, frame: int) -> None:
        marks = self.show.marks
        last = max(0, bisect_right(marks, max(0, frame), key=lambda mark: mark.frame) - 1)
        self._load(last)
        self.play(frame - self.frame, seen=False)

    def _load(self, which: int) -> None:
        mark = self.show.marks[which]
        self.session.restore(self.show.state(mark)[1])
        self.frame, self._press, self._within, self._mark = mark.frame, mark.press, 0, which + 1

    def play(self, frames: int, seen: bool = True) -> int:
        """The next so many frames, or as many as there are, which is what it returns. Only the last one makes a picture
        if it is to be `seen`."""
        played = 0
        while played < frames:
            self._put_back()
            if self._press == len(self.show.presses):
                break
            _, lasts, buttons = self.show.presses[self._press]
            if (n := min(lasts - self._within, frames - played)) > 0:
                last = seen and played + n == frames
                if n > last:
                    self.session.skim([Step(n - last, buttons)])
                if last:
                    self.session.send_plan([Step(1, buttons)])
                played, self.frame, self._within = played + n, self.frame + n, self._within + n
            if self._within == lasts:
                self._press, self._within = self._press + 1, 0
        return played

    def _put_back(self) -> None:
        """Where the film is cut the game goes on from somewhere else. At the other saved games it should be here as it
        was for him; if it isn't, go by his."""
        while self._mark < len(self.show.marks) and (mark := self.show.marks[self._mark]).press <= self._press:
            here = mark.press == self._press and not self._within
            if here and not mark.cut and self.show.state(mark)[0] != _sum(self.session):
                self.astray += 1
            elif not here or not mark.cut:
                self._mark += 1
                continue
            self._load(self._mark)


def _signs_of_life(path: Path) -> bool:
    return path.exists() and time.time() - path.stat().st_mtime < 5 * STALE


def _latest_first(paths: list[Path]) -> list[Show]:
    shows = [Show(path) for path in sorted(paths, key=lambda path: -path.stat().st_mtime)]
    return [show for show in shows if show.read_on()]


def on_air(game: str = "*") -> list[Show]:
    """The film of every game that is being played right now, the one with the latest sign of life first."""
    films = film_of(game).parent.glob(film_of(game).name)
    return [show for show in _latest_first([path for path in films if _signs_of_life(path)]) if show.playing]


def in_the_can(game: str = "*", best: bool = False) -> list[Show]:
    """The film of every game he has played, or the best one, the latest first."""
    films = film_of(game, best).parent.glob(film_of(game, best).name)
    return _latest_first([path for path in films if best or not path.stem.endswith(".best")])
