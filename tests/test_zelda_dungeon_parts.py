"""Rooms that are cut in two (`billy/games/zelda/dungeons.py`), held against the real cartridge."""
import pytest

from billy.games.zelda.dungeons import STAIRS, goes_down, parts, stays_shut
from billy.games.zelda.land import OPPOSITE
from billy.games.zelda.rom import LEVELS, ROM_FILE, SIDES, Rom

pytestmark = pytest.mark.skipif(not ROM_FILE.exists(), reason="no cartridge")


@pytest.fixture(scope="module")
def second():
    return Rom.load().in_quest(2)


def ways(rom, level, room, ladder=False):
    return sorted(sorted(part.ways) for part in parts(rom, level, room, ladder))


def test_most_rooms_are_one(second):
    rooms = [(level, room) for level in LEVELS for room in second.around(level)]
    whole = [at for at in rooms if len(parts(second, *at, False)) == 1]
    assert len(whole) > 0.8 * len(rooms)
    assert ways(second, 3, 0x79) == [["east", "north", "south", "west"]]


def test_walls_of_blocks_cut_a_room_up(second):
    """In from the west there is only the way back. The door in the south he gets to from the north."""
    assert [part for part in ways(second, 3, 0x2A) if "south" in part] == [["north", "south"]]
    assert ["west"] in ways(second, 3, 0x2A) and ways(second, 3, 0x2A) == ways(second, 3, 0x2A, ladder=True)


def test_the_ladder_makes_one_of_them():
    rom = Rom.load()
    assert len(ways(rom, 6, 0x19)) > len(ways(rom, 6, 0x19, ladder=True)) == 1


def test_a_block_on_a_crossroads_ends_up_in_his_way(second):
    """He can only push it away from him: straight on he never gets, but to the left and to the right."""
    for level, room in (5, 0x2D), (9, 0x24), (9, 0x34):
        assert second.has_a_block(level, room)
        into = {way: part for part in parts(second, level, room, False) for way in part.comes_by}
        for way in SIDES:
            assert into[way].is_behind(way) and into[way].ways == set(SIDES) - {OPPOSITE[way]}


@pytest.mark.parametrize("ladder", (False, True))
def test_most_blocks_do_not_cut_a_room_up(second, ladder):
    for rom in second.in_quest(1), second:
        some = [(level, room) for level in LEVELS for room in rom.around(level)
                if rom.has_a_block(level, room) and len(parts(rom, level, room, ladder)) > 1]
        assert len(some) == (0 if rom.quest == 1 else 9)


def test_stairs_belong_to_where_they_appear(second):
    """Two walls of blocks, and the stairs that a block opens are to the right of both."""
    by = {way: part.ways for part in parts(second, 9, 0x15, True) for way in part.comes_by}
    assert by["west"] == {"west"} and by["stairs"] == by["east"] == {"east", "stairs"}


def test_the_stairs_belong_to_a_part(second):
    for level in LEVELS:
        for room in second.around(level):
            assert any(STAIRS in part.ways for part in parts(second, level, room, False)) == (room in second.stairs(level))


def test_some_tunnels_only_lead_one_way(second):
    first = second.in_quest(1)
    one_way = {(rom.quest, level, room) for rom in (first, second) for level in LEVELS for room in rom.stairs(level)
               if not goes_down(rom, level, room)}
    assert one_way == {(2, 7, 0x4F), (2, 7, 0x69), (2, 8, 0x7D), (2, 9, 0x73)}


def test_some_shutters_open_only_from_the_other_side(second):
    assert stays_shut(second, 7, 0x18) and stays_shut(second, 8, 0x4B) and not stays_shut(second, 3, 0x2B)
    assert not stays_shut(second, 9, 0x64) and not stays_shut(second.in_quest(1), 9, 0x66)     # the guard's own
