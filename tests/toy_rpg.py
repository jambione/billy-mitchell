"""A tiny made-up role-playing game, to show that Billy's skills aren't about any particular one.

A village and a moor, a cave of two floors with a locked door, a lake with a raft on it and a hermit across the
water, an inn, a shop, enemies whose dice depend on the moment, an old toad that takes whoever beats it down a
pit with it, and a feather that flies whoever is underground back to the village. `Player` fills in what the skills need from it and gets all of them.
"""
from __future__ import annotations

import pickle
from contextlib import contextmanager
from dataclasses import dataclass

from billy.knowledge.objectives import Boss, Vocabulary, closest, read_objectives
from billy.skills import Stuck
from billy.skills.caring import Health, Remedy
from billy.skills.exploring import Lead
from billy.skills.battling import Battling, Move, One, Round, Standing
from billy.skills.questing import Questing
from billy.skills.rehearsing import Copies
from billy.skills.training import Foes
from billy.skills.travelling import ARRIVED, BLOCKED, ELSEWHERE, FIGHT, SCENE
from billy.skills.wayfinding import Charm, Passage, Riding, Step, Swap

# '#' wall, '~' thorns, 'w' water, 'I' inn, 'S' shop, 'D' locked door, 'C' chest, 'A' altar, 'T' an old toad,
# 'O' old bones, 'B' a bell, 'K' a cart to the cave, digits: ways to other maps
MAPS = {
    "village": ["###########",
                "#.I....S.K#",
                "4.........#",
                "#.........#",
                "#####1#####"],
    "lake": ["##############",
             "4..wwwwwww...#",
             "#..www#www...#",
             "#..wwwwwww...#",
             "##############"],
    "moor": ["#####1#########",
             "#.............#",
             "#.............#",
             "#.............#",
             "#.............#",
             "############2##"],
    "cave": ["#2#############",
             "#...~...#.....#",
             "#.C.#.#.#..3..#",
             "#...#...D.....#",
             "#.......#..C..#",
             "###############"],
    "cellar": ["##########3####",
               "#.....T.......#",
               "#.A...........#",
               "###############"],
    "pit": ["#####",
            "#..O#",
            "#...#",
            "#..B#",
            "#####"],
}
WAYS = {(0, -1), (0, 1), (-1, 0), (1, 0)}
DOOR = ("cave", 8, 3)
GOLD = ("cave", 11, 4)
TOAD = ("cellar", 6, 1)
CART = ("village", 9, 2), ("moor", 12, 4)                  # from the village to the way into the cave
BONES, BELL = ("pit", 3, 1), ("pit", 3, 3)
CHESTS = {("cave", 2, 2): "Rusty Key", GOLD: 30}
PRICES = {"Club": 20, "Herb": 8, "Balm": 3, "Twig": 2, "Sword": 90, "Rusty Key": 0, "Crown": 0, "Pearl": 0, "Feather": 0}
MIGHT = {"Twig": 1, "Club": 2, "Sword": 5}                                          # what there is to fight with
FOES = {"village": [], "lake": [], "moor": [("rat", 3, 4, 3), ("crow", 5, 6, 4)],               # name, bite, exp, gold
        "cave": [("rat", 3, 4, 3), ("bat", 8, 9, 6)], "cellar": [("ghost", 13, 20, 10)], "pit": []}
LIFE, SOFT = {"toad": 12}, {"toad": 6}                      # how many hits it takes if more than one, and how easily
FLOORS = {"F1": ["cave"], "F2": ["cellar"]}
AFLOAT = "afloat"                                          # the lake, from the raft

GUIDE = """\
# a. The Crown of the Moor

Village:
Buy a Club for Ada, and get a Herb for everyone. Fight around here until Ada
is at level 3. Rest at the inn.  Save.

Cave - Recommended Level: 5
F1 Treasures: Rusty Key, 30 gold
F2 Treasures: Crown

Cave:
Use the Rusty Key on the door in the middle, and take the stairs.

Village:
Sell the Herbs.  You did it!
"""
WITH_BOSS = GUIDE.replace("take the stairs.\n", "take the stairs.\n\nBoss: Toad\n")


def cell(m: str, x: int, y: int) -> str:
    return MAPS[m][y][x]


