"""What `billy/games/zelda/rom.py` reads from the cartridge, held against what the game itself builds in its memory."""
from collections import Counter

import pytest

from billy.abstractions import Step
from billy.games.zelda.rom import (ABOVE, ARMOS, BOMB, BURN, LEVELS, LOST_HILLS, LOST_WOODS, PLAY, ROM_FILE, ROOMS,
                                     SECOND, SIDES, TRIFORCE, WALL, Rom)
from billy.systems.nes import bare
from billy.systems.nes.controller import RIGHT, START, UP
from billy.systems.nes.system import NesSystem

pytestmark = pytest.mark.skipif(not ROM_FILE.exists(), reason="no cartridge")
QUESTS = 1, SECOND
LINK_X, MODE, PLAYING, ROOM, SECOND_QUEST = 0x70, 0x12, 5, 0xEB, 0x62D
THE_TABLES = 0x687E                        # six, about every room of the level he is in


@pytest.fixture(scope="module")
def rom():
    return Rom.load()


@pytest.fixture(scope="module")
def beginning():
    emulator = NesSystem("LegendOfZeldaPRG0-Nes", ram_size=bare.MEMORY, every_button=True).connect()
    try:
        emulator.wait_until_live()
        while emulator.read_state().ram[MODE] != PLAYING:
            emulator.skim([Step(3, START), Step(20, 0)])
        return emulator.clone_state()
    finally:
        emulator.close()


class Hyrule:
    """The game on a bare console, with somebody who can put anything anywhere."""

    def __init__(self, rom, state):
        self.console = bare.connect(rom.data)
        if self.console is None:
            pytest.skip("no C compiler")
        self.console.restore(state)

    def __getitem__(self, address):
        ram = self.console.read_state().ram
        return ram[address if address < 0x800 else address - 0x6000 + 0x800]

    def put(self, values):
        state = bare._State.from_buffer_copy(self.console.clone_state())
        for address, value in values.items():
            if address < 0x800:
                state.ram[address] = value
            else:
                state.wram[address - 0x6000] = value
        self.console.restore(bytes(state))

    def until(self, there, buttons=0):
        for _ in range(500):
            if there():
                return
            self.console.skim([Step(1, buttons)])
        raise AssertionError("the game doesn't go on")

    def drawn(self, left=0, top=0, wide=32, high=22):
        ram = self.console.read_state().ram
        return tuple(tuple(ram[0xD30 + 22 * x + y] for x in range(left, left + wide)) for y in range(top, top + high))


