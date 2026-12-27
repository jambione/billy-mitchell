"""Billy's hands on the Genesis pad: walking a route, answering windows, talking his way through scenes.

Everything here goes through the live `Session`, so the same code plays headless, in a window, or on a clone
while he thinks something through. Nothing in this file decides WHAT to do; it carries things out and reports
honestly how they went, by looking at the game afterwards rather than assuming a button did its job.
"""
from __future__ import annotations

from collections.abc import Callable
from itertools import chain, repeat

from ...abstractions import Session
from ...controls import Controls
from ...skills import Stuck
from ...skills.travelling import ARRIVED, BLOCKED, ELSEWHERE, FIGHT, SCENE
from ...skills.wayfinding import Passage, Route, Swap
from ...systems.genesis.controller import A, B, DOWN, GEN_A, LEFT, RIGHT, START, UP
from . import memory
from .memory import BATTLE, ENDING, INDOORS, WALKING, Now
from .rom import AFLOAT, Rom, Spot
from .world import DOWN as SOUTH
from .world import LEFT as WEST
from .world import RIGHT as EAST
from .world import UP as NORTH
from .world import World

PUSH = {NORTH: UP, SOUTH: DOWN, WEST: LEFT, EAST: RIGHT}

STEP_FRAMES = 16
FLOAT_FRAMES = 8                # the Jet Scooter is twice as fast
END_OF_FALL = 1800              # frames: some shafts go down fourteen floors
TAP, AFTER = 4, 8               # a press, and the time the game needs to notice it was let go
READ = 2                        # reading on: on and off this fast is as fast as the game follows

# The windows that ask for a choice, by their id.
MENU, WHO_USES, ITEM_LIST, ITEM_ACTION = 0x01, 0x02, 0x03, 0x05
GOODS, WHO_CARRIES, YES_NO, BUY_SELL, HEAL_CURE = 0x28, 0x5B, 0x1F, 0x22, 0x27
YES_NO_2, WHO_EQUIPS, EQUIP_LIST, WHICH_HAND = 0x20, 0x3A, 0x1A, 0x39
TECHNIQUE_LIST, ON_WHOM = 0x12, 0x06
PAGE = 8                                 # a longer list gets a "next" row on top and a second window, one up
SECOND_PAGES = {w + 1: w for w in (ITEM_LIST, EQUIP_LIST, TECHNIQUE_LIST)}
HOME, WHO_COMES = 0x29, 0x33             # at Rolf's house: strength / reorganize / outside, and who comes along
NAMING = 0x24                            # letters to pick from, for a name
FIGHT_OR_PLAN, ORDER_OR_RUN, WHAT_TO_DO, WHICH_FOES = 0x60, 0x61, 0x63, 0x64
BATTLE_PAGE = 4                          # in a battle a list longer than this has "next" on top of every page

# The rows of the main menu.
ITEM, STATE, TECHNIQUE, STRENGTH, EQUIP = range(5)
USE, GIVE = range(2)
YES, NO = range(2)


def in_turn(*rows: int) -> Callable[[Now], int]:
    """Answer the first questions like this, and agree to everything after them."""
    answers = chain(rows, repeat(YES))
    return lambda _: next(answers)


def paged(now: Now, index: int, count: int) -> int:
    """The row to pick for the index-th entry of a list this long: the entry itself, or "next" to turn the page."""
    if count <= PAGE:
        return index
    page = 1 if now.window in SECOND_PAGES else 0
    return 1 + index % PAGE if index // PAGE == page else 0


