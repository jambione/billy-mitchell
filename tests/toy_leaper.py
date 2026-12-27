"""A tiny made-up world with gravity, to show that Billy's skills at running, jumping, hunting and fighting aren't about
any particular game.

Somebody two tiles high runs, jumps and falls in a cave drawn with letters. Bugs walk to and fro: touching one hurts,
shooting one may leave something, and whether it does and what depends on the moment. An old statue throws things and
takes many hits. `Leaper` fills in what the skills need from it and gets all of them.
"""
from __future__ import annotations

import pickle
from contextlib import contextmanager
from typing import NamedTuple

from billy.skills.crossing import Crossing
from billy.skills.duelling import Duelling
from billy.skills.footing import FALLING, Footing, Lie
from billy.skills.hunting import Chance, Hunting
from billy.skills.leaping import Moment
from billy.skills.rehearsing import Copies

RIGHT, LEFT, JUMP, SHOOT = 1, 2, 4, 8
TILE, STRIDE = 8, 8                                      # pixels, and frames a move takes
UP, PULL = 3.1, 0.15                                     # pixels a frame he jumps, and what that loses every frame
REACH = 40                                               # pixels his shots go

# '#' wall, 'o' where he starts, 'b' a bug, 'S' the statue, '*' a thing to pick up, other letters: only names of places
CAVE = ["########################################",
        "#......................................#",
        "#......................................#",
        "#............................*.........#",
        "#..........................####........#",
        "#......................................#",
        "#.............a........##..............#",
        "#............###.......................#",
        "#......................................#",
        "#.o......##.......##......b.......c....#",
        "############..##########################",
        "############..##########################",
        "############..##########################"]
YARD = ["##########################",
        "#........................#",
        "#........................#",
        "#........................#",
        "#..o....b......b.....b...#",
        "##########################"]
SHRINE = ["##################",
          "#................#",
          "#................#",
          "#................#",
          "#.o..........S...#",
          "##################"]


class World:
    """The cave as it was drawn."""

    def __init__(self, rows: list[str]) -> None:
        self.rows = rows
        self.named = {letter: [(x, y) for y, row in enumerate(rows) for x, c in enumerate(row) if c == letter]
                      for letter in set("".join(rows)) - {"#", "."}}

    def solid(self, x: int, y: int) -> bool:
        return y < len(self.rows) and (not 0 <= x < len(self.rows[0]) or y >= 0 and self.rows[y][x] == "#")