def test_the_screens_above_ground(rom, beginning):
    """He walks out to the right over and over, and every time another screen is said to be the one he comes from. What
    differs is what is hidden."""
    game = Hyrule(rom, beginning)
    game.until(lambda: game[0x84] <= 0x8D, UP)
    for _ in range(200):
        if game[LINK_X] >= 0xE8:
            break
        game.put({0x4F0: 8})                                                # nobody can hurt him
        game.console.skim([Step(1, RIGHT)])
    edge, hidden = game.console.clone_state(), {(s.room, *s.at) for s in rom.disguised}
    for room in range(1, ROOMS, 3):
        if not room % 16 or room - 1 in (LOST_WOODS, LOST_HILLS):
            continue
        game.console.restore(edge)
        game.put({ROOM: room - 1})
        game.until(lambda: game[MODE] == PLAYING and game[ROOM] == room, RIGHT)
        differs = {(x // 2 * 2, y // 2 * 2) for y, (ours, theirs) in enumerate(zip(rom.tiles(ABOVE, room), game.drawn()))
                   for x, (a, b) in enumerate(zip(ours, theirs)) if a != b}
        assert {(room, *at) for at in differs} == {s for s in hidden if s[0] == room}, hex(room)


@pytest.mark.parametrize("quest", QUESTS)
def test_what_the_game_knows_about_every_screen(rom, beginning, quest):
    """In the second quest it changes some of its tables when it begins."""
    game = Hyrule(rom, beginning)
    game.put({SECOND_QUEST: quest - 1, 0x10: ABOVE, MODE: 2, 0x13: 0, 0x11: 0})
    game.until(lambda: game[MODE] != 2)
    game.until(lambda: game[MODE] == PLAYING)
    rom = rom.in_quest(quest)
    for table in range(6):
        assert [game[THE_TABLES + ROOMS * table + room] for room in range(ROOMS)] == [
            rom.note(ABOVE, table, room) for room in range(ROOMS)], table


@pytest.mark.parametrize("quest", QUESTS)
def test_the_rooms_of_the_dungeons(rom, beginning, quest):
    rom = rom.in_quest(quest)
    game, seen = Hyrule(rom, beginning), set()
    for level in LEVELS:
        for room in rom.around(level):
            layout = rom.note(level, 3, room) & 0x3F
            if layout in seen:
                continue
            seen.add(layout)
            game.console.restore(beginning)
            game.put({SECOND_QUEST: quest - 1, 0x10: level, MODE: 2, 0x13: 0, 0x11: 0})
            game.until(lambda: game[MODE] != 2)
            game.put({ROOM: room, 0x6BAD: room})
            game.until(lambda: game[MODE] == PLAYING)
            assert game[ROOM] == room and game.drawn(4, 4, 24, 14) == rom.tiles(level, room), (level, hex(room))
    assert len(seen) > 30


def test_where_the_dungeons_are_and_what_is_in_them(rom):
    assert [rom.entrances[level] for level in LEVELS] == [0x37, 0x3C, 0x74, 0x45, 0x0B, 0x22, 0x42, 0x6D, 0x05]
    assert rom.cave(0x77) == 16   # the first cave has the sword
    assert rom.begins(1) == 0x73 and len(rom.around(1)) == 17
    for level in range(1, 9):
        assert rom.treasure(level, rom.ends(level)) == TRIFORCE


def test_the_second_quest_has_dungeons_of_its_own(rom):
    second = rom.in_quest(2)
    assert second.in_quest(1).entrances == rom.entrances and second.in_quest(2) is second
    assert [second.entrances[level] for level in LEVELS] == [0x37, 0x3C, 0x34, 0x45, 0x1B, 0x30, 0x19, 0x6C, 0x00]
    assert [rom.dungeon(n) for n in LEVELS] == list(LEVELS)
    assert [second.dungeon(n) for n in LEVELS] == [1, 3, 2, 5, 4, 6, 8, 7, 9]     # the numbers on the screen are others
    for level in range(1, 9):
        assert second.treasure(level, second.ends(level)) == TRIFORCE
        assert second.around(level) != rom.around(level)
    assert {s.deed for s in second.secrets} > {ARMOS, BOMB, BURN, PLAY}
    assert len(second.by_flute) == 10 and len(rom.by_flute) == 1


def test_a_wall_is_the_same_from_both_sides(rom):
    other = {"north": "south", "south": "north", "east": "west", "west": "east"}
    for level in LEVELS:
        for room in rom.around(level):
            for side, door in rom.doors(level, room).items():
                if door != WALL and 0 <= (beside := room + SIDES[side]) < ROOMS and beside in rom.around(level):
                    assert rom.doors(level, beside)[other[side]] != WALL or room == rom.begins(level), (level, hex(room), side)


def test_the_ways_through_the_mazes(rom):
    assert rom.mazes == {LOST_WOODS: ("north", "west", "south", "west"), LOST_HILLS: ("north",) * 4}


def test_what_is_hidden_above_ground(rom):
    statues = {s.room: s.at for s in rom.secrets if s.deed == ARMOS}
    assert statues[0x34] == (8, 8) and statues[0x24] == (28, 8)
    deeds = Counter(s.deed for s in rom.secrets)
    assert deeds[BOMB] == 22 and deeds[BURN] == 16 and len(rom.secrets) < len(rom.disguised)
    assert {s.deed for s in rom.secrets if s.room in (rom.entrances[8], rom.entrances[9])} == {BURN, BOMB}


def test_who_is_in_a_mixed_group():
    second = Rom.load().in_quest(2)
    assert second.who(7, 0x49) == 0x7F and second.kinds_in(7, 0x49) == {0x2D, 0x2C, 0x27}
    assert second.kinds_in(7, 0x19) == {0x2C}
    for rom in second.in_quest(1), second:
        for level in LEVELS:
            for room in rom.around(level):
                assert rom.kinds_in(level, room) and max(rom.kinds_in(level, room)) < 0x62
