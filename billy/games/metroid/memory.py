"""Reading Metroid's memory: where Samus is, how she moves, what she has, and what is around her.

What the emulator hands over is the console's 2 KB of memory followed by the 8 KB on the cartridge ($6000-$7FFF).

  $14           the buttons it saw last                      $49         which way the picture moves: up, down, left, right
  $1D           0: the game itself, 1: what comes before and after, and then $1F says which picture (from 29 on: the end)
  $1E           what the game is doing (3: playing)             $2E         the dice
  $4F, $50      room on the world map: down, across          $56         0 unless a door has her
  $74           area                                         $FC, $FD    where the picture is in that room: down, across
  $010A, $010B  how long until it all blows up, hundredths and hundreds of frames ($FF: it won't)
  $0106, $0107  energy: ones << 4; full tanks << 4 | tens    $010E       1: her gun fires missiles
  $0300 ...     Samus: what she does, half her height and width; $0308 and $0309 speed down and across;
                $030C half of the picture memory she is in, $030D down, $030E across; $0314 what pulls her down,
                which is nothing while she stands on something ($0312: parts of a pixel to add to her speed down)
  $0380 ...     four doors, 16 bytes each, laid out like Samus; $0387: what opens them
  $03D0 ...     three shots or bombs, 16 bytes each, laid out like Samus; $03DD down, $03DE across, $03DF how long a bomb
                still ticks (it counts every other frame), or how long ago it went off
  $0500 ...     blocks that have been shot away, 16 bytes each: state, ..., $0507 how long until they are back (it
                counts every fourth frame), $0508 where they belong in the memory of the rooms ($6000, $6400)
  $98, $99      what Mother Brain does (1: she is there, above 2: dying, or gone), and how often she has been hit; $9D half of
                the picture memory
  $0360 ...     not 0 where the two statues are; $036C half of the picture memory, $036D and $036F how far down they are
  $0758 ...     five barriers in front of Mother Brain, 8 bytes each: 1 as long as it stands, where it is in the memory of
                the rooms (two bytes), how often it has been hit
  $93 ... $96   how often something may be left behind until she comes through another door: missiles, energy, and how
                often it has been
  $0400 ...     six enemies, 16 bytes each: down, across, ..., $0406 how long it has been blowing up, $040B health;
                and on the cartridge
  $6000, $6400  the two rooms of picture memory: rows of 32 tiles
  $6AF4 ...     their state, half their height and width, what they look like, ..., $6AFB half of the picture
                memory, $6B02 kind
  $6877 ...     energy tanks, equipment, missiles, room for missiles, Kraid, Ridley (0: not beaten yet, $80: and the
                statue is up)
  $6886 ...     how many bytes follow, and then a list of everything taken for good, two bytes each: what, and where
"""
from __future__ import annotations

from typing import NamedTuple

from .rom import AREAS, HIGH, TILE, WIDE, Room

RAM_SIZE = 0x2800
CARTRIDGE = 0x6000 - 0x800                 # what to take off an address on the cartridge to find it in there
HISTORY, LONGEST = 0x6886 - CARTRIDGE, 0x74

# What Samus is doing ($0300).
STANDING, RUNNING, JUMPING, ROLLED_UP, AIMING_UP, IN_A_DOOR, JUMPING_AIMING_UP, DYING, DEAD, ON_A_LIFT = range(10)
APPEARING = 0xFF
PLAYING, THE_ENDING = 3, 29
TICKING, GOING_OFF = 9, 10                 # a bomb
A_STRONG_DOOR = 10                         # in the list of everything taken for good; below it come the power-ups

HAS_BOMBS, HAS_HIGH_JUMP, HAS_LONG_BEAM, HAS_SCREW_ATTACK, HAS_BALL, HAS_VARIA, HAS_WAVE_BEAM, HAS_ICE_BEAM = (
    1 << n for n in range(8))

