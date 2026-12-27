"""What the Phantasy Star II cartridge itself knows: items, shops, maps, doors, chests, encounters.

Read from the user's own ROM when Billy plays (nothing from the game is stored in the repo). Every table
was found by experiment and by reading the code that uses it:

  items      $12D68  16 bytes: name(10) price(2) kind who-can-use attack defence
  techniques $13568   8 bytes: name(5) cost kind power
  learning   $1150E  32 bytes per character: its field techniques, then its battle ones, in the order it learns them
  enemies    $1779E  10-byte names
  maps       $27C0A  20 bytes: tileset, size (256px units), layer pointers, collision flags, events, ...
  objects    $00C34  per map: people, chests and other things, 6 bytes each (kind and id, x, y)
  sizes      $07278  how much room things take, 4 bytes; $00682 the code of each kind, which picks one of them
  chests     $0E8C2  a word per chest: money, or $8000 + item
  shops      $1160E  6 item ids per shop
  way out    $28546  per map (from map 4): where you land when you walk out of it
  scooter    $29E16  collision flags for whoever rides the Jet Scooter over the world map
  dive       $09CDC  the code that takes him under water off the scooter: map, y and x are written into it
  encounters $23C3A  which enemies live where; $2372A which enemies a formation is made of

The collision byte of a block holds two bits for each of its four 16px cells: solid (low half) and "something
happens here" (high half). A cell that is BOTH works when you push into it: a door, or the way out of a
dungeon. A cell that only has the second works when you stand on it: a chute, a pit, a shocking floor or the
edge of a town, depending on the block.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from pathlib import Path

ROM_PATH = (Path(__file__).resolve().parents[3] / "emulator" / "integrations"
            / "PhantasyStarII-Genesis-v0" / "rom.md")

ITEMS, TECHS, ENEMIES, TOWNS = 0x12D68, 0x13568, 0x1779E, 0x10FAE
MAPS, OBJECTS, CHESTS, SHOPS, WAY_OUT = 0x27C0A, 0xC34, 0xE8C2, 0x1160E, 0x28546
PITS, LEARNING, SIZES, KINDS, SCOOTER, DIVE = 0x718A, 0x1150E, 0x7278, 0x682, 0x29E16, 0x9CDC
MAP_COUNT, ITEM_COUNT, TECH_COUNT, ENEMY_COUNT = 101, 126, 57, 134

ROLF, NEI, RUDO, AMY, HUGH, ANNA, KAIN, SHIR = range(8)
NEIFIRST = 37                   # the thing (see `Thing.id`) whose end is also Nei's
GAILA = 47                      # the computer on the satellite: after that there is a spaceship
LUTZ, DARK_FORCE, MOTHER_BRAIN = 52, 53, 55     # who sends him to Noah, the last place of all, and who waits there
LUTZ_HALL, NOAH = 0x11, (0x63, 0x64)
CHARACTERS = ("Rolf", "Nei", "Rudo", "Amy", "Hugh", "Anna", "Kain", "Shir")

# What a door's event opens (its kind byte).
WARP, HOUSE, DATA_MEMORY, CLONE_LAB, HOSPITAL, WEAPONS, ARMOUR, TOOLS, TOWER = range(9)
TELEPORT, SPACEPORT = 0x0F, 0x0B
EVERY_TOWN_HAS = (*range(9), TELEPORT)                       # any other kind of door is somebody in the story
SHOP_KINDS = (WEAPONS, ARMOUR, TOOLS)

# Object kinds that matter to a traveller.
CHESTS_ON_MAPS = (0x39, 0x3A)
DOORS = (0x3B, 0x3C)                                         # shut until something opens them
FURNITURE = (0x37, 0x38)                                     # computers, tables: they are always there
PEOPLE = {*range(0x14, 0x22), 0x2E, 0x30, 0x33}                # townspeople, the Espers, their guards, Lutz
WHITE_WATER = 0x0F                                           # the id of the spot in the sea where he can dive

OVERWORLD, DEZOLIS, CONTROL_TOWER = 0, 3, 0x3E               # Mota and Dezo from above; a tower on Mota
AFLOAT = -1                                                  # the same map from the seat of the Jet Scooter
OUTDOORS = (OVERWORLD, AFLOAT, DEZOLIS)
TEMPLE_DOOR = 0x63                                           # the block that shows up on Dezo for whoever has the Prism

# Tilesets (the low nibble of a map's first byte).
TOWN, DEZO, DUNGEON, DEZO_DUNGEON = 2, 3, 5, 6
_EXIT_BLOCKS = {0x53, 0x72}                                  # the edge of a town
_SHOCK_BLOCKS = {DUNGEON: {0x1A, 0x46, 0x77, 0x78}, DEZO: {0x63}}
_PIT_BLOCKS = {DUNGEON: {0x3A}, DEZO_DUNGEON: {0x04}}

Cell = tuple[int, int]                 # (x, y) in 16px cells
Spot = tuple[int, int, int]            # (map, x, y)

# The Dezolis crevice drops you to the floor below, at one place per half of the map (top, bottom).
_CREVICE = {0x15: ((0x14, 6, 12), (0x14, 6, 12)), 0x16: ((0x15, 52, 10), (0x15, 44, 34))}


def text(raw: bytes) -> str:
    """The game's own lettering, for names: 0 = space, $0B-$24 = A-Z, $01-$0A = digits, $C4 = end."""
    out = []
    for c in raw:
        if c == 0xC4:
            break
        out.append(" " if c == 0 else chr(ord("A") + c - 0x0B) if 0x0B <= c <= 0x24
                   else str(c - 1) if 1 <= c <= 10 else "?")
    return "".join(out).strip()


