"""What the game keeps in its memory about Link and whoever is around him (the PRG0 cartridge).

The console's own memory comes first, then what is on the cartridge ($6000 on): see `_at`.
"""
from __future__ import annotations

from typing import NamedTuple

from .rom import (ARROW, BAIT, BLUE_CANDLE, BLUE_RING, BOMBS, BOOK, BOOMERANG, BOW, BRACELET, COMPASS, FLUTE, HIGH, LADDER,
                  LETTER, MAGIC_BOOMERANG, MAGIC_KEY, MAGIC_SHIELD, MAGIC_SWORD, MAP, RAFT, RED_CANDLE, RED_RING,
                  SILVER_ARROW, SWORD, WAND, WHITE_SWORD, WIDE)

RAM_SIZE = 0x2800

LEVEL, READY, MODE, ROOM = 0x10, 0x11, 0x12, 0xEB       # READY: 0 while it is still being built
X, Y, FACING, STATE = 0x70, 0x84, 0x98, 0xAC           # Link first, then whoever else is there, one after the other
KIND, LOOKS, HIT_POINTS, UNTOUCHABLE = 0x34F, 0x405, 0x485, 0x4F0
OFF_THE_GRID, STUNNED = 0x394, 0x3D
FOES, SWORD_SLOT, BEAM, BOMB_SLOT, TREASURE_SLOT = range(1, 12), 0x0D, 0x0E, 0x10, 0x13
OPEN_DOORS, TREASURE_KIND, ALL_GONE, KILLED = 0xEE, 0xAB, 0x34D, 0x627
SELECTED, BAG, BAG_SIZE = 0x656, 0x657, 0x29
NOTES, TILES = 0x67F, 0x6530                           # what has been done in each room; what the room looks like now

WALKING, UNDER_THE_GROUND, IN_A_CAVE, IN_A_SHORTCUT = 5, 9, 11, 12
DYING, GAME_OVER, TRIFORCE_WON, THE_END = 0x11, 0x08, 0x12, 0x13
PLAYING = {WALKING, UNDER_THE_GROUND, IN_A_CAVE, IN_A_SHORTCUT}
HELD = 0x40                                            # Link's state while somebody is talking to him

# Where in the bag what is, seen from its beginning. Of some there are several kinds in the same place.
IN_THE_BAG = {SWORD: (0, 1), WHITE_SWORD: (0, 2), MAGIC_SWORD: (0, 3), BOMBS: (1, 1), ARROW: (2, 1), SILVER_ARROW: (2, 2),
              BOW: (3, 1), BLUE_CANDLE: (4, 1), RED_CANDLE: (4, 2), FLUTE: (5, 1), BAIT: (6, 1), WAND: (8, 1), RAFT: (9, 1),
              BOOK: (10, 1), BLUE_RING: (11, 1), RED_RING: (11, 2), LADDER: (12, 1), MAGIC_KEY: (13, 1), BRACELET: (14, 1),
              LETTER: (15, 1), BOOMERANG: (0x1D, 1), MAGIC_BOOMERANG: (0x1E, 1), MAGIC_SHIELD: (0x1F, 1)}
RUPEES, KEYS, HEARTS, PART_OF_A_HEART, PIECES, MOST_BOMBS = 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25
COMPASSES, MAPS = 0x10, 0x11
CLOCK = 0x15
PLAYER, QUESTS = 0x16, 0x62D                           # whose game it is, of three; the quest each of them is in

# What has been done in a room.
OPENED, TAKEN, BEEN_THERE = 0x80, 0x10, 0x20
DOORS = {"east": 1, "west": 2, "south": 4, "north": 8}

# Who is who.
ZORA, POLS_VOICE, ARMOS, TRAP, FAIRY = 0x11, 0x16, 0x1E, 0x49, 0x2F
FIRE, FIREBALL, DROPPED = 0x40, 0x55, 0x60
THREE_DODONGOS = 0x31                      # or one, 0x32
DODONGOS, GOHMAS, DIGDOGGERS, GANON, GLEEOKS = {0x31, 0x32}, {0x33, 0x34}, {0x38, 0x39}, 0x3E, range(0x42, 0x46)
GRUMBLE, ZELDA = 0x36, 0x37
BUBBLES = {0x2B, 0x2C, 0x2D}               # one after the other: for a while no sword; gives it back; takes it for good
MONEY_OR_LIFE = 0x51                       # he lets nobody past who doesn't give him this much, or else a heart for good
HIS_PRICE = 50
THE_GUARD = 0x4B                           # of the last dungeon: he opens his doors to whoever has all eight pieces
BLUE_BUBBLE, RED_BUBBLE, SWORDLESS = 0x2C, 0x2D, 0x52E
UNHURT = BUBBLES | {ZORA, TRAP, 0x4A, 0x2E, FAIRY, 0x40, 0x35, GRUMBLE, ZELDA, 0x20, 0x1F, 0x22, 0x46}
SHOTS = range(0x53, 0x60)
DAZED = 0x3D
SWALLOWED, ENOUGH = 0x437, 2                           # bombs that a Dodongo has eaten, and how many he can take
AT_THE_END = 0xF0                                      # Ganon's hit points when he can be seen; fewer: he is dead
A_HEAD, ITS_NECK, HEADS_OFF = 0xA0, 5, 0x511           # what one of a Gleeok's heads takes, and where that is counted
HIT_POINT = 16                                         # they are counted in sixteenths; so many a blow with the first sword


