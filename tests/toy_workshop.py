"""A made-up corridor full of things in the way, to show that using the right item isn't about any particular game
(`billy/skills/wielding.py`).

A bush burns, or is cut down with some patience. A cracked wall takes a bomb, and whoever stays beside one gets hurt. An eye
has to be hit with an arrow while it is open. A plain wall is a plain wall. He holds one item at a time, and the menu goes
through them one by one.
"""
from __future__ import annotations

import pickle
from contextlib import contextmanager
from typing import NamedTuple

from billy.skills.rehearsing import Copies
from billy.skills.wielding import Item, Knack, Wielding

NEXT, USE, BACK = 1, 2, 4
MENU, BLINK = 10, 40                                      # frames for one item further, and for the eye to open and shut
SCARCE = {"bomb": 300.0, "arrow": 30.0}


class Game:
    """The console: buttons, frames, and saving all of it."""
    watched = False

    def __init__(self, things=("bush", "crack", "eye"), bag=None, health=6) -> None:
        self.pressed = []
        self.s = dict(things=list(things), bag=dict(bag or {"knife": None, "candle": None, "bomb": 2, "arrow": 5}),
                      hand="knife", frame=0, health=health, cuts=0)

    def do(self, *presses) -> None:
        for frames, buttons in presses:
            s = self.s
            if buttons & NEXT:
                names = list(s["bag"])
                s["hand"] = names[(names.index(s["hand"]) + 1) % len(names)]
            s["frame"] += frames
            if buttons & USE:
                self._used(s["hand"], bool(buttons & BACK))
        self.pressed = [*self.pressed, *presses]

    def _used(self, item: str, back: bool) -> None:
        s, thing = self.s, self.s["things"][0] if self.s["things"] else None
        if s["bag"][item] is not None:
            if not s["bag"][item]:
                return
            s["bag"][item] -= 1
        if item == "bomb" and not back:
            s["health"] -= 2
        s["cuts"] += item == "knife" and thing == "bush"
        if (thing == "bush" and (item in ("candle", "bomb") or s["cuts"] >= 3) or (thing, item) == ("crack", "bomb")
                or (thing, item) == ("eye", "arrow") and s["frame"] // BLINK % 2):
            s["things"], s["cuts"] = s["things"][1:], 0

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

    def carry_on_from(self, state: bytes, pressed) -> None:
        self.do(*pressed)
        assert self.save() == state, "what he did in his head has to come to the same for real"


class Now(NamedTuple):
    ahead: tuple
    bag: tuple
    hand: str
    health: int


class Handyman(Wielding):
    """Billy, with a bag of things he has never seen."""

    def __init__(self, game: Game | None = None, copies: Copies | None = None, knack: Knack | None = None) -> None:
        self.stage = self.game = game or Game()
        self.copies, self.knack, self.hearsay = copies, knack or Knack(), {}

    def look(self):
        s = self.game.s
        return Now(tuple(s["things"]), tuple(s["bag"].items()), s["hand"], s["health"])

    def items(self, now):
        return [Item(name, left, SCARCE.get(name, 0.0)) for name, left in now.bag]

    def in_hand(self, now):
        return [now.hand]

    def take_in_hand(self, item):
        while self.look().hand != item:
            self.game.do((MENU, NEXT))

    def ways(self, item, on):
        """From close by, from farther off, or after a while."""
        return (USE, 0), (USE | BACK, 0), (USE, BLINK), (USE | BACK, BLINK)

    def use(self, item, on, how):
        buttons, wait = how
        if wait:
            self.game.do((wait, 0))
        for _ in range(3 if item == "knife" else 1):
            self.game.do((20, buttons))

    def kind(self, on):
        return on[0]

    def worked(self, on, now):
        """`on`: what it is, and how many things are in the way with it."""
        return len(now.ahead) < on[1]

    def said_to_work(self, kind):
        return self.hearsay.get(kind, ())

    def losses(self, began, now):
        return None if now.health <= 0 else 100.0 * (began.health - now.health)

    def next(self):
        """Whatever is in the way."""
        ahead = self.look().ahead
        return self.deal_with((ahead[0], len(ahead)))


def open_copy() -> Handyman:
    return Handyman()
