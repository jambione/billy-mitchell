"""The live state of a Phantasy Star II game, read from work RAM.

The emulator hands out the 68000's memory with the two bytes of every word swapped. `byte`, `word` and `long`
take the game's own addresses ($FF0000 + a) and undo that; nothing else in Billy should index the RAM directly.

Where things are (found by experiment, confirmed in the game's code):
  $C000 + $40*n   character n: status, HP, max HP, TP, max TP, level, EXP (long), then nine stats;
                  +$20 worn: head, right hand, left hand, body, legs; +$25 and +$26 how many battle and field
                  techniques are known (low 5 bits); +$27 how many items; +$28 the items themselves (bit 7 = worn)
  $C200 + $40*n   enemy n in a battle: HP at +2, max HP at +4
  $C600 / $C608   party size - 1 / who is in it, in marching order; $C606 the newest character to have joined
  $C620 money (long); $C640 map; $C642 y, $C644 x (pixels) kept while he's off the map
  $C652           riding the Jet Scooter; $C654 y, $C656 x (pixels) where it was left; $C716: there is one
  $C700 + map     visited; $C710.. story flags
  $C710 + n       done with thing n of a map: a door opened, a body searched (see `Thing.id`)
  $C780 + n       chest n: bit 7 = locked, any other bit = opened
  $CC10 + $10*n   what character n does each round of a battle until told otherwise: 0 attack, 1 technique,
                  2 item, 3 defend (Nei and Amy start out defending!), and in the next word which one
  $CD00 the message being shown or waiting to be read
  $DE04 windows open; $DE10 window work pending; $DE50 cursor row, last row; $DE54 the window asking;
                  $DE58 how far into a scene or a menu we are
  $E400           the hero's sprite: x at +$0A, y at +$0E, in pixels; a cell is 16 of them, its middle at +8
                  (on the scooter, which is two cells wide and high, it is where those four meet)
  $D012           the sound player is off (while the game is paused; $F63A: it is)
  $F600           what the game is doing: $0C walking about, $10 in a building or a scene, $14 a battle, $08 the ending,
                  and before that the title
  $F62A           which screen update runs: $24 while the picture fades (the pad is dead until it's over)
  $F734           non-zero while a map is being loaded
"""
from __future__ import annotations

from dataclasses import dataclass

from .rom import AFLOAT, OVERWORLD, Cell

ENDING, WALKING, INDOORS, BATTLE = 0x08, 0x0C, 0x10, 0x14
ATTACK, TECHNIQUE, USE_ITEM, DEFEND = range(4)          # standing orders in a battle


def byte(ram: bytes, a: int) -> int:
    return ram[(a & 0xFFFF) ^ 1]


def word(ram: bytes, a: int) -> int:
    a &= 0xFFFF
    return ram[a] | ram[a + 1] << 8


def long(ram: bytes, a: int) -> int:
    return word(ram, a) << 16 | word(ram, a + 2)


@dataclass(frozen=True)
class Member:
    who: int
    hp: int
    max_hp: int
    tp: int
    max_tp: int
    level: int
    exp: int
    attack: int
    defence: int
    status: int
    order: int                        # what this one does in a battle until told otherwise ...
    using: int                        # ... and with which technique or item
    worn: tuple[int, ...]             # head, right hand, left hand, body, legs
    items: tuple[int, ...]            # everything carried, worn things included
    worn_flags: tuple[bool, ...]      # which of `items` are worn
    battle_skills: int = 0            # how many of its techniques it knows (see `Rom.battle_techniques`)
    field_skills: int = 0             # and of those that work outside a battle (see `Rom.field_techniques`)
    plays_piano: bool = False         # the one technique nobody learns by getting stronger; it counts as a field one

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def poisoned(self) -> bool:
        """Nothing but a night in a hospital heals whoever is, until they are cured."""
        return bool(self.status & 0x8000)

    @property
    def spare(self) -> list[int]:
        """What is carried and not worn."""
        return [i for i, w in zip(self.items, self.worn_flags) if not w]

    @property
    def free_slots(self) -> int:
        return 16 - len(self.items)


@dataclass(frozen=True)
class Foe:
    hp: int
    max_hp: int


