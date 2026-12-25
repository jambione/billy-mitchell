"""A made-up vault, to show that finding what is hidden isn't about any particular game (`billy/skills/searching.py`).

He walks from cell to cell and pushes blocks. Some blocks don't move. A switch in the floor opens a door when a block is on
it, one of the walls gives in to a bomb, and there may be stairs under a bush.
"""
from __future__ import annotations

import pickle
from contextlib import contextmanager
from typing import NamedTuple

from billy.skills.rehearsing import Copies
from billy.skills.searching import Searching, Secrets, Suspect, pushes

RIGHT, LEFT, DOWN, UP, BOMB, BURN = 1, 2, 4, 8, 16, 32
WAYS = {RIGHT: (1, 0), LEFT: (-1, 0), DOWN: (0, 1), UP: (0, -1)}
A_CELL = 10                                              # frames

# '#' wall, '?' wall with a hollow behind it, 'o' him, 'B' a block, 'F' one that doesn't move, 's' the switch, 'b' a bush,
# 'S' a bush with stairs under it
ONE_PUSH = ["#######",
            "#o....#",
            "#..Bs.#",
            "#.F.F.#",
            "#######"]
TWO_PUSHES = ["########",
              "#o.....#",
              "#..B.s.#",
              "#......#",
              "########"]
HOLLOW = ["#####",
          "#o..?",
          "#.b.#",
          "#####"]
STAIRS = ["######",
          "#o.b.#",
          "#b.S.#",
          "######"]


class Game:
    """The console: buttons, frames, and saving all of it."""
    watched = False

    def __init__(self, rows=ONE_PUSH, bombs: int = 9) -> None:
        self.pressed, cells = [], {(x, y): c for y, row in enumerate(rows) for x, c in enumerate(row)}

        def those(letters):
            return frozenset(at for at, c in cells.items() if c in letters)
        (at,) = those("o")
        self.s = dict(at=at, walls=those("#?"), hollow=those("?"), blocks=those("BF"), fixed=those("F"), switch=those("s"),
                      bushes=those("bS"), under=those("S"), bombs=bombs, open=frozenset(), frame=0)

    def do(self, *presses) -> None:
        for frames, buttons in presses:
            self._step(buttons)
            self.s["frame"] += frames
        self.pressed = [*self.pressed, *presses]

    def free(self, at) -> bool:
        return at not in self.s["walls"] | self.s["blocks"] | self.s["bushes"]

    def _step(self, buttons: int) -> None:
        s, (x, y) = self.s, self.s["at"]
        way = next((w for b, w in WAYS.items() if buttons & b), None)
        if way is None:
            return
        ahead, behind = (x + way[0], y + way[1]), (x + 2 * way[0], y + 2 * way[1])
        if buttons & BOMB and s["bombs"]:
            s["bombs"] -= 1
            s["open"] |= {("hole", ahead)} if ahead in s["hollow"] else set()
        elif buttons & BURN and ahead in s["bushes"]:
            s["bushes"] -= {ahead}
            s["open"] |= {("stairs", ahead)} if ahead in s["under"] else set()
        elif not buttons & (BOMB | BURN):
            if ahead in s["blocks"] - s["fixed"] and self.free(behind):
                s["blocks"] = s["blocks"] - {ahead} | {behind}
                s["open"] |= {("door", behind)} if behind in s["switch"] else set()
            if self.free(ahead):
                s["at"] = ahead

    def save(self) -> bytes:
        return pickle.dumps(sorted(self.s.items(), key=lambda item: item[0]))

    def load(self, state: bytes) -> None:
        self.s = dict(pickle.loads(state))

    @contextmanager
    def imagining(self):
        kept, pressed = self.save(), self.pressed
        try:
            yield
        finally:
            self.load(kept)
            self.pressed = pressed

    def carry_on_from(self, state: bytes, pressed) -> None:
        self.do(*pressed)
        assert self.s == dict(pickle.loads(state)), "what he did in his head has to come to the same for real"


class Now(NamedTuple):
    at: tuple
    blocks: frozenset
    bushes: frozenset
    open: frozenset
    bombs: int


class Burglar(Searching):
    """Billy, dropped into a vault he has never seen."""

    def __init__(self, game: Game | None = None, copies: Copies | None = None, secrets: Secrets | None = None) -> None:
        self.stage = self.game = game or Game()
        self.copies, self.secrets, self.hearsay, self.probed = copies, secrets or Secrets(), (), []

    def look(self):
        s = self.game.s
        return Now(s["at"], s["blocks"], s["bushes"], s["open"], s["bombs"])

    def place(self, now):
        return "the vault"

    def openings(self, now):
        return now.open

    def layout(self, now):
        return now.blocks

    def hints(self, place):
        return self.hearsay

    def losses(self, began, now):
        return 100.0 * (began.bombs - now.bombs)

    def _far(self, now) -> dict:
        """How to get from where he is to everywhere: the presses."""
        ways, queue = {now.at: ()}, [now.at]
        for x, y in queue:
            for button, (dx, dy) in WAYS.items():
                to = x + dx, y + dy
                if to not in ways and self.game.free(to):
                    ways[to] = (*ways[x, y], (A_CELL, button))
                    queue.append(to)
        return ways

    def suspects(self, now):
        far, button = self._far(now), {way: b for b, way in WAYS.items()}
        for block, stand, way in pushes(sorted(now.blocks), self.game.free):
            if stand in far:
                yield Suspect("push", (stand, button[way]), "block", A_CELL * len(far[stand]))
        for (x, y), ways in far.items():
            for b, (dx, dy) in WAYS.items():
                ahead = x + dx, y + dy
                if ahead in now.bushes:
                    yield Suspect("burn", ((x, y), b), "bush", A_CELL * len(ways))
                elif ahead in self.game.s["walls"] and now.bombs:
                    yield Suspect("bomb", ((x, y), b), "wall", A_CELL * len(ways))

    def probe(self, suspect):
        self.probed.append(suspect)
        stand, button = suspect.where
        self.game.do(*self._far(self.look())[stand], (30, button | {"push": 0, "burn": BURN, "bomb": BOMB}[suspect.deed]))


def open_copy() -> Burglar:
    return Burglar()