@dataclass(frozen=True)
class Item:
    id: int
    name: str
    price: int
    slot: int          # 0 not worn, 1 head, 2 one hand, 3 both hands, 4 body, 5 legs
    users: int         # bit n = CHARACTERS[n] can wear it
    attack: int
    defence: int

    def fits(self, who: int) -> bool:
        return bool(self.slot) and bool(self.users >> who & 1)


@dataclass(frozen=True)
class Technique:
    id: int
    name: str
    cost: int
    power: int                        # points of damage or healing; 255 is all there is
    kind: int = 0                     # for whom it is: see below

    @property
    def hits(self) -> bool:
        return bool(self.kind & 0x80 and self.power)

    @property
    def heals(self) -> bool:
        return bool(self.kind & 0x08 and self.power)

    @property
    def for_everyone(self) -> bool:
        return self.kind & 0x07 == 4

    @property
    def protects(self) -> bool:
        """It makes everyone harder to hit or to hurt, for the rest of the battle."""
        return self.kind == 0x14


@dataclass(frozen=True)
class Event:
    """Something that happens on a cell: a way to another map (kind WARP), or a building."""
    x: int
    y: int
    kind: int
    args: tuple[int, int, int]

    @property
    def to(self) -> Spot:
        """Where a WARP leads."""
        m, y, x = self.args
        return m, x, y

    @property
    def shop(self) -> int | None:
        """Which shop list a shop door opens."""
        return self.args[2] if self.kind in SHOP_KINDS else None

    @property
    def rate(self) -> int:
        """What a hospital charges for each person it treats."""
        return self.args[1] if self.kind == HOSPITAL else 0


@dataclass(frozen=True)
class Thing:
    """An object standing on a map: a person, a chest, a story object. Its place is to the pixel: most stand in the
    middle of a cell, some between two."""
    kind: int
    id: int
    px: int
    py: int

    @property
    def x(self) -> int:
        return self.px >> 4

    @property
    def y(self) -> int:
        return self.py >> 4

    @property
    def is_chest(self) -> bool:
        return self.kind in CHESTS_ON_MAPS and self.id >= 0x200

    @property
    def chest(self) -> int:
        """Its number in the chest table, which is also its place in the opened-chests list."""
        return self.id & 0xFF

    @property
    def walks(self) -> bool:
        return self.kind in PEOPLE

    @property
    def is_door(self) -> bool:
        """Is there no getting past it until it has been dealt with?"""
        return self.kind in DOORS or self.id in (DARK_FORCE, MOTHER_BRAIN)


