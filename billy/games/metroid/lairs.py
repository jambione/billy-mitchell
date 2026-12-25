"""The big ones: going to them well supplied, beating them, and getting out alive."""
from __future__ import annotations

from ...skills import Stuck, TheEnd
from ...systems.nes.controller import UP
from .memory import BARRIER, KRAID_HIMSELF, ON_A_LIFT, RIDLEY_HIMSELF, THE_BRAIN, Now
from .samus import Supplies
from .travels import A_RIDE, On, Traveller

READY = {KRAID_HIMSELF: Supplies(150, 50), RIDLEY_HIMSELF: Supplies(250, 50), THE_BRAIN: Supplies(250, 150)}
#                                            what she wants to have when she gets there, if she has no idea what it will take
THE_LAST_LIFT = 0x8F                       # it goes out of here, up to the surface


class Challenger(Traveller):
    """Samus, up to those who are no ordinary creatures."""

    def face(self, whom: int, what: str, ready: Supplies | None = None) -> None:
        """Go to one of them, with this much of everything, and beat it."""
        ready = ready or READY[whom]
        if whom in self.look().beaten:
            return
        if whom == THE_BRAIN:
            return self._face_the_brain(what, ready)
        lair = self.terrain(self.look()).area.lair
        if lair is None:
            raise Stuck(f"{what} isn't around here")
        self.go_into(self.nearest(lair), f"to {what}", ready)
        self.fight(whom, f"to beat {what}")

    def _face_the_brain(self, what: str, ready: Supplies) -> None:
        """There are barriers on the way to her, one after the other, and they grow back."""
        rooms = list(dict.fromkeys(self.rom.barriers))
        here = self.look().room
        for room in rooms[rooms.index(here):] if here in rooms else rooms:
            self.go_into(room, f"to {what}", ready if room == rooms[0] else Supplies())
            while (barrier := _next_barrier(self.look())) is not None:
                self.fight(barrier, "through the barrier")
        self.fight(THE_BRAIN, f"to beat {what}")

    def escape(self) -> None:
        """Everything is about to blow up: out of here by the last lift. Raises TheEnd."""
        self.wait_until(lambda now: now.time_left is not None or now.over)
        places = self.platforms(THE_LAST_LIFT)
        self.reach(places, On(places), "to the last lift", goal=self._goal("to the last lift", min(places)))
        self.wait_until(lambda now: now.does == ON_A_LIFT or now.over, UP)
        for _ in range(A_RIDE // 4):
            if self.look().over:
                raise TheEnd
            self.pad.do((4, 0))
        raise Stuck("the last lift doesn't get her out")


def _next_barrier(now: Now) -> int | None:
    """The first one she comes to in this room, if there is one left. She comes from the right."""
    left = [foe for foe in now.foes if foe.kind >= BARRIER and foe.x < now.x and (foe.x // 256, foe.y // 240) == now.room]
    return max(left, key=lambda foe: foe.x).kind if left else None
