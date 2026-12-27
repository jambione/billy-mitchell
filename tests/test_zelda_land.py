"""Where Link can walk (`billy/games/zelda/land.py`), as the cartridge has it. Needs the cartridge."""
import pytest

from billy.games.zelda.land import AT_THE_DOOR, STAIRS, DOCKS, Land, place, where
from billy.games.zelda.rom import ABOVE, ACROSS, LOST_WOODS, ROM_FILE, THE_LAKE, Rom

pytestmark = pytest.mark.skipif(not ROM_FILE.exists(), reason="needs the cartridge")
START = place(0x77, 15, 12)


@pytest.fixture(scope="module")
def rom():
    return Rom.load()


def above(rom, **tools):
    land = Land(rom, ABOVE, 0x77, b"", bytes(128), **tools)
    land.room = -1                                           # nothing on the screen: all of it from the cartridge
    return land


def far(land, *places):
    """What can be reached from there. Going back takes as long."""
    return land.distances(places)


def reached(land, room, near):
    return any(near.get(place(room, column, row)) is not None for column in range(31) for row in range(22))


def test_he_gets_to_the_door_of_every_cave_that_is_open_to_all(rom):
    land = above(rom)
    for level in 1, 2, 3:
        ways = land.ways_in(rom.entrances[level])
        assert ways and far(land, *ways).get(START) is not None, level


def test_the_raft_takes_him_across_and_back(rom):
    on_foot, sailing = above(rom), above(rom, raft=True)
    for dock, column in DOCKS.items():
        island = dock - ACROSS
        assert not reached(on_foot, island, far(on_foot, START)) and reached(sailing, island, far(sailing, START))
        there = place(island, column, 15)
        assert far(sailing, there).get(START) is not None and far(sailing, START).get(there) is not None


def test_the_ladder_crosses_what_is_narrow(rom):
    heart = place(0x5F, 24, 10)
    dry, ladder = above(rom), above(rom, ladder=True)
    assert far(dry, heart).get(START) is None and far(ladder, heart).get(START) is not None
    assert ladder.carries(0x5F, 18, 10, 1, 0) and not ladder.carries(0x5F, 18, 10, 0, 1)      # straight on only
    assert not ladder.carries(0x5F, 28, 10, 1, 0)                                             # that is the open sea


@pytest.mark.parametrize("quest, lake", [(1, THE_LAKE), (2, 0x3C)])
def test_the_lake_can_be_walked_on_when_it_has_run_dry(rom, quest, lake):
    rom = rom.in_quest(quest)
    full = [rom.tiles(ABOVE, lake)[row][column] for column in range(32) for row in range(22)]
    full = [0x95 if tile in STAIRS else tile for tile in full]            # the cartridge has it as it is afterwards
    dry = list(full)
    for column, row, tile in (12, 10, 0x70), (12, 11, 0x71), (13, 10, 0x72), (13, 11, 0x73):
        dry[22 * column + row] = tile
    shore = place(lake, 15, 16)
    for tiles, there in (full, False), (dry, True):
        land = Land(rom, ABOVE, lake, bytes(tiles), bytes(128))
        assert (land.distances([place(lake, 12, 10)]).get(shore) is not None) == there


def test_out_of_the_woods_there_is_one_way_unless_he_knows_the_other(rom):
    land = above(rom)
    out = {where(before)[0] for before, _ in land.ways_to(place(LOST_WOODS + 1, 0, 12))}
    beyond = {where(before)[0] for row in range(22) for before, _ in land.ways_to(place(LOST_WOODS - 1, 30, row))}
    assert LOST_WOODS in out and LOST_WOODS not in beyond


def test_below_he_sees_no_further_than_the_next_room(rom):
    floor = bytes([0x74]) * (32 * 22)
    land = Land(rom, 1, 0x73, floor, bytes(128), through=frozenset({"north"}))
    beside = place(0x63, *AT_THE_DOOR["south"])
    assert land.distances([beside]).get(place(0x73, 15, 11)) is not None
    assert Land(rom, 1, 0x73, floor, bytes(128)).distances([beside]).get(place(0x73, 15, 11)) is None