@dataclass(frozen=True)
class Treasure:
    chest: int
    item: int = 0
    money: int = 0


@dataclass
class GameMap:
    id: int
    tileset: int
    width: int                       # in 16px cells
    height: int
    blocks: bytes                    # the layer that holds the collision data, one byte per 32px block
    flags: bytes                     # collision flags per block value
    edges_wrap: bool
    events: list[Event]
    things: list[Thing]
    way_out: Spot | None             # where walking out of it puts you
    enemies: tuple[int, int]         # encounter group before and after the story turns
    outside_blocks: bytes = b""      # towns keep their edge markers on the other layer
    _pit: tuple[int, int, int] = (-1, 0, 0)
    chests: list[Thing] = field(default_factory=list)

    def block(self, x: int, y: int) -> int:
        return self.blocks[(y // 2) * (self.width // 2) + x // 2]

    def _flag(self, x: int, y: int) -> int:
        return self.flags[self.block(x, y)] >> ((y % 2) * 2 + x % 2)

    def inside(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def solid(self, x: int, y: int) -> bool:
        return not self.inside(x, y) or bool(self._flag(x, y) & 1)

    def special(self, x: int, y: int) -> bool:
        return self.inside(x, y) and bool(self._flag(x, y) & 16)

    def door(self, x: int, y: int) -> bool:
        """A cell that takes you somewhere when you push into it."""
        return self.solid(x, y) and self.special(x, y)

    def event_at(self, x: int, y: int) -> Event | None:
        """The event of a door cell. The table is loose: an entry covers the two cells left and above it."""
        for e in self.events:
            if x <= e.x <= x + 2 and y <= e.y <= y + 2:
                return e
        if self.id >= 0x10 and self.way_out:
            m, wx, wy = self.way_out
            return Event(x, y, WARP, (m, wy, wx))
        return None

    def shocks(self, x: int, y: int) -> bool:
        """Floor that hurts everyone who walks on it."""
        return (self.special(x, y) and not self.solid(x, y)
                and self.block(x, y) in _SHOCK_BLOCKS.get(self.tileset, ()))

    def carries_to(self, x: int, y: int) -> Spot | None:
        """Where standing here takes you: along a chute, down a pit, or out of a town over its edge."""
        if not self.inside(x, y) or self.solid(x, y):
            return None
        if self.tileset == TOWN:
            if self.outside_blocks and self.way_out:
                b = self.outside_blocks[(y // 2) * (self.width // 2) + x // 2]
                if b in _EXIT_BLOCKS:
                    return self.way_out
            return None
        if not self.special(x, y) or self.shocks(x, y):
            return None
        if below := self.below(x, y):
            return below
        block = self.block(x, y)
        if self.tileset == DEZO and 0x50 <= block <= 0x62 and self.id in _CREVICE:
            low, high = _CREVICE[self.id]
            return high if y >= 16 else low
        event = self.event_at(x, y)
        return event.to if event and event.kind == WARP else None

    def below(self, x: int, y: int) -> Spot | None:
        """Where a pit drops you, if this is one."""
        if self.solid(x, y) or not self.special(x, y) or self.block(x, y) not in _PIT_BLOCKS.get(self.tileset, ()):
            return None
        dm, dy, dx = self._pit
        return self.id + dm, x + 2 * dx, y + 2 * dy

    def buildings(self, kind: int) -> list[Event]:
        return [e for e in self.events if e.kind == kind]


def _s8(v: int) -> int:
    return v - 256 if v > 127 else v


def _s16(v: int) -> int:
    return v - 65536 if v > 32767 else v


class Rom:
    """The cartridge, decoded. `Rom.load()` reads the user's copy; tests build one from bytes."""

    def __init__(self, data: bytes) -> None:
        self.data = data

    @staticmethod
    @lru_cache(maxsize=1)
    def load(path: str | Path = ROM_PATH) -> "Rom":
        return Rom(Path(path).read_bytes())

    @staticmethod
    def available(path: str | Path = ROM_PATH) -> bool:
        return Path(path).exists()

    def word(self, a: int) -> int:
        return self.data[a] << 8 | self.data[a + 1]

    def pointer(self, a: int) -> int:
        """A map table pointer: its top byte is used for something else."""
        return self.data[a + 1] << 16 | self.data[a + 2] << 8 | self.data[a + 3]

    # --- things you own, fight with and fight -------------------------------------------------
    @cached_property
    def items(self) -> list[Item]:
        d = self.data
        out = []
        for i in range(ITEM_COUNT):
            a = ITEMS + 16 * i
            out.append(Item(i, text(d[a:a + 10]), self.word(a + 10), d[a + 12] & 7, d[a + 13],
                            d[a + 14], d[a + 15]))
        return out

    @cached_property
    def techniques(self) -> list[Technique]:
        d = self.data
        return [Technique(i, text(d[a:a + 5]), d[a + 5], d[a + 7], d[a + 6])
                for i in range(TECH_COUNT) for a in (TECHS + 8 * i,)]

    def field_techniques(self, who: int) -> list[int]:
        """What a character can learn that works outside a battle, in the order it learns it."""
        a = LEARNING + 32 * who
        return [t & 0x3F for t in self.data[a:a + 16] if t]

    def battle_techniques(self, who: int) -> list[int]:
        a = LEARNING + 32 * who + 16
        return [t & 0x3F for t in self.data[a:a + 16] if t]

    @cached_property
    def enemies(self) -> list[str]:
        d = self.data
        return [text(d[ENEMIES + 10 * i:ENEMIES + 10 * i + 10]) for i in range(ENEMY_COUNT)]

    @cached_property
    def towns(self) -> list[str]:
        d = self.data
        return [text(d[TOWNS + 5 * i:TOWNS + 5 * i + 5]).title() for i in range(10)]

    def shop(self, index: int) -> list[int]:
        a = SHOPS + 6 * index
        return [i for i in self.data[a:a + 6] if i]

    def treasure(self, chest: int) -> Treasure:
        v = self.word(CHESTS + 2 * chest)
        return Treasure(chest, item=v & 0xFF) if v & 0x8000 else Treasure(chest, money=v)

    # --- the world ----------------------------------------------------------------------------
    @lru_cache(maxsize=None)
    def size(self, kind: int) -> int:
        """Which of the game's sizes a kind of object has (0: it is in nobody's way). Its code sets it."""
        starts = [a + 2 + _s16(self.word(a + 2)) for a in (KINDS + 4 * i for i in range(69))]
        start = starts[kind - 1]
        end = min((a for a in starts if a > start), default=start)
        at = start
        while (at := self.data.find(b"\x31\x7c", at, end)) >= 0:                 # move.w #size,$2C(a0)
            if self.word(at + 4) == 0x2C:
                return self.word(at + 2)
            at += 2
        return 0

    @lru_cache(maxsize=None)
    def cells(self, size: int, x: int, y: int) -> tuple[Cell, ...]:
        """The cells something of a size takes up when its middle is at pixel (x, y)."""
        if not size:
            return ()
        left, width, top, height = self.data[SIZES + 4 * size:SIZES + 4 * size + 4]
        left, top = x + _s8(left), y + _s8(top)
        return tuple((cx, cy) for cy in range(top >> 4, (top + height >> 4) + 1)
                     for cx in range(left >> 4, (left + width >> 4) + 1))

    @cached_property
    def sea_bed(self) -> Spot:
        """Where he comes out under water when he dives."""
        return self.word(DIVE + 2), self.word(DIVE + 14) >> 4, self.word(DIVE + 8) >> 4

    @lru_cache(maxsize=None)
    def map(self, m: int) -> GameMap:
        if m == AFLOAT:
            return replace(self.map(OVERWORLD), id=AFLOAT, flags=self.data[SCOOTER:SCOOTER + 256], chests=[])
        d, a = self.data, MAPS + 20 * m
        w, h = (d[a + 1] & 15) * 8, (d[a + 1] >> 4) * 8            # in 32px blocks
        layout = d[a + 10]
        layers = [self._unpack(self.pointer(a + o), w * h) for o in (2, 6)]
        flags_at = self.pointer(a + 10)
        on_back_layer = bool(layout & 0x70)
        tileset = d[a] & 15
        events, p = [], self.pointer(a + 14)
        while d[p] != 0xFF:
            y, x, kind, b0, b1, b2 = d[p:p + 6]
            if (kind, b0) == (HOUSE, CONTROL_TOWER):
                kind = WARP                                  # an ordinary door, once the story has opened it
            events.append(Event(x, y, kind, (b0, b1, b2)))
            p += 6
        out = None
        if m >= 4 and m not in NOAH:                                 # nobody walks out of there
            q = WAY_OUT + 3 * (m - 4)
            out = (d[q], d[q + 2], d[q + 1])
        pit = PITS + 3 * max(0, m - 0x4E)
        things = self._things(m)
        blocks = bytearray(layers[0 if on_back_layer else 1])
        if m == DEZOLIS:
            for e in events:                                     # where there is a door and nothing to be seen of it
                at = e.y // 2 * w + e.x // 2
                blocks[at] = blocks[at] or TEMPLE_DOOR
        return GameMap(
            id=m, tileset=tileset, width=w * 2, height=h * 2,
            blocks=bytes(blocks), flags=d[flags_at:flags_at + 256],
            edges_wrap=not layout & 15, events=events, things=things, way_out=out,
            enemies=(d[a + 2], d[a + 6]), outside_blocks=layers[0] if tileset == TOWN else b"",
            _pit=(_s8(d[pit]), _s8(d[pit + 1]), _s8(d[pit + 2])),
            chests=[t for t in things if t.is_chest])

    def _things(self, m: int) -> list[Thing]:
        p = OBJECTS + self.word(OBJECTS + 2 * m)
        out = []
        while self.word(p) and len(out) < 32:
            v = self.word(p)
            out.append(Thing((v >> 10 & 0x3F) + 0x14, v & 0x3FF, self.word(p + 2), self.word(p + 4)))
            p += 6
        # Two are not on the list. The code at $0C0E puts a chest there until what is in it has been beaten, and
        # Mother Brain speaks to whoever sets foot on the last two cells of her aisle.
        for floor, boss, y in zip(NOAH, (DARK_FORCE, MOTHER_BRAIN), (13, 33)):
            if m == floor:
                out.append(Thing(CHESTS_ON_MAPS[0], boss, 0x210, 16 * y + 8))
        return out

    def _unpack(self, a: int, size: int) -> bytes:
        """The map packing: for every 32 blocks, the common values with a bit mask each, then the rest."""
        d, out = self.data, bytearray()
        while len(out) < size:
            common = d[a]
            a += 1
            row: list[int | None] = [None] * 32
            for _ in range(common):
                value, mask = d[a], int.from_bytes(d[a + 1:a + 5], "big")
                a += 5
                for i in range(32):
                    if mask >> (31 - i) & 1:
                        row[i] = value
            for i in range(32):
                if row[i] is None:
                    row[i] = d[a]
                    a += 1
            out += bytes(row)              # type: ignore[arg-type]
        return bytes(out[:size])
