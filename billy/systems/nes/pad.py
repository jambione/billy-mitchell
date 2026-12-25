"""The NES pad for whoever plays by the guide: on the live game or on a copy of it."""
from __future__ import annotations

from compression import zstd

from ...controls import Controls, Presses


class NesPad(Controls):
    """What every NES game played on copies needs. A game adds how to `look`."""

    def save(self) -> bytes:
        """The whole game, packed: a search keeps thousands of these and sends them to and fro."""
        return zstd.compress(self.session.clone_state(), level=-3)

    def load(self, state: bytes) -> None:
        super().load(zstd.decompress(state))

    def carry_on_from(self, state: bytes, pressed: Presses) -> None:
        """A copy got that far. It may have been a bare console, so it is done again for real, only without a picture."""
        seen, self.unseen = self.unseen, True
        try:
            self.do(*pressed)
        finally:
            self.unseen = seen
