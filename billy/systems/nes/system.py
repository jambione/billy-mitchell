"""The NES system: in-process stable-retro transport + NES controller."""
from __future__ import annotations

from ...abstractions import Session, System
from .controller import NesController
from .retro_session import RetroSession

RAM_SIZE = 0x800


class NesSystem(System):
    name = "nes"
    ram_size = RAM_SIZE

    def __init__(self, retro_game: str | None = None, retro_inttype=None, ram_size: int = RAM_SIZE,
                 every_button: bool = False) -> None:
        self.controller = NesController()
        self.ram_size = ram_size       # more than the console's own: what the cartridge has comes after it
        self.every_button = every_button        # stable-retro leaves SELECT and START out of most games
        self.retro_game = retro_game   # stable-retro integration id (None -> RetroSession default)
        self.retro_inttype = retro_inttype

    def connect(self) -> Session:
        """An in-process stable-retro session (no external emulator, no file IPC)."""
        import stable_retro as retro
        return RetroSession(game=self.retro_game, inttype=self.retro_inttype, ram_size=self.ram_size,
                            restricted_actions=retro.Actions.ALL if self.every_button else None)

    def launch_command(self, rom: str) -> str:
        # Kept for the System ABC; stable-retro runs in-process, nothing to launch.
        return "python -m retro.import roms/   # one-time ROM import"