RESTING, ACTIVE, EXPLODING, FROZEN, PICK_UP, HURT = range(1, 7)            # the state of an enemy
# The big ones. For the game Kraid and Ridley are enemies like any other, and these are their kinds. The rest aren't, but
# they have to be shot all the same, so here they count as enemies too: the statues of the two, the barriers, the brain.
KRAID_HIMSELF, RIDLEY_HIMSELF, KRAIDS_STATUE, RIDLEYS_STATUE, THE_BRAIN, BARRIER = 8, 9, 64, 65, 66, 67
BARRIERS = 5
TOUGH_AS, HOLDS, SURVIVES = 4, 8, 32       # hits a missile counts as; and missiles a barrier takes, and the brain
RAISED, DYING_NOW = 0x80, 3                # in the notes on the two of them; and what the brain does at the end
KRAIDS_X, RIDLEYS_X, ABOVE_IT = 136, 104, 10             # where the statues stand in their room, and their middle
BRAIN = 2 * WIDE * TILE + 84, 11 * HIGH * TILE + 108     # where she is, on the map
GLASS, IN_FRONT = 0x98, 12 * WIDE + 13                   # the tile that protects her, and where the first of them is
DROPPED_MISSILES, DROPPED_ENERGY, DROPPED_MUCH_ENERGY = 0x80, 0x81, 0x89
DROPS = (0x80, 0x81, 0x89, 0x80, 0x81, 0x89, 0x81, 0x89)                   # which of them: the game throws dice ...
BLOWN, THROW = 25, 25                      # ... once it has blown up, after so many frames; and what it adds each frame
ROOM_W, ROOM_H = WIDE * TILE, HIGH * TILE


class Foe(NamedTuple):
    kind: int
    x: int
    y: int
    hp: int
    state: int
    drop: int                              # what it has left behind (PICK_UP), or is about to (EXPLODING); 0: nothing


class Door(NamedTuple):
    state: int
    kind: int                              # what opens it, as in `rom`
    x: int
    y: int


class Hole(NamedTuple):
    """Where a block was, for a while. The upper left corner of it."""
    x: int
    y: int
    left: int                              # frames until it is back


class Bomb(NamedTuple):
    x: int
    y: int
    left: int                              # frames until it goes off, or, below 0, since it did


class Now(NamedTuple):
    """One look at the game. Places are pixels from the corner of the world map, of the middle of whoever it is."""
    x: int
    y: int
    does: int
    half: int                              # half her height: 15, or 7 rolled up
    speed: tuple[int, int]                 # across, down
    grounded: bool                         # is there something under her feet?
    jump_held: bool                        # was the jump button down? Then it has to be let go of first
    rising: float                          # pixels she will still go up if she holds on to it
    across: bool                           # does the picture move sideways here, or up and down?
    in_door: int
    playing: bool
    over: bool                             # does the game show how it ends?
    area: str
    energy: int
    tanks: int
    missiles: int
    room_for: int                          # missiles
    gear: int
    armed: bool                            # with missiles
    beaten: frozenset[int]                 # which of the big ones
    doors: tuple[Door, ...]
    shots: tuple[tuple[int, int], ...]     # of hers, in the air: where
    bombs: tuple[Bomb, ...]
    time_left: int | None                  # frames until it all blows up
    may_drop: tuple[int, int]              # how often she can still get missiles, and energy, before another door
    taken: frozenset[tuple[int, Room]]     # power-ups, and doors that took missiles: which kind, and in which room
    holes: tuple[Hole, ...]
    foes: tuple[Foe, ...]
    gained_energy: bool = False            # with the last move? (`Samus.play` knows, a look at the memory doesn't tell)
    gained_missiles: bool = False

    @property
    def leap(self) -> float:
        """How high she jumps, in pixels."""
        return 108.0 if self.gear & HAS_HIGH_JUMP else 79.0

    @property
    def most_energy(self) -> int:
        return 100 * self.tanks + 99

    @property
    def can_jump(self) -> bool:
        """On the ground, or in mid-air just out of the ball: then she stands there. Whoever jumps while running runs on in
        mid-air, as far as the game is concerned, but that is no help."""
        return self.grounded and not self.rolled_up or self.does in (STANDING, AIMING_UP)

    @property
    def rolled_up(self) -> bool:
        return self.does == ROLLED_UP

    @property
    def dead(self) -> bool:
        return self.does in (DYING, DEAD) or self.energy <= 0

    @property
    def room(self) -> Room:
        return self.x // ROOM_W, self.y // ROOM_H

    @property
    def opened(self) -> frozenset[Room]:
        """The rooms with a door on the right that took missiles, and is open for good."""
        return frozenset(room for what, room in self.taken if what == A_STRONG_DOOR)

    @property
    def feet(self) -> tuple[int, int]:
        """The lowest tile she takes up."""
        return self.x // TILE, (self.y + self.half - 1) // TILE

    def has(self, gear: int) -> bool:
        return bool(self.gear & gear)