class Hands(Controls):
    skims = False

    def __init__(self, session: Session, rom: Rom, world: World) -> None:
        super().__init__(session)
        self.rom, self.world = rom, world

    # --- the basics ---------------------------------------------------------------------------------
    @property
    def ram(self) -> bytes:
        return self.session.read_state().ram

    def now(self) -> Now:
        return memory.read(self.ram)

    def wait(self, frames: int) -> None:
        if frames:
            self.do((frames, 0))

    def tap(self, button: int, after: int = AFTER) -> None:
        self.do((TAP, button), (after, 0))

    def wait_until(self, ready: Callable[[Now], bool], limit: int = 600, every: int = 2) -> Now:
        """Let the game run until `ready`; the state then, whether or not it ever was."""
        now = self.now()
        spent = 0
        while not ready(now) and spent < limit:
            self.wait(every)
            spent += every
            now = self.now()
        return now

    def free_to_walk(self, limit: int = 600) -> bool:
        """Wait for a map to finish coming up. False if something else turned up instead."""
        began = self.frames
        while self.frames - began < limit:
            now = self.wait_until(lambda n: n.walking or n.windows or n.mode != WALKING, limit=limit)
            if not now.walking:
                return False
            if self._pad_works(now.spot):
                if memory.silenced(self.ram):
                    self._mend_the_sound()
                return True
            self.wait(AFTER)
        return False

    def _mend_the_sound(self) -> None:
        """What Lutz has to say before he hands out the Neisword is so long that it runs over the memory of the sound
        player. That stops, and the next time the game waits for a jingle to end it waits for ever. Pausing it, and
        going on, starts the player again."""
        self.do((TAP, START), (20, 0), (TAP, START), (30, 0))

    def _pad_works(self, here: Spot) -> bool:
        """In some scenes, and while a map is changing, everything looks as if he could walk and he can't: see if the
        menu would open, and right here."""
        with self.imagining():
            self.tap(A)
            now = self.wait_until(lambda n: n.window == MENU, limit=30)
            return now.window == MENU and now.spot == here

    # --- walking ------------------------------------------------------------------------------------
    def walk(self, route: Route, stop: Callable[[Now], bool] | None = None) -> str:
        """Walk a planned route. Ends early, and says why, as soon as something else happens."""
        for leg in route.legs:
            how = self.step(leg.way, leg.spot, leg.warps)
            if how != ARRIVED:
                return how
            if stop is not None and stop(self.now()):
                return ARRIVED
        if route.door:
            event, way = route.door
            return self._enter(way)
        return ARRIVED

    def step(self, way: tuple[int, int], to: Spot, warps: bool = False) -> str:
        """Take one step; says how it ended, like `walk`."""
        if isinstance(way, Swap):
            return self._swap(way.way, to)
        if isinstance(way, Passage):
            return self._take(way, to)
        self.do((FLOAT_FRAMES if to[0] == AFLOAT else STEP_FRAMES, PUSH[way]))
        now = self.now()
        if not warps and now.spot == to and now.mode == WALKING and not now.windows:
            return ARRIVED
        if now.mode == BATTLE:
            return FIGHT
        if warps or now.loading:
            now = self.wait_until(lambda n: n.mode != WALKING or n.windows or (n.spot == to and not n.loading),
                                  limit=240)
            if now.mode == WALKING and not now.windows:
                self.free_to_walk(limit=END_OF_FALL)
                now = self.now()
        if now.mode == BATTLE:
            return FIGHT
        if now.mode != WALKING or now.windows:
            return SCENE
        now = self.wait_until(lambda n: n.aligned, limit=STEP_FRAMES + 2, every=1)
        if now.spot == to:
            return ARRIVED
        return BLOCKED if now.map == to[0] else ELSEWHERE

    def _swap(self, way: tuple[int, int], to: Spot) -> str:
        """Get on or off the Jet Scooter. The game asks whether he wants to."""
        self.face(way)
        if not self.now().walking:
            return FIGHT if self.now().mode == BATTLE else SCENE
        self.search()
        return ARRIVED if self.now().spot == to else BLOCKED

    def _take(self, passage: Passage, to: Spot) -> str:
        """Go in where the spaceship or the teleporter is, or turn to whoever takes people there, ask for it, and say
        yes to all the rest."""
        m, x, y = self.now().spot
        if self.world.map(m).door(x + passage.way[0], y + passage.way[1]):
            how = self._enter(passage.way)
            if how != ARRIVED:
                return how
        else:
            self.face(passage.way)
            self.tap(GEN_A, after=16)
        ask = YES if passage.ask is None else passage.ask
        spot = self.converse(answer=lambda n: YES if n.window in (YES_NO, YES_NO_2) else ask).spot
        return ARRIVED if spot == to else BLOCKED if spot[0] != to[0] else ELSEWHERE

    def _enter(self, way: tuple[int, int]) -> str:
        """Push into a building's door until its inside comes up."""
        for _ in range(6):
            self.do((STEP_FRAMES, PUSH[way]))
            now = self.wait_until(lambda n: n.mode != WALKING, limit=40)
            if now.mode == INDOORS:
                return ARRIVED
            if now.mode == BATTLE:
                return FIGHT
        return BLOCKED

    def face(self, way: tuple[int, int]) -> None:
        """Turn towards something solid: a push that can't move him still turns him."""
        self.do((TAP, PUSH[way]), (STEP_FRAMES, 0))

    def search(self, answer: Callable[[Now], int | None] | None = None) -> bool:
        """Search or talk to what he's facing. That's the pad's own A; the button that confirms opens the menu.
        True if there was anything to it."""
        self.tap(GEN_A, after=16)
        found = not self.now().walking
        self.converse(answer)
        return found

    # --- windows and talk -----------------------------------------------------------------------------
    def settle(self, limit: int = 600) -> Now:
        """Let windows and fades finish; ends with a choice to make, a message to read, or free to walk."""
        now = self.wait_until(lambda n: not n.pending and not n.loading, limit=limit)
        if now.choosing:
            self.wait(2)                 # the cursor still belongs to the window before for a frame or two
            now = self.now()
        return now

    def pick(self, row: int, across: bool = False) -> None:
        """Move the cursor of the window that is asking to a row (or along it), and confirm it."""
        now = self.settle()
        if not now.choosing:
            raise Stuck(f"nothing is asking for a choice (window {now.window:#x}, {now.windows} open)")
        window = now.window
        if row > now.last:
            raise Stuck(f"window {window:#x} has no row {row} (last is {now.last})")
        for _ in range(4 * (now.last + 1)):
            if now.cursor == row:
                self.tap(A)
                return
            on, back = (RIGHT, LEFT) if across else (DOWN, UP)
            self.tap(on if (row - now.cursor) % (now.last + 1) <= (now.last + 1) // 2 else back, after=4)
            now = self.now()
            if now.window != window:
                raise Stuck(f"window {window:#x} closed while choosing")
        raise Stuck(f"the cursor of window {window:#x} never got to row {row}")

    def sign(self) -> None:
        """Give whatever wants one a name. Any will do: one letter, and END is three rows down and two words along."""
        for button in (A, DOWN, DOWN, DOWN, RIGHT, RIGHT, A):
            self.tap(button, after=20)

    def converse(self, answer: Callable[[Now], int | None] | None = None, limit: int = 6000,
                 whatever_happened: bool = False) -> Now:
        """Read through a scene. `answer` picks a row for each question (None = back out of it); without
        it every question gets its first row, "yes". Ends when he can walk again, or a battle starts; the
        messages at the end of a battle count as a scene too, and so does the ending, which leads back to the title.
        With everybody down there is nothing more to read, unless `whatever_happened` the story is known to go on."""
        spent = 0
        fighting = self.now().mode == BATTLE
        while spent < limit:
            now = self.settle()
            fighting = fighting and now.mode == BATTLE
            if now.over:                                   # it runs by itself
                return self.wait_until(lambda n: n.mode != ENDING, limit=30_000)
            if now.mode == BATTLE and not fighting or now.wiped_out and not whatever_happened:
                return now
            before = self.frames
            if now.mode == WALKING and not now.windows:
                if self.free_to_walk():
                    return self.now()
                spent += self.frames - before
                continue
            if now.choosing and now.window == NAMING:
                self.sign()
            elif now.choosing:
                row = 0 if answer is None else answer(now)
                if row is None:
                    self.tap(B)
                else:
                    self.pick(row)
            else:
                self.do((READ, A), (READ, 0))
            spent += self.frames - before
        raise Stuck(f"a scene that never ends ({limit} frames)")

    def close_windows(self, limit: int = 1200) -> Now:
        """Back out of whatever is open."""
        spent = 0
        now = self.settle()
        while (now.windows or now.mode == INDOORS) and spent < limit:
            self.tap(B)
            spent += TAP + AFTER
            now = self.settle()
        return now
