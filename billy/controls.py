"""The controls of a game: pressing its buttons, saving it, and trying something out on it unseen.

The same goes for the game that is really being played and for a copy of it that somebody thinks on. Whoever plays gets
these, and adds what a game's own buttons mean (`games/psii/hands.py`, `games/metroid/samus.py`).
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import ClassVar

from .abstractions import Session, Step

Presses = list[tuple[int, int]]             # (frames, buttons)


class Controls:
    skims: ClassVar[bool] = True            # nobody has to see what he only tries out, so it can go faster

    def __init__(self, session: Session, unseen: bool = False) -> None:
        """`unseen`: this is a copy to think on, and not the game itself."""
        self.session, self.unseen = session, unseen and self.skims
        self.frames = 0                     # played through here, on whichever game is live
        self.pressed: Presses = []          # everything that was pressed
        # What is done for real is written down, for whoever wants to watch (`watching.py`).
        self._film = getattr(session, "film", None)
        self._trying = 0

    def do(self, *presses: tuple[int, int]) -> None:
        play = self.session.skim if self.unseen else self.session.send_plan
        play([Step(frames, buttons) for frames, buttons in presses])
        self._note(list(presses))

    def _note(self, presses: Presses) -> None:
        self.frames += sum(frames for frames, _ in presses)
        self.pressed += presses
        if self._film and not self._trying:
            self._film.press(presses, self.session)

    @property
    def watched(self) -> bool:
        """Does the game have a window of its own? Then what was rehearsed is played again for them to see."""
        return bool(getattr(self.session, "watched", False))

    # --- saving, and going back --------------------------------------------------------------------------
    def save(self) -> bytes:
        return self.session.clone_state()

    def load(self, state: bytes) -> None:
        self.session.restore(state)
        self._cut()

    def reset(self) -> None:
        """Switch it off and on again."""
        self.session.reset()
        self._cut()

    def _cut(self) -> None:
        if self._film and not self._trying:
            self._film.cut(self.session)

    @contextmanager
    def imagining(self) -> Iterator[None]:
        """Try something out, unseen, and put the real game back afterwards."""
        kept, frames, pressed, seen = self.save(), self.frames, len(self.pressed), self.unseen
        self.unseen, self._trying = self.skims, self._trying + 1
        try:
            with self.session.search_mode():
                yield
        finally:
            self.load(kept)
            self.frames, self.unseen, self._trying = frames, seen, self._trying - 1
            del self.pressed[pressed:]

    def carry_on_from(self, state: bytes, pressed: Presses) -> None:
        """Take over a game that a copy has played on from here, by pressing that."""
        self.session.restore(state)
        self._note(pressed)