def _taken(entry: tuple[int, int]) -> tuple[int, Room]:
    """What it was, and the room: iiiiiixx xxxyyyyy, low byte first."""
    bits = entry[1] << 8 | entry[0]
    return bits >> 10, (bits >> 5 & 31, bits & 31)


def _about_to_drop(dice: int, blown: int) -> int:
    """What an enemy will leave behind that has been blowing up for so long. Not every kind gives DROPPED_MUCH_ENERGY:
    see `Area.gives_much`."""
    dice = dice + THROW * (BLOWN - blown) & 0xFF
    return DROPS[dice & 7] if dice >= 16 else 0


def _signed(b: int) -> int:
    return b - 256 if b > 127 else b


def read(ram: bytes) -> Now:
    def cart(address: int) -> int:
        return ram[address - CARTRIDGE]
    way, down, over = ram[0x49], ram[0xFC], ram[0xFD]
    across = bool(way & 2)
    # The room it counts is the one it is loading. Moving right or down that is the one after the picture's corner.
    corner_x = (ram[0x50] - (way == 3 and over > 0)) * ROOM_W + over
    corner_y = (ram[0x4F] - (way == 1 and down > 0)) * ROOM_H + down

    def place(half: int, x: int, y: int) -> tuple[int, int]:
        """Where something is, from its place in the two rooms of picture memory, which come round and round."""
        shown = ram[0xFF] & 3
        if across:
            dx = ((half & 1) * ROOM_W + x - (shown & 1) * ROOM_W - over + ROOM_W // 2) % (2 * ROOM_W) - ROOM_W // 2
            return corner_x + dx, corner_y + y - down
        dy = (half * ROOM_H + y - (shown >> 1 or shown & 1) * ROOM_H - down + ROOM_H // 2) % (2 * ROOM_H) - ROOM_H // 2
        return corner_x + x - over, corner_y + dy
    x, y = corner_x + (ram[0x30E] - over) % 256, corner_y + (ram[0x30D] - down) % ROOM_H
    foes = []
    for i in range(6):
        n = 16 * i
        if state := cart(0x6AF4 + n):
            fx, fy = place(cart(0x6AFB + n), ram[0x401 + n], ram[0x400 + n])
            drop = (cart(0x6AF7 + n) if state == PICK_UP else
                    _about_to_drop(ram[0x2E], ram[0x406 + n]) if state == EXPLODING else 0)
            foes.append(Foe(cart(0x6B02 + n), fx, fy, ram[0x40B + n], state, drop))
    kraid, ridley, brain = cart(0x687B), cart(0x687C), ram[0x98]
    beaten = [whom for whom, done in ((KRAID_HIMSELF, kraid), (RIDLEY_HIMSELF, ridley), (
        KRAIDS_STATUE, kraid & RAISED), (RIDLEYS_STATUE, ridley & RAISED), (
            THE_BRAIN, brain >= DYING_NOW or ram[0x10B] != 0xFF)) if done]
    if ram[0x360]:
        foes += [Foe(whom, *place(ram[0x36C], x, down - ABOVE_IT), 1, ACTIVE, 0) for whom, x, down in (
            (KRAIDS_STATUE, KRAIDS_X, ram[0x36F]), (RIDLEYS_STATUE, RIDLEYS_X, ram[0x36D])) if whom not in beaten]
    for i in range(BARRIERS):
        state, low, high, hits = ram[0x758 + 8 * i:0x75C + 8 * i]
        if state == 1:
            foes.append(Foe(BARRIER + i, *place(high >> 2, TILE * (low & 31) + TILE, TILE * (
                (high & 3) << 3 | low >> 5) + 2 * TILE), TOUGH_AS * (HOLDS - hits), ACTIVE, 0))
        elif state:
            beaten.append(BARRIER + i)
    if 0 < brain < DYING_NOW:
        behind_glass = cart(0x6000 + 0x400 * (ram[0x9D] & 1) + IN_FRONT) == GLASS
        foes.append(Foe(THE_BRAIN, *BRAIN, TOUGH_AS * max(0, SURVIVES - ram[0x99] + behind_glass), ACTIVE, 0))
    high, low = ram[0x107], ram[0x106]
    pull, down_speed = ram[0x314], _signed(ram[0x308]) + ram[0x312] / 256
    return Now(
        x=x, y=y, does=ram[0x300], half=ram[0x301], speed=(_signed(ram[0x309]), _signed(ram[0x308])),
        grounded=not pull, jump_held=bool(ram[0x14] & 0x80), across=across,
        rising=down_speed ** 2 * 128 / pull if pull and down_speed < 0 else 0.0,
        in_door=ram[0x56], playing=ram[0x1E] == PLAYING,
        over=ram[0x1D] == 1 and ram[0x1F] >= THE_ENDING, area=AREAS[ram[0x74] & 15] if ram[0x74] & 15 < 5 else "?",
        energy=100 * (high >> 4) + 10 * (high & 15) + (low >> 4), tanks=cart(0x6877), missiles=cart(0x6879),
        room_for=cart(0x687A), gear=cart(0x6878), armed=bool(ram[0x10E]), beaten=frozenset(beaten),
        doors=tuple(Door(ram[0x380 + n], ram[0x387 + n], *place(ram[0x38C + n], ram[0x38E + n], ram[0x38D + n]))
                    for n in range(0, 64, 16) if ram[0x380 + n]),
        shots=tuple(place(ram[0x3DC + n], ram[0x3DE + n], ram[0x3DD + n]) for n in range(0, 48, 16)
                    if ram[0x3D0 + n] not in (0, TICKING, GOING_OFF)),
        bombs=tuple(Bomb(*place(ram[0x3DC + n], ram[0x3DE + n], ram[0x3DD + n]),
                         2 * ram[0x3DF + n] if ram[0x3D0 + n] == TICKING else -ram[0x3DF + n])
                    for n in range(0, 48, 16) if ram[0x3D0 + n] in (TICKING, GOING_OFF)),
        time_left=None if ram[0x10B] == 0xFF else sum(
            ten ** i * digit for i, (ten, digit) in enumerate(
                (10, d) for b in (ram[0x10A], ram[0x10B]) for d in (b & 15, b >> 4))),
        may_drop=(ram[0x93] - ram[0x95] & 0xFF, ram[0x94] - ram[0x96] & 0xFF), taken=frozenset(map(_taken, zip(
            *[iter(ram[HISTORY + 1:HISTORY + 1 + min(ram[HISTORY], LONGEST)])] * 2))),
        holes=tuple(Hole(*place(at >> 10, 8 * (at & 31), 8 * (at >> 5 & 31)), 4 * ram[0x507 + n])
                    for n in range(0, 208, 16) if ram[0x500 + n] for at in [ram[0x508 + n] | ram[0x509 + n] << 8]),
        foes=tuple(foes))
