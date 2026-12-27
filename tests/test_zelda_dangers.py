"""What costs Link more than a bit of health, mostly in the second quest: `billy/games/zelda/link.py`, `dungeons.py`."""
from types import SimpleNamespace

import pytest

from billy.games.zelda import memory
from billy.games.zelda.adventure import Adventure
from billy.games.zelda.dungeons import Delver, NoSword
from billy.games.zelda.link import Link, hits, right_item
from billy.games.zelda.lore import GUIDE, objectives
from billy.games.zelda.memory import RAM_SIZE, SWORDLESS, read
from billy.games.zelda.rom import BOMBS, BRACELET, MAGIC_KEY, ROM_FILE, Rom
from billy.skills import Stuck

pytestmark = pytest.mark.skipif(not ROM_FILE.exists(), reason="no cartridge")


class Still:
    """A pad with a game on it that doesn't move."""

    def __init__(self, now):
        self.now, self.quest, self.said = now, now.quest, []

    def look(self):
        return self.now


@pytest.fixture
def now():
    ram = bytearray(RAM_SIZE)
    ram[0x12] = memory.WALKING
    return read(bytes(ram))._replace(bag=_bag(hearts=5), level=5, room=0x7D, quest=2)


def _bag(hearts, rupees=0, bombs=0):
    bag = bytearray(0x28)
    bag[memory.HEARTS], bag[memory.PART_OF_A_HEART], bag[memory.RUPEES] = (hearts - 1) * 0x11, 0xFF, rupees
    at, _ = memory.IN_THE_BAG[BOMBS]
    bag[at] = bombs
    return bytes(bag)


def test_the_game_says_if_a_bubble_has_got_him():
    ram = bytearray(RAM_SIZE)
    assert not read(bytes(ram)).swordless
    ram[SWORDLESS] = 1
    assert read(bytes(ram)).swordless


def test_he_never_gives_a_heart_for_good(now):
    link = Link(Still(now), Rom.load())
    assert link.so_far(now, now) is not None
    assert link.so_far(now, now._replace(bag=_bag(hearts=4))) is None


def test_a_red_bubble_is_dear(now):
    link = Link(Still(now), Rom.load())
    got = now._replace(swordless=True)
    assert link.so_far(now, got).price > link.so_far(now, now).price + 1000
    assert link.so_far(got, got).price == link.so_far(now, now).price           # it can't get him twice


def test_without_a_sword_he_fights_nobody_below(now):
    with pytest.raises(NoSword):
        Delver(Still(now._replace(swordless=True)), Rom.load()).clear()


def test_he_knows_what_it_takes_to_get_past_the_man(now):
    man = memory.Foe(1, memory.MONEY_OR_LIFE, 120, 128, 0, 0, 0, 0, 0)
    link = Delver(Still(now), Rom.load())
    with pytest.raises(Stuck, match="50 rupees"):
        link.get_ready(now._replace(foes=(man,)))
    link.get_ready(now._replace(foes=(man,), bag=_bag(5, rupees=50)))


def test_a_bomb_beside_a_dodongo_and_one_blow_will_do(now):
    ram = bytearray(RAM_SIZE)
    ram[0x12], ram[memory.KIND + 1] = memory.WALKING, memory.THREE_DODONGOS
    well = read(bytes(ram)).foes[0]
    ram[memory.DAZED + 1] = 30
    dazed = read(bytes(ram)).foes[0]
    assert right_item(well) == BOMBS and right_item(dazed) is None
    assert hits(dazed, now) < hits(well, now)


def test_he_keeps_a_bomb_for_every_dodongo(now):
    three = tuple(memory.Foe(n, memory.THREE_DODONGOS, 80, 80 + 32 * n, 2, 0, 0, 0, 0) for n in (1, 2, 3))
    link = Link(Still(now), Rom.load())
    began, left = (now._replace(foes=three, bag=_bag(5, bombs=n)) for n in (3, 2))
    assert link.so_far(began, left) is None
    assert link.so_far(began, left._replace(foes=three[:2])) is not None


def test_ganon_is_not_beaten_before_he_has_begun(now):
    link = Link(Still(now), Rom.load())
    ganon = memory.Foe(1, memory.GANON, 128, 157, 0, 0, 0, 1, 0)
    assert list(link.targets(now._replace(foes=(ganon,))))
    assert not list(link.targets(now._replace(foes=(ganon._replace(state=2),))))


def test_he_does_not_leave_his_sword_behind_where_he_can_get_it_back(now):
    link = Link(Still(now), Rom.load())
    blue = memory.Foe(1, memory.BLUE_BUBBLE, 80, 80, 0, 0, 0, 0, 0)
    lost = now._replace(swordless=True)
    gone = lost._replace(room=now.room + 16)
    assert link.so_far(now, gone) is not None
    assert link.so_far(now._replace(foes=(blue,)), gone) is None
    assert link.so_far(now._replace(foes=(blue,)), lost) is not None                # still there: he can see to it


@pytest.mark.skipif(not GUIDE.exists(), reason="no guide")
def test_only_in_the_second_quest_does_he_need_the_bracelet_and_the_magic_key():
    """There a dungeon is behind a rock, and there are more locks than keys."""
    him = Adventure.__new__(Adventure)
    him.todo, him.link = objectives(), SimpleNamespace(rom=Rom.load())
    bracelets = [o for o in him.todo if o.what == BRACELET]
    assert [him.may_leave_out(o) for o in bracelets] == [True, False]
    assert [him.may_leave_out(o) for o in him.todo if o.what == MAGIC_KEY] == [True, False]
    assert him.what_helps(bracelets[1], "", bracelets)[0] is bracelets[1]