class Game:
    """The console: buttons, frames, and saving all of it."""
    watched = False

    def __init__(self, rows: list[str] = CAVE) -> None:
        self.world, self.pressed = World(rows), []
        (x, y), = self.world.named["o"]
        self.s = dict(rows=rows, x=x * TILE + 4, y=y * TILE + 7, up=0.0, held=False, frame=0, health=20, coins=0,
                      bugs=[(bx * TILE + 4, by * TILE + 7, 1) for bx, by in self.world.named.get("b", [])], left=[],
                      got=[], statue=12, thrown=[], ready=0, dead=False)

    def do(self, *presses: tuple[int, int]) -> None:
        for frames, buttons in presses:
            for _ in range(frames):
                self._frame(buttons)
        self.pressed = [*self.pressed, *presses]

    def save(self) -> bytes:
        return pickle.dumps(self.s)

    def load(self, state: bytes) -> None:
        self.s = pickle.loads(state)
        if self.s["rows"] != self.world.rows:
            self.world = World(self.s["rows"])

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

    # --- what happens in a frame ------------------------------------------------------------------------
    def _free(self, x: int, y: int) -> bool:
        return not any(self.world.solid(x // TILE, y // TILE - up) for up in (0, 1))

    @property
    def grounded(self) -> bool:
        return not self._free(self.s["x"], self.s["y"] + 1)

    def _frame(self, buttons: int) -> None:
        s = self.s
        s["frame"] += 1
        if s["dead"]:
            return
        aside = bool(buttons & RIGHT) - bool(buttons & LEFT)
        if aside and self._free(s["x"] + aside, s["y"]):
            s["x"] += aside
        if self.grounded and s["up"] <= 0:
            s["up"] = UP if buttons & JUMP and not s["held"] else 0.0
        s["held"] = bool(buttons & JUMP)
        if s["up"] or not self.grounded:
            for _ in range(int(abs(s["up"]) + 0.5)):
                y = s["y"] - 1 if s["up"] > 0 else s["y"] + 1
                if not self._free(s["x"], y):
                    s["up"] = 0.0
                    break
                s["y"] = y
            else:
                s["up"] = max(s["up"] - PULL, -4.0)
        self._others(buttons, 1 if aside >= 0 else -1)
        if s["health"] <= 0 or s["y"] > TILE * len(self.world.rows):
            s["dead"] = True

    def _others(self, buttons: int, way: int) -> None:
        s = self.s
        s["ready"] = max(0, s["ready"] - 1)
        shot = buttons & SHOOT and not s["ready"]
        if shot:
            s["ready"] = 12
        bugs = []
        for x, y, going in s["bugs"]:
            if shot and abs(y - s["y"]) < 8 and 0 < (x - s["x"]) * way < REACH:
                shot = False
                if s["frame"] // 8 % 3 == 0:                  # the dice
                    s["left"] = [*s["left"], (x, y, s["frame"] + 200)]
                continue
            if s["frame"] % 2 == 0:
                x, going = (x, -going) if self.world.solid((x + 5 * going) // TILE, y // TILE) else (x + going, going)
            if abs(x - s["x"]) < 7 and abs(y - s["y"]) < 14 and s["frame"] % 8 == 0:
                s["health"] -= 1
            bugs.append((x, y, going))
        s["bugs"] = bugs
        lying = [(x, y, until) for x, y, until in s["left"] if until > s["frame"]]
        s["left"] = [at for at in lying if abs(at[0] - s["x"]) >= 7 or abs(at[1] - s["y"]) >= 14]
        s["coins"] += len(lying) - len(s["left"])
        s["got"] = s["got"] + [at for at in self.world.named.get("*", []) if at not in s["got"]
                               and abs(at[0] * TILE + 4 - s["x"]) < 7 and abs(at[1] * TILE + 7 - s["y"]) < 14]
        self._statue(shot, way)

    def _statue(self, shot: bool, way: int) -> None:
        s = self.s
        if not (at := self.world.named.get("S")) or not s["statue"]:
            return
        x, y = at[0][0] * TILE + 4, at[0][1] * TILE + 7
        if shot and 0 < (x - s["x"]) * way < REACH and y - 30 < s["y"] < y - 6:         # only its face counts
            s["statue"] -= 1
        if s["frame"] % 50 == 0:
            s["thrown"] = [*s["thrown"], (x, y - 4)]
        s["thrown"] = [(tx - 2, ty) for tx, ty in s["thrown"] if tx > 8]
        if any(abs(tx - s["x"]) < 5 and s["y"] - 15 < ty <= s["y"] for tx, ty in s["thrown"]):
            s["health"] -= 2
            s["thrown"] = [(tx, ty) for tx, ty in s["thrown"] if abs(tx - s["x"]) >= 5]


class Ground(Footing):
    """The cave as a map: a place is a tile."""
    rise, running, rising, falling, taking_off = 3, 8.0, 4.0, 3.0, 2.0

    def __init__(self, world: World) -> None:
        super().__init__()
        self.world = world

    def lie(self, place):
        x, y = place
        if not 0 <= y < len(self.world.rows) or self.world.solid(x, y):
            return None
        room = None if self.world.solid(x, y - 1) else 0.0
        return Lie(0.0 if self.world.solid(x, y + 1) else None, room, None, room,
                   tuple((((x - dx, y - dy), 0.0),) for dx, dy in ((1, 0), (-1, 0), (0, -1), (0, 1))))


class Now(NamedTuple):
    x: int
    y: int
    up: float
    grounded: bool
    held: bool
    health: int
    coins: int
    dead: bool
    bugs: tuple
    left: tuple
    got: tuple
    statue: int
    thrown: tuple
    gained: bool = False       # by the last move

    @property
    def tile(self):
        return self.x // TILE, self.y // TILE


class Leaper(Crossing, Hunting, Duelling):
    """Billy, dropped into a cave he has never seen."""
    best_find = 100.0

    def __init__(self, game: Game | None = None, copies: Copies | None = None) -> None:
        self.stage = self.game = game or Game()
        self.copies, self.tries, self._ground = copies, 0, None

    # run and jump
    def look(self):
        s = self.game.s
        return Now(s["x"], s["y"], s["up"], self.game.grounded, s["held"], s["health"], s["coins"], s["dead"],
                   tuple(s["bugs"]), tuple(s["left"]), tuple(s["got"]), s["statue"], tuple(s["thrown"]))

    def moves(self, now, last):
        jumps = [RIGHT | JUMP, LEFT | JUMP, JUMP] if now.grounded else []
        shots = [RIGHT | SHOOT, LEFT | SHOOT, SHOOT] if now.bugs or now.statue and "S" in self.game.world.named else []
        return [RIGHT, LEFT, 0, *jumps, *shots]

    def move(self, which, now):
        self.tries += 1
        if which & JUMP and now.held:
            self.game.do((1, which & ~JUMP), (STRIDE - 1, which))
        else:
            self.game.do((STRIDE, which))
        then = self.look()
        return then._replace(gained=then.coins > now.coins)

    def stance(self, now):
        return now.x // 2, now.y // 2, round(2 * now.up)

    def so_far(self, began, now):
        if now.dead:
            return None
        about = tuple((x // 8, y // 8) for x, y, *_ in (*now.bugs, *now.thrown) if abs(x - now.x) < 40)
        return Moment((self.stance(now), about, now.statue), 0.0, 100.0 * (began.health - now.health), now.tile)

    # cross the land
    def terrain(self, now):
        if self._ground is None or self._ground.world is not self.game.world:
            self._ground = Ground(self.game.world)
        return self._ground

    def spots(self, now):
        level = Ground.rise + FALLING if now.grounded else FALLING + max(0, int(now.up ** 2 / 2 / PULL) // TILE) * (now.up > 0)
        x, y = now.tile
        for dx, dy in (0, 0), (1, 0), (-1, 0), (0, 1), (0, -1):
            yield (x + dx, y + dy), level, 4.0 * (abs(dx) + abs(dy))

    def can_pause(self, now):
        return now.grounded

    def go(self, letter: str, what: str = "there", **limits):
        """To a place with a name."""
        spots = self.game.world.named[letter]
        return self.cross_to(spots, At(tuple(spots)), what, **limits)

    # hunt
    def short(self, now, wanted):
        return 50.0 * max(0, wanted - now.coins) + 20.0 * (20 - now.health)

    def chances(self, now, wanted):
        for x, y, *_ in now.left:
            yield Chance(abs(x - now.x), 50.0, ("coin", x))
        for x, y, going in now.bugs:
            yield Chance(max(0, abs(x - now.x) - REACH) + 60.0, 50.0, ("bug", x // 8, going))

    def has_found(self, now, wanted):
        return now.gained

    # fight
    def to_beat(self, now, whom):
        if not now.statue:
            return 0.0, 0
        (x, _), = self.game.world.named[whom]
        return 20.0 * now.statue + max(0, abs(x * TILE + 4 - now.x) - REACH + 4), now.statue


class At(NamedTuple):
    """Does he stand there?"""
    spots: tuple

    def __call__(self, now) -> bool:
        return now.grounded and now.tile in self.spots


def open_copy() -> Leaper:
    return Leaper()
