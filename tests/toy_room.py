"""A made-up room seen from above, to show that clearing a room isn't about any particular game (`billy/skills/clearing.py`).

Somebody with a sword walks about between blocks. Wanderers go to and fro and take one hit, hounds run after him and take
two, a guard can't be hurt at all. Touching any of them costs health. When everybody who can be beaten is gone, others may
come in, and after the last of them the door opens.
"""
from __future__ import annotations

import pickle
from contextlib import contextmanager
from functools import cache
from typing import NamedTuple

from billy.skills.clearing import Clearing, Target
from billy.skills.leaping import Moment
from billy.skills.rehearsing import Copies

RIGHT, LEFT, DOWN, UP, HIT = 1, 2, 4, 8, 16
WAYS = {RIGHT: (1, 0), LEFT: (-1, 0), DOWN: (0, 1), UP: (0, -1)}
TILE, STRIDE = 8, 8
SWORD, WIDTH, SWINGS = 14, 7, 12                         # how far it reaches, how close is touching, frames for one blow
HITS = {"w": 1, "h": 2}

ROOM = ["##############",
        "#............#",
        "#.o...##...w.#",
        "#.....##.....#",
        "#..........h.#",
        "#....w.......#",
        "##############"]


CROWD = ["##############",
         "#.w....h...w.#",
         "#.o...##...h.#",
         "#.....##..g..#",
         "#.h........h.#",
         "#....w..g..w.#",
         "##############"]


@cache
def steps(rows: tuple[str, ...], to: tuple[int, int]) -> dict[tuple[int, int], int]:
    """How many tiles it is from everywhere, round the blocks."""
    far, queue = {to: 0}, [to]
    for x, y in queue:
        for dx, dy in WAYS.values():
            at = x + dx, y + dy
            if at not in far and rows[at[1]][at[0]] != "#":
                far[at] = far[x, y] + 1
                queue.append(at)
    return far


class Game:
    """The console: buttons, frames, and saving all of it."""
    watched = False

    def __init__(self, rows: list[str] = ROOM, later: str = "", health: int = 12) -> None:
        """`later`: who comes in, one after the other, when the others are gone."""
        found = [(c, x * TILE + 4, y * TILE + 4) for y, row in enumerate(rows) for x, c in enumerate(row) if c not in "#."]
        (x, y), = [(x, y) for c, x, y in found if c == "o"]
        self.pressed = []
        self.s = dict(rows=tuple(rows), x=x, y=y, way=RIGHT, frame=0, health=health, busy=0, sore=0, later=later,
                      foes=[(c, x, y, 1, HITS.get(c, 0), 0) for c, x, y in found if c != "o"])

    def do(self, *presses: tuple[int, int]) -> None:
        for frames, buttons in presses:
            for _ in range(frames):
                self._frame(buttons)
        self.pressed = [*self.pressed, *presses]

    def save(self) -> bytes:
        return pickle.dumps(self.s)

    def load(self, state: bytes) -> None:
        self.s = pickle.loads(state)

    @contextmanager
    def imagining(self):
        kept, pressed = self.save(), self.pressed
        try:
            yield
        finally:
            self.load(kept)
            self.pressed = pressed

    def carry_on_from(self, state: bytes, pressed: list[tuple[int, int]]) -> None:
        self.do(*pressed)
        assert self.save() == state, "what he did in his head has to come to the same for real"

    def _free(self, x: int, y: int) -> bool:
        return self.s["rows"][y // TILE][x // TILE] != "#"

    def _frame(self, buttons: int) -> None:
        s = self.s
        if s["health"] <= 0:
            return
        s["frame"] += 1
        s["busy"], s["sore"] = max(0, s["busy"] - 1), max(0, s["sore"] - 1)
        if not s["busy"]:
            if way := next((w for w in WAYS if buttons & w), 0):
                (dx, dy), s["way"] = WAYS[way], way
                if self._free(s["x"] + dx, s["y"] + dy):
                    s["x"], s["y"] = s["x"] + dx, s["y"] + dy
            if buttons & HIT:
                s["busy"] = SWINGS
        foes = []
        for foe in s["foes"]:
            if foe := self._moved(*foe):
                foes.append(foe)
        s["foes"] = foes
        if s["later"] and not any(hits for *_, hits, _ in foes):
            s["foes"], s["later"] = [*foes, (s["later"][0], 7 * TILE + 4, TILE + 4, 1, HITS[s["later"][0]], 0)], s["later"][1:]

    def _moved(self, kind: str, x: int, y: int, going: int, hits: int, dazed: int):
        s = self.s
        ahead, dx, dy = WAYS[s["way"]], x - s["x"], y - s["y"]
        along, beside = dx * ahead[0] + dy * ahead[1], abs(dx * ahead[1]) + abs(dy * ahead[0])
        if s["busy"] == SWINGS - 2 and hits and 0 < along <= SWORD and beside < WIDTH:
            if hits == 1:
                return None
            return kind, x, y, going, hits - 1, 20
        if abs(dx) < WIDTH and abs(dy) < WIDTH and not s["sore"]:
            s["health"], s["sore"] = s["health"] - 1, 24
        if dazed:
            return kind, x, y, going, hits, dazed - 1
        if kind == "h" and s["frame"] % 2:
            far = steps(s["rows"], (s["x"] // TILE, s["y"] // TILE))
            here = x // TILE, y // TILE
            to = min(((here[0] + ax, here[1] + ay) for ax, ay in WAYS.values()), key=lambda at: far.get(at, 99))
            tx, ty = (to[0] * TILE + 4, to[1] * TILE + 4) if far[here] else (s["x"], s["y"])
            x, y = (x + (tx > x) - (tx < x), y) if tx != x else (x, y + (ty > y) - (ty < y))
        elif kind != "h" and s["frame"] % 2:
            x, going = (x + going, going) if self._free(x + 4 * going, y) else (x, -going)
        return kind, x, y, going, hits, 0


class Now(NamedTuple):
    x: int
    y: int
    way: int
    busy: int
    sore: int
    health: int
    foes: tuple
    later: str


class Swordsman(Clearing):
    """Billy, dropped into a room he has never seen."""

    def __init__(self, game: Game | None = None, copies: Copies | None = None) -> None:
        self.stage = self.game = game or Game()
        self.copies = copies

    def look(self):
        s = self.game.s
        return Now(s["x"], s["y"], s["way"], s["busy"], s["sore"], s["health"], tuple(s["foes"]), s["later"])

    def moves(self, now, last):
        return [*WAYS, HIT, 0]

    def move(self, which, now):
        self.game.do((2, HIT), (SWINGS - 2, 0)) if which == HIT else self.game.do((STRIDE, which))
        return self.look()

    def so_far(self, began, now):
        if now.health <= 0:
            return None
        guards = tuple((x // 8, going) for kind, x, _, going, *_ in now.foes if kind == "g")
        return Moment((now.x // 4, now.y // 4, now.way, now.sore // 8, guards), 0.0, 150.0 * (began.health - now.health),
                      (now.x // TILE, now.y // TILE))

    def targets(self, now):
        far = steps(self.game.s["rows"], (now.x // TILE, now.y // TILE))
        for kind, x, y, going, hits, dazed in now.foes:
            if hits:
                yield Target((kind, x // 4, y // 4, going, dazed // 8), hits, TILE * max(0, far[x // TILE, y // TILE] - 1))

    def to_come(self, now):
        return sum(HITS[kind] for kind in now.later)


def open_copy() -> Swordsman:
    return Swordsman()