def way_out(m: str, mark: str) -> tuple[str, int, int]:
    """Where the way marked `mark` on map `m` comes out: beside the same mark on the other map."""
    for other, rows in MAPS.items():
        for y, row in enumerate(rows):
            if other != m and mark in row:
                x = row.index(mark)
                return next((other, x + dx, y + dy) for dx, dy in sorted(WAYS)
                            if 0 <= y + dy < len(rows) and rows[y + dy][x + dx] == ".")
    raise KeyError(mark)


class Game:
    """The whole game is one dictionary, so saving it is easy. Every move takes frames."""

    def __init__(self) -> None:
        self.pressed: list[tuple[int, int]] = []
        self.frames = 0
        self.watched = False
        self.begin()

    def begin(self) -> None:
        self.s = dict(at=("village", 5, 3), gold=60, steps=0, dice=7, foe=None, talk=True, opened=set(),
                      cart=False, away={}, beaten=set(), told={}, wounds=0, shield=False, unlocked=False,
                      walker=("village", 4, 2), sentry=None, coy=0, raft=(3, 2),
                      party={w: dict(hp=20, full=20, level=1, exp=0, things=[], worn=None) for w in ("Ada", "Bo")})

    # what a rehearsal needs
    def save(self) -> bytes:
        return pickle.dumps(self.s)

    def load(self, state: bytes) -> None:
        self.s = pickle.loads(state)

    @contextmanager
    def imagining(self):
        kept, frames, n = self.save(), self.frames, len(self.pressed)
        try:
            yield
        finally:
            self.load(kept)
            self.frames = frames
            del self.pressed[n:]

    def carry_on_from(self, state: bytes, pressed) -> None:
        self.load(state)
        self.frames += sum(f for f, _ in pressed)
        self.pressed += pressed

    # what can be done in it
    def do(self, *presses) -> None:
        """Time passes, and in a fight something happens: the button is what to call, and with what."""
        for frames, button in presses:
            self.pressed.append((frames, button))
            self.frames += frames
            if button:
                getattr(self, button[0])(*button[1:])

    def _pass(self, frames: int) -> None:
        self.do((frames, 0))

    def roll(self, n: int) -> int:
        self.s["dice"] = (self.s["dice"] * 1103515245 + 12345) & 0x7FFFFFFF
        return (self.s["dice"] >> 8) % n

    def wait(self) -> None:
        self._pass(8)
        m, x, y = self.s["walker"]                         # the villager wanders up and down
        self.s["walker"] = (m, x, 3 if y == 2 else 2)

    @property
    def hermit(self) -> tuple[str, int, int]:
        """He walks up and down his shore, a step for every three of yours."""
        return "lake", 11, 1 + self.s["steps"] // 3 % 3

    def swap(self, way: tuple[int, int]) -> None:
        """On or off the raft. It stays where it is left."""
        self._pass(30)
        m, x, y = self.s["at"]
        there = x + way[0], y + way[1]
        if m == AFLOAT and cell("lake", *there) == ".":
            self.s["at"], self.s["raft"] = ("lake", *there), (x, y)
        elif m == "lake" and there == self.s["raft"]:
            self.s["at"], self.s["raft"] = (AFLOAT, *there), None

    def ride(self) -> None:
        """The cart goes for five gold."""
        self._pass(60)
        self.s["gold"], self.s["at"] = self.s["gold"] - 5, CART[1]

    def fly(self) -> None:
        self._pass(60)
        self.s["at"] = ("village", 5, 3)

    def ask(self, way: tuple[int, int]) -> str:
        """Talk to whoever is that way. The hermit may want to be asked more than once, and the sentry stands aside
        for anybody who says a word."""
        self._pass(30)
        m, x, y = self.s["at"]
        there = m, x + way[0], y + way[1]
        if there == self.hermit and "Pearl" not in self.s["party"]["Ada"]["things"]:
            self.s["coy"] -= 1
            if self.s["coy"] < 0:
                self.s["party"]["Ada"]["things"].append("Pearl")
        if there == self.s["sentry"]:
            self.s["sentry"] = None
            return "words"
        return "words" if there in (self.hermit, self.s["walker"]) else ""

    def push(self, way: tuple[int, int]) -> None:
        self._pass(16)
        m, x, y = self.s["at"]
        there = m, x + way[0], y + way[1]
        if m == AFLOAT:
            if cell("lake", *there[1:]) == "w":
                self.s["at"] = there
            return
        c = cell(*there)
        if c in "#CAISTOBKw" or c == "D" and not self.s["unlocked"] or there in (
                self.s["walker"], self.s["sentry"], self.hermit):
            return
        self.s["at"] = way_out(m, c) if c.isdigit() else there
        if c == "~":
            for p in self.s["party"].values():
                p["hp"] = max(1, p["hp"] - 4) if p["hp"] else 0
        self.s["steps"] += 1
        kinds = FOES[self.s["at"][0]]
        if kinds and self.s["steps"] % 9 == 0:
            self.s["foe"] = kinds[self.roll(len(kinds))]

    def tell(self, who: str, what: str, whom: str | None) -> None:
        self.s["told"][who] = what, whom

    def strike(self) -> None:
        """One round: the stronger the leader the likelier it falls; if not, it bites somebody. A toad takes more
        than one hit, so there everybody does something."""
        name, bite, exp, gold = self.s["foe"]
        up = [p for p in self.s["party"].values() if p["hp"] > 0]
        hits = 0
        for who, p in self.s["party"].items() if name in LIFE else list(self.s["party"].items())[:1]:
            what, whom = self.s["told"].get(who, ("hit", None))
            if p["hp"] and what == "Herb":
                self.eat(who, whom)
            elif p["hp"] and what == "shield":
                self.s["shield"] = True
            elif p["hp"] and what != "sing":
                hits += (self.roll(min(bite, SOFT.get(name, bite))) < p["level"] + MIGHT.get(p["worn"], 0)) * (
                    3 if what == "sling" else 1)
        self.s["wounds"] += hits
        if self.s["wounds"] >= LIFE.get(name, 1):
            self.over()
            self.s["beaten"].add(name)
            if name == "toad":
                self.s["at"] = ("pit", 1, 1)
            self.s["gold"] += gold
            for p in up:
                p["exp"] += exp
                while p["exp"] >= 12 * p["level"] ** 2:
                    p["level"] += 1
                    p["full"] += 6
        else:
            hit = up[self.roll(len(up))]
            hit["hp"] = max(0, hit["hp"] - (1 + self.roll(bite)) // (2 if self.s["shield"] else 1))

    def look_at(self, thing: str) -> None:
        """Whoever rings the bell gets pulled up."""
        self._pass(30)
        if thing == "bell":
            self.s["at"] = ("village", 5, 3)

    def run(self) -> None:
        if self.roll(4):
            self.over()

    def over(self) -> None:
        self.s.update(foe=None, told={}, wounds=0, shield=False)

    def eat(self, owner: str, whom: str) -> None:
        """Herbs do nothing for the poisoned."""
        self.s["party"][owner]["things"].remove("Herb")
        p = self.s["party"][whom]
        if not p.get("ill"):
            p["hp"] = min(p["full"], p["hp"] + 12)

    def rub_in(self, owner: str, whom: str) -> None:
        self.s["party"][owner]["things"].remove("Balm")
        self.s["party"][whom]["ill"] = False


@dataclass(frozen=True)
class Line:
    what: str
    wait: int


@dataclass
class Result:
    line: Line
    fallen: int
    lost: int


class Fighter(Battling):
    def __init__(self, game: Game, copies: Copies | None = None) -> None:
        self.game = self.stage = game
        self.copies = copies
        self.blows = {}

    def _wait(self, times: int) -> None:
        for _ in range(times):
            self.game.do((4, ("roll", 2)))

    def _health(self) -> list[int]:
        return [p["hp"] for p in self.game.s["party"].values()]

    def _result(self, line: Line, before: list[int], after: list[int]) -> Result:
        return Result(line, sum(b > 0 >= a for b, a in zip(before, after)), sum(before) - sum(after))

    def play(self, line: Line) -> Result:
        before = self._health()
        self._wait(line.wait)
        while self.game.s["foe"] and any(self._health()):
            self.game.do((40, ("strike",)) if line.what == "strike" else (60, ("run",)))
        return self._result(line, before, self._health())

    def worth(self, r: Result) -> tuple:
        return -r.fallen, -r.lost, -r.line.wait

    def safe(self, r: Result) -> bool:
        return not r.fallen

    def judge(self, fight) -> Result:
        return self._result(Line("think", 0), self._health(), [o.hp for o in fight.outcome.ours])

    def standing(self) -> Standing:
        s = self.game.s
        up = [w for w, p in s["party"].items() if p["hp"]]
        hit = Move("hit", hits=True)

        def moves(w):
            herbs = [Move("Herb", 12, heals=12, whom=whom) for whom in up if "Herb" in s["party"][w]["things"]]
            return (hit, *(Move(n, hits=True) for n in ("sing", "sling")), Move("shield", protects=True), *herbs)

        def doing(w):
            what, whom = s["told"].get(w, ("hit", None))
            return next((m for m in moves(w) if (m.name, m.whom) == (what, whom)), Move(what))
        ours = tuple(One(w, p["hp"], p["full"], moves(w), doing(w)) for w, p in s["party"].items())
        left = LIFE.get(s["foe"][0], 1) - s["wounds"] if s["foe"] else 0
        return Standing(ours, (left,), 12 * sum(p["things"].count("Herb") for p in s["party"].values()),
                        won=not s["foe"], lost=not up)

    def play_round(self, line: Round) -> Standing:
        self._wait(line.wait)
        self.game.do(*((8, ("tell", who, move.name, move.whom)) for who, move in line.orders), (40, ("strike",)))
        return self.standing()


def open_copy() -> Fighter:
    return Fighter(Game())


class World(Riding):
    feather = False                                        # has he got it with him?

    def aboard(self, spot):
        return spot[0] == AFLOAT

    def steps_from(self, spot):
        flies = self.feather and spot[0] in ("cave", "cellar")
        return super().steps_from(spot) + ((Step(Charm("Feather"), ("village", 5, 3), 6, True),) if flies else ())

    def walks(self, spot):
        m, x, y = spot
        for way in sorted(WAYS):
            c = cell(m, x + way[0], y + way[1])
            if c in "IS":
                yield Step(way, None, door=c)
            elif c.isdigit():
                yield Step(way, way_out(m, c), 3, True)
            elif c not in "#CATOBKw":
                yield Step(way, (m, x + way[0], y + way[1]), 30 if c == "~" else 1)

    def rides(self, spot):
        return [Step(way, (AFLOAT, *at)) for way, at in self._beside(spot) if cell("lake", *at) == "w"]

    def shores(self, spot):
        return [(way, ("lake", *at)) for way, at in self._beside(spot) if cell("lake", *at) == "."]

    def mounts(self, waits_at):
        return {("lake", *at): (-way[0], -way[1]) for way, at in self._beside(waits_at) if cell("lake", *at) == "."}

    @staticmethod
    def _beside(spot):
        return [((dx, dy), (spot[1] + dx, spot[2] + dy)) for dx, dy in sorted(WAYS)]


class Player(Questing):
    """Billy, sitting down to a game he has never seen."""

    def __init__(self, folder, todo=None, copies: Copies | None = None) -> None:
        self.game, self.world = Game(), World()
        self.fighter = Fighter(self.game, copies)
        self.todo = objectives() if todo is None else todo
        self.keep_a_journal(folder)
        self.said: list[str] = []
        self.went_into: str | None = None

    def say(self, text):
        self.said.append(text)

    @property
    def s(self):
        return self.game.s

    # travel
    def spot(self):
        return self.s["at"]

    def busy(self):
        return FIGHT if self.s["foe"] else SCENE if self.s["talk"] else None

    def walk(self, route):
        for leg in route.legs:
            if isinstance(leg.way, (Passage, Charm)):
                self.game.ride() if isinstance(leg.way, Passage) else self.game.fly()
            else:
                self.game.swap(leg.way.way) if isinstance(leg.way, Swap) else self.game.push(leg.way)
            if self.s["foe"]:
                return FIGHT
            if self.s["at"] != leg.spot:
                return BLOCKED if self.s["at"][0] == leg.spot[0] else ELSEWHERE
        if route.door:
            self.went_into = route.door[0]
        return ARRIVED

    def fight(self):
        before = self.health()
        kind, gold, frames = self.s["foe"][0], self.s["gold"], self.clock()
        exp = sum(p["exp"] for p in self.s["party"].values())
        out = self.fighter.battle(kind, *([Line(what, i) for i in range(4)] for what in ("strike", "run")),
                                  flee=not self.worth_fighting(kind))
        self.count_the_cost(before)
        gained = sum(p["exp"] for p in self.s["party"].values()) - exp
        if gained:
            self.foes.setdefault(kind, Foes()).add(gained, self.s["gold"] - gold, out.lost, self.clock() - frames)
        self.after_a_fight()

    def read_on(self):
        self.game._pass(30)
        self.s["talk"] = False

    def linger(self):
        self.game.wait()

    def survey(self):
        self.world.waits_at = (AFLOAT, *self.s["raft"]) if self.s["raft"] else None
        self.world.feather = self.have("Feather")
        paid = self.s["cart"] and self.s["gold"] >= 5
        self.world.passages = {CART[0]: (Step(Passage((0, -1)), CART[1], 6, True),)} if paid else {}

    def crowd(self):
        return {self.s["walker"], self.game.hermit} | ({self.s["sentry"]} - {None})

    def speak_to(self, ahead):
        _, x, y = self.spot()
        self.said.append(self.game.ask((ahead[1] - x, ahead[2] - y)))

    def shut(self):
        return set() if self.s["unlocked"] else {DOOR}

    def open_up(self, gate):
        if not any("Rusty Key" in p["things"] for p in self.s["party"].values()):
            raise Stuck("the door is locked")
        self.s["unlocked"] = True

    # look after the party
    def health(self):
        return [Health(w, p["hp"], p["full"], p.get("ill", False)) for w, p in self.s["party"].items()]

    def remedies(self, who):
        return [Remedy(12, 8, lambda w=w: self.game.eat(w, who))
                for w, p in self.s["party"].items() if "Herb" in p["things"]]

    def cures(self, who):
        return [Remedy(0, 3, lambda w=w: self.game.rub_in(w, who))
                for w, p in self.s["party"].items() if "Balm" in p["things"]]

    def rest(self):
        self.go(door=lambda d: d == "I", what="the inn")
        self.game._pass(200)
        for p in self.s["party"].values():
            p.update(hp=p["full"], ill=False)

    # train
    def home(self, place=None):
        return "village"

    def ground(self, place):
        cells = {"village": {("moor", x, y) for x in range(4, 9) for y in (1, 2)},
                 "cave": {("cave", 1, 1), ("cave", 2, 1)}}
        if place not in cells:
            raise Stuck(f"no idea where {place} is")
        return cells[place]

    def pace(self, ground):
        here = self.spot()
        step = next(s for s in self.world.steps_from(here) if s.to in ground)
        while not self.s["foe"]:
            self.game.push(step.way if self.spot() == here else (-step.way[0], -step.way[1]))
        self.fight()

    # shop
    def money(self):
        return self.s["gold"]

    def price(self, thing):
        return PRICES[thing]

    def holds(self, who, thing):
        return self.s["party"][who]["things"].count(thing)

    def room(self, who):
        return 4 - len(self.s["party"][who]["things"])

    def buy(self, thing, who, count=1):
        self.go(door=lambda d: d == "S", what="the shop")
        self.s["gold"] -= PRICES[thing] * count
        assert self.s["gold"] >= 0, "bought something without the money for it"
        self.s["party"][who]["things"] += [thing] * count

    def wear(self, who, thing, count=1):
        if thing in MIGHT:
            self.s["party"][who]["worn"] = thing

    def part_with(self, who, things):
        self.go(door=lambda d: d == "S", what="the shop")
        for thing in things:
            self.s["party"][who]["things"].remove(thing)
            self.s["gold"] += PRICES[thing] // 2

    # dress
    def gain(self, who, thing):
        return MIGHT[thing] - MIGHT.get(self.s["party"][who]["worn"], 0) if thing in MIGHT else None

    def spare(self, who):
        p = self.s["party"][who]
        things = list(p["things"])
        if p["worn"]:
            things.remove(p["worn"])
        return sorted(things, key=PRICES.get)

    def hand_over(self, owner, thing, to):
        self.s["party"][owner]["things"].remove(thing)
        self.s["party"][to]["things"].append(thing)

    def on_sale(self, near):
        return {"Club", "Sword", "Herb", "Balm"} if near == "village" else ()

    def heals(self, thing):
        return 12 if thing == "Herb" else 0

    def relieves(self, thing):
        return thing == "Balm"

    # explore
    def inside(self, place):
        return place == "cave" and self.spot()[0] in ("cave", "cellar")

    def missing(self, place, finds):
        def done(f):
            if isinstance(f, Boss):
                return f.name.lower() in self.s["beaten"]
            return GOLD in self.s["opened"] if f.thing is None else self.have(f.thing)
        return [f for f in finds if not done(f)]

    def leads(self, place, finds):
        def take(where, what):
            self.s["opened"].add(where)
            if isinstance(what, int):
                self.s["gold"] += what
            else:
                self.s["party"]["Ada"]["things"].append(what)
        things = {**CHESTS, ("cellar", 2, 2): "Crown"}
        for (m, x, y), what in things.items():
            if (m, x, y) not in self.s["opened"]:
                yield Lead((m, x, y), frozenset((m, x + dx, y + dy) for dx, dy in WAYS),
                           lambda w=(m, x, y), t=what: take(w, t))
        if any(isinstance(f, Boss) for f in finds):
            m, x, y = TOAD
            yield Lead("the toad", frozenset((m, x - dx, y - dy) for dx, dy in WAYS),
                       lambda: self.s.update(foe=("toad", 16, 40, 25)), hard=True)

    def within_reach(self):
        for name, (m, x, y) in dict(bones=BONES, bell=BELL).items():
            if m in {spot[0] for spot in self.world.reach(self.spot())}:
                yield Lead(name, frozenset((m, x - dx, y - dy) for dx, dy in WAYS),
                           lambda n=name: self.game.look_at(n))

    def people(self, place):
        for name, at in dict(walker=self.s["walker"], hermit=self.game.hermit).items():
            if at[0] == place:
                yield Lead(name, frozenset(self._around(name)), lambda n=name: self._ask(n))

    def _around(self, name):
        m, x, y = self.game.hermit if name == "hermit" else self.s["walker"]
        return {(m, x - dx, y - dy): (dx, dy) for dx, dy in WAYS if cell(m, x - dx, y - dy) == "."}

    def _ask(self, name):
        self.approach(lambda: self._around(name), f"the {name}")
        self.said.append(self.game.ask(self._around(name)[self.spot()]))

    # follow a guide
    def new_game(self):
        self.game.begin()

    def save(self):
        return self.game.save()

    def load(self, state):
        self.game.load(state)

    def clock(self):
        return self.game.frames

    def describe(self, o):
        return f"{o.kind} {o.place or ''} {o.what or ''} {' '.join(map(str, o.who))}".strip()

    def party(self):
        return list(self.s["party"])

    def level(self, who):
        return self.s["party"][who]["level"] if who in self.s["party"] else None

    def go_to(self, place):
        maps = ["cave"] if place == "cave" else [place]
        self.go(goal=lambda s: s[0] in maps, what=place)

    def visit(self, building):
        self.go(door=lambda d: d == building)

    def gather(self, who):
        """Whoever has left waits at the inn."""
        self.go(door=lambda d: d == "I", what="the inn")
        everybody = {**self.s["party"], **self.s["away"]}
        self.s["party"] = {w: p for w, p in everybody.items() if w in who}
        self.s["away"] = {w: p for w, p in everybody.items() if w not in who}
        if missing := [w for w in who if w not in self.party()]:
            raise Stuck(f"{missing} won't come")

    def compose(self):
        self.s["talk"] = False


def words() -> Vocabulary:
    names = [(n, n) for n in PRICES]
    return Vocabulary(place=lambda n: n.lower() if n.lower() in ("village", "cave", "moor") else None,
                      thing=lambda p: closest(p, names, 0.8), people={"ada": "Ada", "bo": "Bo"}, buildings={},
                      outdoors=lambda p: p == "moor", leader="Ada", money="gold",
                      sold=lambda t: PRICES[t] > 0, some=lambda t: 2)


def objectives(guide: str = GUIDE):
    return read_objectives(guide, words())
