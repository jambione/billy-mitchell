"""How Billy fights: he plays a battle through on a copy of the game first, then does what worked.

A battle's dice depend on the frame you press the button, so waiting a moment before "fight" gives a different
battle. He plays a few through side by side and takes the one that went best. If somebody falls in every one of them
he works it out round by round, with everything everybody can do (`skills/battling.py`), and if that doesn't help
either he looks for a way to run. The game is deterministic, so the battle that happens is the one he saw.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace

from ...skills import Stuck
from ...skills.battling import Battling, Move, One, Round, Standing
from ...skills.rehearsing import Copies, Take
from ...systems.genesis.controller import A, B, LEFT, RIGHT
from .hands import BATTLE_PAGE, FIGHT_OR_PLAN, ORDER_OR_RUN, READ, WHAT_TO_DO, WHICH_FOES, Hands
from .memory import ATTACK, BATTLE, DEFEND, TECHNIQUE, USE_ITEM, WALKING, Member, Now
from .rom import ROLF, Rom, Technique
from .world import World

FIGHT, RUN, THINK = "fight", "run", "think"
MAX_BATTLE_FRAMES = 20_000
STALEMATE = 900                       # frames (some eight rounds) in which nobody hurts anybody
CHOOSING_WHO, FOR_WHOM = 4, 5         # the stages of the order menu where you point at one of your own
LINE_UP = (2, 0, 1, 3)                # how they stand on the screen, from left to right, by their place in the party

# Without helpers, a line is good enough to stop looking when nobody ends below this share of their health.
COMFORTABLE = 0.6

FOOD = {17: 20, 18: 60, 19: 255}      # Monomate, Dimate, Trimate: the points they give back
TP = 8                                # the points of healing in one, with the techniques that make the most of it
KILLS_THE_CASTER = {45, 46}           # Sak, Nasak: Nei would do it


@dataclass(frozen=True)
class Order(Move):
    what: int = ATTACK
    which: int = 0                    # technique or item


HIT, NOTHING = Order("attack", hits=True), Order("nothing", what=DEFEND)


@dataclass(frozen=True)
class Line:
    """One way to play a battle: wait `delay` frames at the first choice, then do `what`."""
    what: str
    delay: int


@dataclass
class Outcome:
    line: Line
    won: bool = False
    fled: bool = False
    fallen: tuple[int, ...] = ()          # who was up before and is down after
    lowest: float = 0.0                   # health left, of the one worst off among those who were up
    lost: int = 0                         # health lost by the party
    gained: int = 0                       # EXP gained by the party
    money: int = 0
    frames: int = 0

    @property
    def safe(self) -> bool:
        return (self.won or self.fled) and not self.fallen

    def worth(self) -> tuple:
        """Bigger is better: keep everyone up, then win, then keep some health in hand, then be quick."""
        return (self.safe, self.won, min(self.lowest, COMFORTABLE), -self.frames)


class Fighter(Battling):
    def __init__(self, hands: Hands, copies: Copies | None = None, tries: int = 4) -> None:
        self.hands = self.stage = hands
        self.rom = hands.rom
        self.copies = copies
        self.tries = tries
        self.blows = {}

    def ready(self) -> Now:
        """Wait for the first choice of the battle that has just begun."""
        return self.hands.wait_until(
            lambda n: n.window == FIGHT_OR_PLAN and n.choosing or n.mode != BATTLE, limit=900)

    def fight(self, flee: bool = False) -> Outcome:
        """Deal with the battle that has just begun. `flee`: get away if that is safe."""
        start = self.ready()
        if start.mode != BATTLE:
            return Outcome(Line(FIGHT, 0), won=True, lowest=1.0)
        waits = [7 * i for i in range(self.tries)]
        return self.battle(str(start.formation), [Line(FIGHT, w) for w in waits], [Line(RUN, w) for w in waits], flee)

    def safe(self, outcome: Outcome) -> bool:
        return outcome.safe

    def judge(self, fight: Take) -> Outcome:
        start = self.hands.now()
        with self.hands.imagining():
            self.hands.load(fight.state)
            end = self.hands.now()
        return self._sum_up(Line(THINK, 0), start, end, sum(f for f, _ in fight.pressed))

    def worth(self, outcome: Outcome) -> tuple:
        return outcome.worth()

    def will_do(self, outcome: Outcome) -> bool:
        return outcome.safe and (outcome.fled if outcome.line.what == RUN else outcome.lowest >= COMFORTABLE)

    def play(self, line: Line) -> Outcome:
        """Play a battle this way from its first choice. A line that gets lost in the menus is just a bad one."""
        try:
            return self._play(line, self.hands.now())
        except Stuck:
            return Outcome(line)

    def _play(self, line: Line, start: Now) -> Outcome:
        hands = self.hands
        began = hands.frames
        hands.wait(line.delay)
        if line.what == RUN:
            self._run()
        else:
            for m in hands.now().party:                    # the game starts Nei and Amy off defending, for ever
                if m.alive and m.order == DEFEND and self._armed(m):
                    self.order(m.who, HIT)
            if not self._watch():
                self._run()                  # neither side can hurt the other: nothing to stay for
        return self._sum_up(line, start, self._see_it_out(start), hands.frames - began)

    def _see_it_out(self, start: Now) -> Now:
        """To the end of a battle that has been decided: free to walk again, unless everybody is down."""
        now, story = self.hands.now(), self._duel(start)
        if not now.walking and (story or not now.wiped_out):
            now = self.hands.converse(limit=20_000, whatever_happened=story)
        return now

    @staticmethod
    def _duel(start: Now) -> bool:
        """Nei's own fight. She can't win it, and the story goes on when she hasn't."""
        return ROLF not in {m.who for m in start.party}

    def _sum_up(self, line: Line, start: Now, end: Now, frames: int) -> Outcome:
        out = Outcome(line, frames=frames)
        if self._duel(start):
            out.won, out.lowest = True, 1.0
            return out
        after = {m.who: m for m in end.party}             # somebody may have left with the end of it
        up = [(m, after[m.who]) for m in start.party if m.alive and m.who in after]
        out.fled = any(f.hp for f in end.foes)
        out.won = (end.mode == WALKING or end.over) and not out.fled
        out.fallen = tuple(m.who for m, then in up if not then.alive)
        out.lowest = min((then.hp / max(1, then.max_hp) for _, then in up), default=0.0)
        out.lost = sum(max(0, m.hp - then.hp) for m, then in up)
        out.gained = sum(then.exp - m.exp for m, then in up)
        out.money = end.money - start.money
        return out

    # --- round by round ---------------------------------------------------------------------------------
    def standing(self) -> Standing:
        now = self.hands.now()
        in_battle = now.mode == BATTLE
        reserve = sum(min(FOOD.get(i, 0), m.max_hp) for m in now.party if m.alive for i in m.items) + sum(
            TP * m.tp for m in now.party if m.alive and any(t.heals for t in self._known(m)))
        ours = tuple(One(m.who, m.hp, m.max_hp, tuple(self._moves(m, now)), self._doing(m)) for m in now.party)
        return Standing(ours, tuple(f.hp for f in now.foes), reserve,
                        won=not in_battle and not now.wiped_out, lost=now.wiped_out)

    def _known(self, m: Member) -> list[Technique]:
        return [self.rom.techniques[i] for i in self.rom.battle_techniques(m.who)[:m.battle_skills]]

    def _armed(self, m: Member) -> bool:
        return any(self.rom.items[i].attack for i in m.worn[1:3])

    def _moves(self, m: Member, now: Now) -> Iterator[Order]:
        """Everything somebody could do in the next round."""
        yield HIT
        everyone = [o.who for o in now.party if o.alive and not o.poisoned]        # nothing heals the poisoned
        for t in self._known(m):
            if t.cost > m.tp or t.id in KILLS_THE_CASTER:
                continue
            order = Order(t.name, TP * t.cost, what=TECHNIQUE, which=t.id)
            if t.hits:
                yield self._spell(t)
            elif t.protects:
                yield replace(order, protects=True)
            elif t.heals:
                for whom in [None] if t.for_everyone else everyone:
                    yield replace(order, heals=t.power, whom=whom)
        for i in {i for i in m.spare if i in FOOD}:
            for whom in everyone:
                yield Order(self.rom.items[i].name, FOOD[i], heals=FOOD[i], whom=whom, what=USE_ITEM, which=i)

    def _doing(self, m: Member) -> Order:
        """What somebody has been told to do; what isn't for the enemies counts as nothing."""
        if m.order == TECHNIQUE and (t := self.rom.techniques[m.using]).hits:
            return self._spell(t)
        return HIT if m.order == ATTACK else NOTHING

    @staticmethod
    def _spell(t: Technique) -> Order:
        return Order(t.name, TP * t.cost, hits=True, power=t.power, what=TECHNIQUE, which=t.id)

    def play_round(self, line: Round) -> Standing:
        hands = self.hands
        start = hands.now()
        try:
            hands.wait(line.wait)
            for who, order in line.orders:
                self.order(who, order)
            self._watch(one_round=True)
            now = hands.now()
            if now.window != FIGHT_OR_PLAN or now.mode != BATTLE:
                self._see_it_out(start)
            return self.standing()
        except Stuck:                                      # lost in the menus: not the way to go
            return Standing((), (), lost=True)

    def order(self, who: int, order: Order) -> None:
        """From the first menu of a battle: strategy, orders, who, what, and then with what and for whom."""
        hands = self.hands
        party = [m.who for m in hands.now().party]
        hands.pick(1)
        hands.settle()
        hands.pick(0)
        self._point_at(who, party, CHOOSING_WHO)
        if hands.wait_until(lambda n: n.window == WHAT_TO_DO and n.choosing, limit=60).window != WHAT_TO_DO:
            raise Stuck("couldn't get to the orders in a battle")
        hands.pick(order.what, across=True)
        if order.what in (TECHNIQUE, USE_ITEM):
            m = hands.now().member(who)
            listed = [t.id for t in self._known(m)] if order.what == TECHNIQUE else list(m.items)
            row = listed.index(order.which)
            if len(listed) > BATTLE_PAGE:
                for _ in range(row // BATTLE_PAGE):
                    hands.pick(0)
                row = 1 + row % BATTLE_PAGE
            hands.pick(row)
            hands.settle()
            hands.wait(4)
            if hands.now().window == WHICH_FOES:
                hands.pick(0)
            elif order.whom is not None:
                self._point_at(order.whom, party, FOR_WHOM)
        now = hands.wait_until(lambda n: n.window == FIGHT_OR_PLAN and n.choosing, limit=120)
        m = now.member(who)
        if now.window != FIGHT_OR_PLAN or (m.order, m.using if order.which else 0) != (order.what, order.which):
            raise Stuck(f"couldn't give the order to {order.name}")

    def _point_at(self, who: int, party: list[int], stage: int) -> None:
        """Move the finger along the row they stand in, and choose one of ours."""
        hands = self.hands
        row = [i for i in LINE_UP if i < len(party)].index(party.index(who))
        now = hands.wait_until(lambda n: n.stage == stage and not n.window and not n.pending, limit=60)
        for _ in range(8):
            if now.cursor == row:
                hands.tap(A)
                return
            hands.tap(RIGHT if row > now.cursor else LEFT)
            now = hands.now()
        raise Stuck("couldn't point at one of ours in a battle")

    def _watch(self, one_round: bool = False) -> bool:
        """Let the rounds run until the last enemy, or the last of us, is down; False if it's a stalemate.
        Most messages pass by themselves; some ("is no longer paralysed") wait for a button, and the battle
        with them. `one_round`: only until there are orders to give again."""
        hands = self.hands
        if one_round:
            hands.pick(0)
            hands.wait_until(lambda n: not n.choosing, limit=30)
            hands.do((READ, B), (READ, 0))                  # any button brings the menu back after the round
        began = moved = hands.frames
        health = None
        while hands.frames - began < MAX_BATTLE_FRAMES:
            now = hands.now()
            if now.mode != BATTLE or now.wiped_out or not any(f.hp for f in now.foes):
                return True
            everyone = [m.hp for m in now.party], [f.hp for f in now.foes]
            if everyone != health:
                health, moved = everyone, hands.frames
            if now.window == FIGHT_OR_PLAN and now.choosing:
                if one_round:
                    return True
                if hands.frames - moved > STALEMATE:
                    return False
                hands.pick(0)
            elif now.message:
                hands.do((READ, A), (READ, 0))
            elif hands.frames - moved > STALEMATE:
                hands.do((READ, B), (READ, 0))              # a button brings the menu back after the round
            else:
                hands.wait(8)
        return False

    def _run(self) -> None:
        """Strategy, then run. Getting caught puts the first menu back: keep trying."""
        hands = self.hands
        for _ in range(8):
            hands.pick(1)
            now = hands.wait_until(lambda n: n.window == ORDER_OR_RUN and n.choosing, limit=120)
            if now.window != ORDER_OR_RUN:
                return
            hands.pick(1)
            now = hands.wait_until(
                lambda n: n.mode != BATTLE or n.wiped_out or n.window == FIGHT_OR_PLAN and n.choosing,
                limit=3000, every=4) if self._caught() else hands.now()
            if now.mode != BATTLE or now.wiped_out or now.window != FIGHT_OR_PLAN:
                return

    def _caught(self) -> bool:
        """After "run": read the message; True if the battle goes on."""
        hands = self.hands
        for _ in range(60):
            now = hands.settle()
            if now.mode != BATTLE or now.wiped_out:
                return False
            if now.window == FIGHT_OR_PLAN:
                return True
            hands.tap(A)
        return True


def open_copy() -> Fighter:
    """A copy of the game with somebody to fight on it, for a helper process."""
    from ...systems.genesis.system import GenesisSystem
    session = GenesisSystem("PhantasyStarII-Genesis-v0").connect()
    session.wait_until_live()
    rom = Rom.load()
    return Fighter(Hands(session, rom, World(rom)))
