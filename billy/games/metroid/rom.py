"""What the cartridge itself says about Zebes: the map, what every room is built of, and where everything is.

The game draws its rooms from a few tables, so the user's own cartridge is the best map there is. Addresses are the
console's, inside one of the cartridge's banks of 16 KB:

  world map     bank 0 $A53E   32 rows of 32 rooms: a room number each, $FF where there is none
  per area      its bank $9598 four pointers: where special things are, the rooms, the structures, the blocks
  a room        a palette, then [place, structure, palette] ... $FD, then doors, elevators and enemies ... $FF
  a structure   rows of blocks: [how far in and how many, block ...] ... $FF
  a block       four tiles of 8x8: upper left, upper right, lower left, lower right
  per area      $962B how many hits each kind of enemy takes, $968B what else there is to them
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache, cached_property
from pathlib import Path
from typing import NamedTuple

from ... import config

ROM_FILE = config.ROMS_DIR / "Metroid (USA).nes"
HEADER, BANK_SIZE, SIZE = 16, 0x4000, 0x20000
WORLD_MAP, POINTERS, TOUGHNESS, NATURE = 0xA53E, 0x9598, 0x962B, 0x968B
NOWHERE, END, END_OF_BLOCKS, SKIP = 0xFF, 0xFF, 0xFD, 0xFE

WORLD = 32                                 # rooms across, and rooms down
WIDE, HIGH = 32, 30                        # a room in tiles
TILE = 8                                   # pixels

BRINSTAR, NORFAIR, KRAID, TOURIAN, RIDLEY = "Brinstar", "Norfair", "Kraid's hideout", "Tourian", "Ridley's hideout"
AREAS = BRINSTAR, NORFAIR, KRAID, TOURIAN, RIDLEY             # in the order the game counts them
BANKS = {BRINSTAR: 1, NORFAIR: 2, TOURIAN: 3, KRAID: 4, RIDLEY: 5}

BOMB, HIGH_JUMP, LONG_BEAM, SCREW_ATTACK, MORPH_BALL, VARIA, WAVE_BEAM, ICE_BEAM, ENERGY_TANK, MISSILES = (
    "Bomb", "High Jump Boots", "Long Beam", "Screw Attack", "Morphing Ball", "Varia", "Wave Beam", "Ice Beam",
    "Energy Tank", "Missile Tank")
POWER_UPS = (BOMB, HIGH_JUMP, LONG_BEAM, SCREW_ATTACK, MORPH_BALL, VARIA, WAVE_BEAM, ICE_BEAM, ENERGY_TANK, MISSILES)

# How many bytes each kind of entry takes, in a room and in the list of special things.
IN_A_ROOM = {1: 3, 2: 2, 4: 2, 6: 1, 7: 3}
SPECIAL = {1: 3, 2: 3, 3: 1, 4: 2, 5: 2, 6: 1, 7: 1, 8: 1, 9: 2, 10: 1}
FOE, DOOR, LIFT, PIPE = 1, 2, 4, 7         # kinds of entry in a room; out of a pipe come more and more of the same foe
WAY_UP = 0x80                              # about a lift: it goes up, not down
KIND, THE_BOSS = 0x3F, 0x40                # what kind of foe, and: is it the one that the area is named after?
STATUES = 6                                # ... and the two that block the way to Tourian
POWER_UP, ELEVATOR, THE_BRAIN, BARRIER, LONE_DOOR = 2, 4, 6, 7, 9          # ... and in the list of special things

LEFT, RIGHT = "left", "right"
RED, BLUE, STRONG = 0, 1, 2                # doors: five missiles, any shot, ten missiles

AIR = 0xA0                                 # tiles from here on don't stop anybody
UNBREAKABLE = 0x98                         # from here on and up to AIR no shot breaks them

Room = tuple[int, int]                     # across and down on the world map
Tile = tuple[int, int]                     # across and down in tiles, from the corner of the world map


class Thing(NamedTuple):
    """A power-up, and where it lies."""
    what: str
    area: str
    room: Room
    at: Tile                               # its upper left corner; it is two tiles wide and high


class Elevator(NamedTuple):
    area: str
    room: Room
    kind: int                              # which one: the lower four bits; the highest one: it goes up


@dataclass(frozen=True)
class Area:
    """One of the five parts of the planet: its own bank, with rooms built from its own blocks."""
    name: str
    bank: bytes

    def byte(self, address: int) -> int:
        return self.bank[address - 0x8000]

    def word(self, address: int) -> int:
        return self.byte(address) | self.byte(address + 1) << 8

    @cached_property
    def _tables(self) -> tuple[int, int, int, int]:
        return tuple(self.word(POINTERS + 2 * i) for i in range(4))

    @property
    def breakable(self) -> int:
        """Shots and bombs break tiles from this one up to UNBREAKABLE."""
        return 0x80 if self.name == BRINSTAR else 0x70

    @property
    def rooms(self) -> int:
        """How many there are."""
        _, rooms, structures, _ = self._tables
        return (structures - rooms) // 2

    @cache
    def _read(self, room: int) -> tuple[list[tuple[int, int, int]], list[tuple[int, ...]]]:
        """What it is built of, (down, across, structure) in blocks, and what is in it."""
        at, blocks, things = self.word(self._tables[1] + 2 * room) + 1, [], []
        while (b := self.byte(at)) not in (END, END_OF_BLOCKS):
            if b == SKIP:
                at += 1
                continue
            blocks.append((b >> 4, b & 15, self.byte(at + 1)))
            at += 3
        if b == END_OF_BLOCKS:
            at += 1
            while (b := self.byte(at)) != END:
                size = IN_A_ROOM[b & 15]
                things.append(tuple(self.byte(at + i) for i in range(size)))
                at += size
        return blocks, things

    @cache
    def tiles(self, room: int) -> tuple[tuple[int, ...], ...]:
        """The room as the game draws it: rows of tile numbers."""
        drawn = [[NOWHERE] * WIDE for _ in range(HIGH)]
        _, _, structures, blocks = self._tables
        for down, across, structure in self._read(room)[0]:
            at = self.word(structures + 2 * structure)
            while (b := self.byte(at)) != END:
                count = b & 15 or 16
                for i in range(count):
                    block, x = blocks + 4 * self.byte(at + 1 + i), 2 * (across + (b >> 4) + i)
                    for n in range(4):
                        y, col = 2 * down + n // 2, x + n % 2
                        if y < HIGH and col < WIDE:
                            drawn[y][col] = self.byte(block + n)
                at, down = at + 1 + count, down + 1
        return tuple(map(tuple, drawn))

    @cache
    def doors(self, room: int, where: Room | None = None) -> dict[str, int]:
        """The sides it has doors on, and what each takes to open. Some doors are only there in one place on the map."""
        found = [t[1] for t in self._read(room)[1] if t[0] & 15 == DOOR]
        return {RIGHT if door >> 4 == 0xA else LEFT: door & 15 for door in [*found, *self._lone_doors.get(where, ())]}

    @cached_property
    def _lone_doors(self) -> dict[Room, list[int]]:
        found: dict[Room, list[int]] = {}
        for where, entry in self.special():
            if entry[0] & 15 == LONE_DOOR:
                found.setdefault(where, []).append(entry[1])
        return found

    @cached_property
    def statues(self) -> int | None:
        """The number of the room with the two statues in it."""
        return next((n for n in range(self.rooms) if any(t[0] & 15 == STATUES for t in self._read(n)[1])), None)

    @cache
    def foes(self, room: int, out_of: int = FOE) -> tuple[tuple[int, int, int], ...]:
        """Who is in it at first: what kind, and at which tile. Or who comes out of the pipes in it, and where."""
        return tuple((t[1] & KIND, 2 * (t[2] & 15), 2 * (t[2] >> 4)) for t in self._read(room)[1] if t[0] & 15 == out_of)

    @cached_property
    def lair(self) -> int | None:
        """The number of the room with the area's boss in it."""
        return next((n for n in range(self.rooms) if any(
            t[0] & 15 == FOE and t[1] & THE_BOSS for t in self._read(n)[1])), None)

    def hits(self, kind: int) -> int:
        """How many shots this kind of enemy takes. 255: it can't be shot."""
        return self.byte(TOUGHNESS + kind)

    def gives_much(self, kind: int) -> bool:
        """Does this kind of enemy leave a lot of energy behind, now and then?"""
        return bool(self.byte(NATURE + kind) & 1)

    def special(self) -> list[tuple[Room, tuple[int, ...]]]:
        """What is only in one room of the map and not in every room with the same number."""
        found, row = [], self._tables[0]
        while row != 0xFFFF:
            down, following, at = self.byte(row), self.word(row + 1), row + 3
            while True:
                across, skip, entry = self.byte(at), self.byte(at + 1), at + 2
                while (size := SPECIAL.get(self.byte(entry) & 15)) and self.byte(entry):
                    found.append(((across, down), tuple(self.byte(entry + i) for i in range(size))))
                    entry += size
                if skip == END:
                    break
                at += skip
            row = following
        return found