@dataclass(frozen=True)
class Now:
    mode: int
    map: int                          # AFLOAT while he rides the Jet Scooter
    x: int                            # in 16px cells
    y: int
    on_map: bool                      # his sprite is on the map (not in a battle, a building or a fade)
    aligned: bool                     # standing on a cell, not between two
    loading: bool
    fading: bool
    money: int
    party: tuple[Member, ...]
    newest: int                       # the last character to have joined (index)
    scooter: Cell | None              # where the Jet Scooter waits for him, if there is one
    windows: int
    pending: bool                     # a window is still being put up or taken down
    window: int                       # id of the window asking for a choice, 0 if none is
    cursor: int
    last: int
    stage: int                        # how far into a scene or a menu we are
    foes: tuple[Foe, ...]
    formation: int

    @property
    def spot(self) -> tuple[int, int, int]:
        return self.map, self.x, self.y

    @property
    def walking(self) -> bool:
        """Free to walk: standing on a map, nothing open, nothing loading."""
        return (self.mode == WALKING and self.on_map and self.aligned and not self.loading
                and not self.fading and not self.windows and not self.pending)

    @property
    def fighting(self) -> bool:
        return self.mode == BATTLE

    @property
    def choosing(self) -> bool:
        return bool(self.window) and not self.pending

    @property
    def message(self) -> bool:
        """A message is up: being printed, about to go by itself, or waiting for a button."""
        return bool(self.windows) and not self.window and not self.pending

    @property
    def wiped_out(self) -> bool:
        return bool(self.party) and not any(m.alive for m in self.party)

    @property
    def over(self) -> bool:
        """The ending is running, or the title is back after it."""
        return self.mode <= ENDING

    def member(self, who: int) -> Member | None:
        return next((m for m in self.party if m.who == who), None)

    def carries(self, item: int) -> int:
        """How many of an item the party has between them."""
        return sum(m.items.count(item) for m in self.party)


def member(ram: bytes, who: int) -> Member:
    a = 0xC000 + 0x40 * who
    n = min(16, byte(ram, a + 0x27))
    held = [byte(ram, a + 0x28 + i) for i in range(n)]
    return Member(
        who=who, status=word(ram, a), hp=word(ram, a + 2), max_hp=word(ram, a + 4), tp=word(ram, a + 6),
        max_tp=word(ram, a + 8), level=word(ram, a + 0x0A), exp=long(ram, a + 0x0C),
        attack=word(ram, a + 0x1C), defence=word(ram, a + 0x1E),
        order=word(ram, 0xCC10 + 0x10 * who), using=word(ram, 0xCC12 + 0x10 * who),
        worn=tuple(byte(ram, a + 0x20 + i) for i in range(5)),
        items=tuple(i & 0x7F for i in held), worn_flags=tuple(bool(i & 0x80) for i in held),
        battle_skills=byte(ram, a + 0x25) & 0x1F, field_skills=byte(ram, a + 0x26) & 0x1F,
        plays_piano=bool(byte(ram, a + 0x26) & 0x80))


def read(ram: bytes) -> Now:
    size = min(3, word(ram, 0xC600)) + 1
    who = [word(ram, 0xC608 + 2 * i) for i in range(size)]
    mode, m = byte(ram, 0xF600), word(ram, 0xC640)
    riding = m == OVERWORLD and bool(word(ram, 0xC652))
    middle = 0 if riding else 8
    on_map = mode == WALKING and word(ram, 0xE400) >= 0x14
    x, y = (word(ram, 0xE40A), word(ram, 0xE40E)) if on_map else (word(ram, 0xC644), word(ram, 0xC642))
    foes = tuple(Foe(word(ram, a + 2), word(ram, a + 4)) for i in range(8)
                 for a in (0xC200 + 0x40 * i,) if word(ram, a + 4))
    return Now(
        mode=mode, map=AFLOAT if riding else m, x=x >> 4, y=y >> 4, on_map=on_map,
        aligned=x & 15 == middle and y & 15 == middle,
        loading=bool(word(ram, 0xF734)), fading=byte(ram, 0xF62A) == 0x24, money=long(ram, 0xC620),
        party=tuple(member(ram, w) for w in who if w < 8), newest=word(ram, 0xC606),
        scooter=(word(ram, 0xC656) >> 4, word(ram, 0xC654) >> 4) if byte(ram, 0xC716) and not riding else None,
        windows=word(ram, 0xDE04),
        pending=bool(word(ram, 0xDE10)), window=word(ram, 0xDE54),
        cursor=byte(ram, 0xDE50), last=byte(ram, 0xDE51), stage=word(ram, 0xDE58), foes=foes, formation=word(ram, 0xCB00))


def chest_open(ram: bytes, chest: int) -> bool:
    return bool(byte(ram, 0xC780 + chest) & 0x7F)


def chest_locked(ram: bytes, chest: int) -> bool:
    return bool(byte(ram, 0xC780 + chest) & 0x80)


def dealt_with(ram: bytes, thing: int) -> bool:
    """Has this door been opened, this body searched, this person met? (`thing`: its id, below $80)"""
    return bool(byte(ram, 0xC710 + thing))


def silenced(ram: bytes) -> bool:
    """Is the sound player off although the game isn't paused?"""
    return bool(byte(ram, 0xD012)) and not word(ram, 0xF63A)


def visited(ram: bytes, m: int) -> bool:
    """Has the party ever set foot in this town (maps up to 12)?"""
    return m == 0 or byte(ram, 0xC700 + m) != 0
