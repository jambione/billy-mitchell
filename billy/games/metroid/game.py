"""Metroid (NES): how the rest of Billy gets at it. He plays it by its guide (`adventure.py`) and no other way."""
from __future__ import annotations

from ...abstractions import BootError, Game, Observation, ReflexPolicy, Session
from ...systems.nes.system import NesSystem
from .memory import RAM_SIZE


class MetroidGame(Game):
    name = "Metroid"
    RETRO_GAME = "Metroid-Nes-v0"
    by_search = takes_demos = False

    def __init__(self) -> None:
        self.system = NesSystem(self.RETRO_GAME, ram_size=RAM_SIZE, every_button=True)     # SELECT changes to missiles

    def by_the_guide(self, session: Session, folder, say):
        from ...skills.rehearsing import Copies
        from .adventure import Adventure
        from .samus import open_copy
        return Adventure(session, folder, say, Copies(open_copy, racing=True))

    def skilled_players(self) -> tuple[type, ...]:
        from .adventure import Adventure
        from .lairs import Challenger
        from .terrain import Terrain
        return Terrain, Challenger, Adventure

    # What search and reflex would need.
    def observe(self, frame: int, ram: bytes, rgb=None) -> Observation:
        raise NotImplementedError("Billy plays Metroid by its guide")

    def boot(self, session: Session) -> Observation:
        raise BootError("Billy plays Metroid by its guide")

    def make_reflex(self) -> ReflexPolicy:
        raise NotImplementedError("Billy plays Metroid by its guide")
