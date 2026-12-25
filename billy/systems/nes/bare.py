"""Trying things out on a console without picture and sound: the same game, 14 to 30 times as fast.

`bare.c` runs the cartridge's own code and keeps the emulator's time, but draws nothing. Held against the emulator over
100,000 frames of random buttons, every byte of the game's memory was the same after every move; `tests/test_bare_nes.py`
goes on checking that with the cartridges that are there. A game saved on the emulator can be loaded here, but not the
other way round: what has been found here is then done for real.

It is compiled when it is first needed. That takes a C compiler (on a Mac: xcode-select --install). Without one, or with a
cartridge it doesn't know, `connect` says None, and whoever asked goes on with the emulator, only slower.
"""
from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import platform
import shutil
import struct
import subprocess
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import NamedTuple

from ...abstractions import Step

log = logging.getLogger(__name__)

SOURCE = Path(__file__).with_name("bare.c")
MEMORY = 0x2800                            # the console's 2 KB, and the 8 KB on the cartridge
HEADER, BANK = 16, 0x4000                  # of a cartridge file
MAPPERS = 0, 1
TROUBLE = {1: "it uses an instruction that isn't in the book", 2: "it asks the sound chip something",
           4: "it asks something that isn't there", 8: "it reads the picture while it is drawn",
           16: "it wants to be interrupted by a chip"}


class CantTell(Exception):
    """The game did something the bare console doesn't know how to do."""


class _State(ctypes.Structure):
    """`State` in bare.c."""
    _fields_ = [("ram", ctypes.c_uint8 * 0x800), ("wram", ctypes.c_uint8 * 0x2000), ("names", ctypes.c_uint8 * 0x800),
                ("tiles", ctypes.c_uint8 * 0x2000), ("sprites", ctypes.c_uint8 * 0x100),
                ("palette", ctypes.c_uint8 * 0x20), ("clock", ctypes.c_uint64), ("last_reset", ctypes.c_uint64),
                ("next_byte", ctypes.c_uint64), ("left", ctypes.c_int32), ("to_fetch", ctypes.c_int32),
                ("pc", ctypes.c_uint16), ("address", ctypes.c_uint16),
                ("next_address", ctypes.c_uint16),
                *((name, ctypes.c_uint8) for name in (
                    "a", "x", "y", "s", "p", "nmi", "control", "mask", "status", "sprite", "sprite_low", "latch",
                    "fine_x", "second", "buffer", "odd", "warming_up", "pad", "strobe")),
                ("bit", ctypes.c_uint8 * 2), ("mmc", ctypes.c_uint8 * 4), ("collected", ctypes.c_uint8),
                *((name, ctypes.c_uint8) for name in ("bits", "recording", "length", "fetched"))]


SIZE = ctypes.sizeof(_State)
# What the emulator calls each part when it saves a game.
PARTS = {"RAM": "ram", "WRAM": "wram", "NTAR": "names", "CHRR": "tiles", "SPRA": "sprites", "PRAM": "palette",
         "TSBS": "clock", "LRST": "last_reset", "ICou": "left", "PC": "pc", "RADD": "address", "TADD": "next_address",
         "A": "a", "X": "x", "Y": "y", "S": "s", "P": "p", "PSPL": "sprite_low", "PGEN": "latch", "XOFF": "fine_x",
         "VTGL": "second", "VBUF": "buffer", "KOOK": "odd", "DEAD": "warming_up", "LSTS": "strobe", "JYRB": "bit",
         "DREG": "mmc", "BFFR": "collected", "BFRS": "bits", "5SIZ": "to_fetch", "5FMT": "recording", "5SZL": "length",
         "5VDM": "fetched"}
RATES = 428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54      # of recorded sounds


def _parts(saved: bytes) -> Iterator[tuple[str, bytes]]:
    """A game saved by the emulator: 16 bytes, then sections of [what, size] with parts of [name, size, bytes]."""
    at = 16
    while at < len(saved):
        end = at + 5 + struct.unpack_from("<I", saved, at + 1)[0]
        at += 5
        while at < end:
            name, size = struct.unpack_from("<4sI", saved, at)
            yield name.rstrip(b"\0").decode("latin1"), saved[at + 8:at + 8 + size]
            at += 8 + size