class Foe(NamedTuple):
    slot: int
    kind: int
    x: int
    y: int
    hp: int
    facing: int
    state: int
    looks: int                                         # not 0: a cloud, he isn't there yet or no longer
    hit: int                                           # not 0: he can't be hurt for a while
    dazed: int = 0                                     # a Dodongo beside whom a bomb went off: now the sword does it


class Now(NamedTuple):
    """How the game stands."""
    mode: int
    ready: bool
    level: int
    room: int
    x: int
    y: int
    facing: int
    state: int
    hurt: int                                          # frames until he can be hurt again
    bag: bytes
    in_hand: int
    foes: tuple[Foe, ...]
    treasure: tuple[int, int, int] | None              # what lies there to be taken, and where
    beam: bool                                         # is one from his sword still flying?
    bomb: int                                          # one he has put down, or a fire
    gone: bool                                         # are all creatures dead?
    doors: int                                         # those that stand open
    notes: bytes                                       # what has been done in every room of the level
    tiles: bytes                                       # what the room looks like, column by column
    found: bool = False                                # did his last move bring him anything?
    quest: int = 1                                     # the second one begins when he has rescued Zelda
    swordless: bool = False                            # has a red bubble got him? It lasts until a blue one or a fairy does

    @property
    def playing(self) -> bool:
        return self.ready and self.mode in PLAYING and self.state & 0xC0 != HELD

    @property
    def dead(self) -> bool:
        return self.mode in (DYING, GAME_OVER)

    @property
    def spot(self) -> tuple[int, int]:
        """The column he is in and the row his feet are in, in tiles."""
        return (self.x + 3) // 8, (self.y - 53 + 3) // 8

    @property
    def health(self) -> int:
        """In 256ths of a heart."""
        return (self.bag[HEARTS] & 15) * 256 + self.bag[PART_OF_A_HEART]

    @property
    def most_health(self) -> int:
        return (self.bag[HEARTS] >> 4) * 256 + 255

    @property
    def rupees(self) -> int:
        return self.bag[RUPEES]

    @property
    def keys(self) -> int:
        return self.bag[KEYS]

    @property
    def bombs(self) -> int:
        return self.bag[1]

    @property
    def sword(self) -> int:
        """How hard he hits: 0, 1, 2 or 4 hit points."""
        return (0, 1, 2, 4)[self.bag[0]]

    def has(self, what: int) -> bool:
        if what in (COMPASS, MAP):
            bits = self.bag[(COMPASSES if what == COMPASS else MAPS) + 2 * (self.level == 9)]
            return bool(bits >> (self.level - 1) % 8 & 1)
        at, least = IN_THE_BAG[what]
        return self.bag[at] >= least

    def piece(self, level: int) -> bool:
        """Has he got what is at the end of this dungeon?"""
        return bool(self.bag[PIECES] >> (level - 1) & 1)

    def tile(self, column: int, row: int) -> int:
        return self.tiles[HIGH * column + row]


def _at(address: int) -> int:
    """Where in what the console shows of its memory this is."""
    return address if address < 0x800 else address - 0x6000 + 0x800


def _as_it_counts(foe: Foe, ram: bytes) -> Foe:
    """Some take more than their hit points say. What a Dodongo can take is bombs, what a Gleeok has is heads."""
    if foe.kind in DODONGOS:
        return foe._replace(hp=ENOUGH - ram[SWALLOWED + foe.slot], dazed=ram[DAZED + foe.slot])
    if foe.kind in GLEEOKS:
        heads = foe.kind - GLEEOKS.start + 1 - ram[HEADS_OFF].bit_count()
        return foe._replace(x=ram[X + ITS_NECK], y=ram[Y + ITS_NECK], hit=ram[UNTOUCHABLE + ITS_NECK],
                            hp=heads and ram[HIT_POINTS + ITS_NECK] + A_HEAD * (heads - 1))
    if foe.kind == GANON and foe.state and foe.hp < AT_THE_END:
        return foe._replace(hp=0)
    return foe


def quest_of(ram: bytes) -> int:
    return 2 if ram[QUESTS + ram[PLAYER] % 3] else 1


def read(ram: bytes) -> Now:
    level = ram[LEVEL]
    notes = NOTES + (0 if not level else 0x80 if level < 7 else 0x100)
    foes = tuple(Foe(i, kind, ram[X + i], ram[Y + i], ram[HIT_POINTS + i], ram[FACING + i], ram[STATE + i], ram[LOOKS + i],
                     ram[UNTOUCHABLE + i]) for i in FOES if (kind := ram[KIND + i]))
    foes = tuple(_as_it_counts(foe, ram) for foe in foes)
    lies = ram[STATE + TREASURE_SLOT]
    return Now(ram[MODE], bool(ram[READY]), level, ram[ROOM], ram[X], ram[Y], ram[FACING], ram[STATE], ram[UNTOUCHABLE],
               ram[BAG:BAG + BAG_SIZE], ram[SELECTED], foes,
               None if lies == 0xFF else (ram[TREASURE_KIND], ram[X + TREASURE_SLOT], ram[Y + TREASURE_SLOT]),
               bool(ram[STATE + BEAM]), ram[STATE + BOMB_SLOT] or ram[STATE + BOMB_SLOT + 1], bool(ram[ALL_GONE]),
               ram[OPEN_DOORS], ram[notes:notes + 0x80], ram[_at(TILES):_at(TILES) + WIDE * HIGH],
               quest=quest_of(ram), swordless=bool(ram[SWORDLESS]))