class Rom:
    def __init__(self, data: bytes) -> None:
        if len(data) != HEADER + SIZE:
            raise ValueError("that isn't a Metroid cartridge")
        self.data = data
        banks = [data[HEADER + i * BANK_SIZE:HEADER + (i + 1) * BANK_SIZE] for i in range(8)]
        start = WORLD_MAP - 0x8000
        self.world = tuple(tuple(banks[0][start + WORLD * y:start + WORLD * (y + 1)]) for y in range(WORLD))
        self.areas = {name: Area(name, banks[bank]) for name, bank in BANKS.items()}

    @classmethod
    @cache
    def load(cls, path: Path = ROM_FILE) -> Rom:
        if not Path(path).exists():
            raise FileNotFoundError(f"Billy needs your Metroid cartridge at {path}")
        return cls(Path(path).read_bytes())

    @cached_property
    def things(self) -> tuple[Thing, ...]:
        """Every power-up on the planet."""
        return tuple(Thing(POWER_UPS[entry[1]], area.name, room, (WIDE * room[0] + 2 * (entry[2] & 15),
                                                                 HIGH * room[1] + 2 * (entry[2] >> 4)))
                     for area in self.areas.values() for room, entry in area.special() if entry[0] & 15 == POWER_UP
                     and entry[1] < len(POWER_UPS))

    @cached_property
    def brain(self) -> Room:
        """Where Mother Brain is."""
        return next(room for room, entry in self.areas[TOURIAN].special() if entry[0] & 15 == THE_BRAIN)

    @cached_property
    def barriers(self) -> tuple[Room, ...]:
        """The rooms with something in the way to her, from the first one on, one for every barrier."""
        return tuple(room for _, room in sorted((entry[0] >> 4, room) for room, entry in self.areas[TOURIAN].special()
                                                if entry[0] & 15 == BARRIER))

    @cached_property
    def elevators(self) -> tuple[Elevator, ...]:
        return tuple(Elevator(area.name, room, entry[1]) for area in self.areas.values()
                     for room, entry in area.special() if entry[0] & 15 == ELEVATOR)