def _from_the_emulator(saved: bytes) -> bytes:
    state = _State()
    until_the_next_bit = bits_done = not_told = 0
    missing = set(PARTS)
    for name, value in _parts(saved):
        missing.discard(name)
        if name == "PPUR":
            state.control, state.mask, state.status, state.sprite = value
        elif name == "IQLB" and any(value):
            raise CantTell("it is being interrupted by a chip")
        elif name == "5ACC":
            until_the_next_bit, = struct.unpack("<i", value)
        elif name == "5BIT":
            bits_done = value[0]
        elif name == "ICoa":                                 # cycles that the sound chip hasn't been told of yet
            not_told, = struct.unpack("<i", value)
        elif name in PARTS:
            field = getattr(_State, PARTS[name])
            if field.size != len(value):
                raise CantTell(f"the emulator keeps {len(value)} bytes of {name} and not {field.size}")
            ctypes.memmove(ctypes.byref(state, field.offset), value, len(value))
    if missing - {"WRAM", "LRST", "DREG", "BFFR", "BFRS", "CHRR"}:             # which not every cartridge has
        raise CantTell("that isn't a game saved on the emulator")
    state.next_byte = state.clock - not_told + until_the_next_bit + (7 - bits_done) * RATES[state.recording & 15]
    return bytes(state)


@cache
def _built() -> ctypes.CDLL | None:
    """The console, compiled if that hasn't been done yet."""
    source = SOURCE.read_bytes() + platform.machine().encode()
    built = SOURCE.with_name(f".bare-{hashlib.sha256(source).hexdigest()[:12]}.so")
    try:
        if not built.exists():
            compiler = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
            if compiler is None:
                raise OSError("there is no C compiler")
            fresh = built.with_suffix(f".{os.getpid()}")               # others may be at it, too
            subprocess.run([compiler, "-O3", "-shared", "-fPIC", "-o", str(fresh), str(SOURCE)], check=True,
                           capture_output=True)
            fresh.replace(built)
        nes = ctypes.CDLL(str(built))
    except (OSError, subprocess.CalledProcessError) as e:
        log.warning("no fast copies of the console (%s): trying things out takes about ten times as long", e)
        return None
    nes.bare_new.restype = ctypes.c_void_p
    nes.bare_new.argtypes = ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int
    nes.bare_free.argtypes = ctypes.c_void_p,
    nes.bare_save.argtypes = nes.bare_load.argtypes = ctypes.c_void_p, ctypes.c_char_p
    nes.bare_run.argtypes = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint8
    assert nes.bare_size() == SIZE
    return nes


class Seen(NamedTuple):
    ram: bytes
    frame: int = 0
    done: bool = False


class BareSession:
    """As much of a `Session` as it takes to try things out. There is nothing to watch."""

    watched = False

    def __init__(self, nes: ctypes.CDLL, cartridge: bytes) -> None:
        self._nes = nes
        self._rom = cartridge[HEADER:HEADER + BANK * cartridge[4]]     # it is read from there all the time
        self._it = nes.bare_new(self._rom, cartridge[4], _mapper(cartridge), cartridge[6] & 1)
        self._room = ctypes.create_string_buffer(SIZE)

    def __del__(self) -> None:
        self._nes.bare_free(self._it)

    def skim(self, plan: Sequence[Step]) -> None:
        for step in plan:
            if trouble := self._nes.bare_run(self._it, step.frames, step.buttons):
                raise CantTell(", and ".join(what for bit, what in TROUBLE.items() if trouble & bit))

    send_plan = skim

    def read_state(self) -> Seen:
        return Seen(ctypes.string_at(self._it, MEMORY))                # they come first in everything that changes

    def clone_state(self) -> bytes:
        self._nes.bare_save(self._it, self._room)
        return self._room.raw

    def restore(self, state: bytes) -> None:
        """Go on from a game saved here, or on the emulator."""
        self._nes.bare_load(self._it, state if len(state) == SIZE else _from_the_emulator(state))

    @contextmanager
    def search_mode(self):
        yield


def _mapper(cartridge: bytes) -> int:
    return cartridge[6] >> 4 | cartridge[7] & 0xF0


def connect(cartridge: bytes) -> BareSession | None:
    """A bare console with this cartridge in it (an iNES file), or None if it can't be had. Load a saved game first."""
    if _mapper(cartridge) not in MAPPERS or (nes := _built()) is None:
        return None
    return BareSession(nes, cartridge)
