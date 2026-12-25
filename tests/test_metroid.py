"""Metroid by its guide (`billy/games/metroid/`): what the cartridge says, the map for Samus, and her first steps."""
import random
from collections import Counter

import pytest

import run
from billy.games.metroid import lore, memory
from billy.games.metroid.adventure import Adventure
from billy.games.metroid.memory import (HAS_BALL, HAS_BOMBS, KRAIDS_STATUE, RAM_SIZE, RIDLEYS_STATUE, THE_BRAIN)
from billy.games.metroid.rom import (BRINSTAR, ENERGY_TANK, HIGH, KRAID, LEFT, LONG_BEAM, MISSILES, MORPH_BALL, NORFAIR,
                                     RIDLEY, RIGHT, ROM_FILE, TOURIAN, WIDE, Rom)
from billy.games.metroid.samus import Pad, open_game
from billy.games.metroid.terrain import A_DOOR, BRIDGE, HERE, LAVA, OPEN, SOLID, Terrain
from billy.games.metroid.travels import TO_TOURIAN, Traveller, _around, _next_lift
from billy.knowledge.objectives import BEAT, GET, GO, LEAVE, Objective
from billy.skills import Stuck
from billy.skills.ways import Ways
from billy.systems.nes import bare
from billy.systems.nes.controller import SELECT

cartridge = pytest.mark.skipif(not ROM_FILE.exists(), reason="no cartridge")
START = (3 * WIDE + 16, 14 * HIGH + 11, True)


# --- without a cartridge --------------------------------------------------------------------------------------
def test_he_plays_it_by_its_guide_and_no_other_way(capsys):
    with pytest.raises(SystemExit):
        run.main(["--game", "metroid", "--by-search"])
    assert "only by its guide" in capsys.readouterr().err


def test_which_lift_to_take():
    assert _next_lift(BRINSTAR, RIDLEY) == (1, False) and _next_lift(NORFAIR, RIDLEY) == (4, False)
    assert _next_lift(RIDLEY, KRAID) == (4, True) and _next_lift(KRAID, TOURIAN) == (2, True)
    with pytest.raises(Stuck, match="no lift"):
        _next_lift(BRINSTAR, "the moon")


def test_what_the_memory_says():
    ram = bytearray(RAM_SIZE)

    def cart(address, *values):
        ram[address - memory.CARTRIDGE:address - memory.CARTRIDGE + len(values)] = bytes(values)
    ram[0x49], ram[0x50], ram[0x4F], ram[0x74], ram[0x1E] = 3, 3, 14, 0x10, memory.PLAYING
    ram[0x30E], ram[0x30D], ram[0x301] = 100, 80, 15
    ram[0x107], ram[0x106], ram[0x10B] = 0x23, 0x40, 0xFF
    cart(0x6877, 3, HAS_BALL | HAS_BOMBS, 7, 10)
    tank = lore.POWER_UPS.index(MISSILES) << 10 | 18 << 5 | 11
    cart(0x6886, 2, tank & 255, tank >> 8)
    now = memory.read(bytes(ram))
    assert (now.x, now.y, now.room, now.area) == (3 * 256 + 100, 14 * 240 + 80, (3, 14), BRINSTAR)
    assert (now.energy, now.tanks, now.most_energy, now.missiles, now.room_for) == (234, 3, 399, 7, 10)
    assert now.has(HAS_BOMBS) and now.grounded and now.playing and now.time_left is None and not now.dead
    assert now.taken == {(lore.POWER_UPS.index(MISSILES), (18, 11))}
    ram[0x10A], ram[0x10B] = 0x21, 0x43
    assert memory.read(bytes(ram)).time_left == 4321


# --- what the cartridge says ----------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def rom():
    return Rom.load()


@cartridge
def test_where_everything_is(rom):
    lie = Counter(t.what for t in rom.things)
    assert lie[MISSILES] == 21 and lie[ENERGY_TANK] == 8 and len(lie) == 10
    assert (MORPH_BALL, BRINSTAR, (2, 14)) in {t[:3] for t in rom.things}
    assert rom.brain == (2, 11) and rom.barriers == ((4, 11), (4, 11), (3, 11), (3, 11), (2, 11))
    assert {name for name, area in rom.areas.items() if area.lair is not None} == {KRAID, RIDLEY}


@cartridge
def test_some_doors_take_missiles_in_one_place_only(rom):
    norfair = Terrain(rom, NORFAIR, 0, 50)
    for room, twin, side in ((29, 17), (17, 16), RIGHT), ((30, 17), (30, 14), LEFT):
        assert norfair.number(room) == norfair.number(twin)                 # built the same
        assert norfair.missiles_for(room, side) == 5 and norfair.missiles_for(twin, side) == 0


@cartridge
def test_a_door_takes_missiles_until_it_has_been_opened(rom):
    room = (29, 17)
    assert Terrain(rom, NORFAIR, 0, 0).door(room, RIGHT) == float("inf")
    assert A_DOOR < Terrain(rom, NORFAIR, 0, 5).door(room, RIGHT) < float("inf")
    assert Terrain(rom, NORFAIR, 0, 0, frozenset([room])).door(room, RIGHT) == A_DOOR


@cartridge
def test_a_lift_closes_its_shaft_and_beaten_ones_change_the_map(rom):
    room = (3, 2)
    platform = Terrain(rom, BRINSTAR).ground(room)[16][14:18]
    assert set(platform) == {SOLID}
    statues = next((x, y) for y in range(32) for x in range(32)
                   if Terrain(rom, BRINSTAR).number((x, y)) == rom.areas[BRINSTAR].statues)

    def bridge(*beaten):
        ground = Terrain(rom, BRINSTAR, beaten=frozenset(beaten)).ground(statues)
        return {ground[y][x] for y in BRIDGE[0] for x in BRIDGE[1]} == {SOLID}
    assert not bridge() and not bridge(KRAIDS_STATUE) and bridge(KRAIDS_STATUE, RIDLEYS_STATUE)
    before, after = Terrain(rom, TOURIAN), Terrain(rom, TOURIAN, beaten=frozenset([THE_BRAIN]))
    assert before.door(rom.brain, LEFT) is None and after.door(rom.brain, LEFT) == A_DOOR


@cartridge
def test_wading_through_lava_takes_longer_and_is_counted(rom):
    terrain = Terrain(rom, NORFAIR)
    spots = [(WIDE * x + i, HIGH * y + LAVA, True) for y in range(32) for x in range(32) if terrain.number((x, y)) is not None
             for i in range(WIDE) if terrain.at((WIDE * x + i, HIGH * y + LAVA)) == OPEN]
    lie = next(lie for spot in spots if (lie := terrain.lie(spot)) and lie.standing is not None)
    assert lie.standing >= 60
    assert terrain.lava_on([(spots[0], 1), ((*spots[0][:2], False), 1), (START, 1)]) == 1


@cartridge
def test_somebody_is_in_line_only_with_nothing_between(rom):
    terrain = Terrain(rom, BRINSTAR)
    places = terrain.in_line(START[:2], 0, 12)
    assert places
    for x, y, _ in places:
        step = 1 if x > START[0] else -1
        assert any(all(terrain.at((column, y - up)) == OPEN for column in range(START[0], x + step, step)) for up in (2, 3))


@cartridge
def test_the_map_knows_what_she_needs_to_get_there(rom):
    things = {t.what: t for t in rom.things if t.area == BRINSTAR}

    def way(what, gear, missiles):
        terrain = Terrain(rom, BRINSTAR, gear, missiles)
        return terrain.distances(_around(things[what])).get((START[0], START[1], True), terrain.jumping)
    assert way(MORPH_BALL, 0, 0) is not None
    assert way(LONG_BEAM, 0, 0) is None and way(LONG_BEAM, HAS_BALL | HAS_BOMBS, 5) is not None


@pytest.mark.skipif(not (ROM_FILE.exists() and lore.GUIDE.exists()), reason="no cartridge, or no guide")
def test_the_guide_leads_from_the_first_steps_to_the_way_out(rom):
    todo = lore.objectives(rom)
    assert todo[0].what == MORPH_BALL and [o.kind for o in todo[-2:]] == [BEAT, LEAVE]
    assert [o.what for o in todo if o.kind == BEAT] == [lore.THE_KRAID, lore.THE_RIDLEY, lore.MOTHER_BRAIN]
    assert all(lore.sought(o, rom) for o in todo if o.kind == GET)
    assert sum(map(lore.needed, todo)) == 3
    tanks = [lore.describe(o) for o in todo if o.kind == GET and o.what not in lore.GEAR]
    assert len(set(tanks)) == len(tanks) > 20


# --- on the game itself ---------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def beginning():
    """The game as it is when she can move for the first time."""
    session = open_game()
    try:
        session.send_plan([bare.Step(2, SELECT)])
        assert session.read_state().ram[0x14] == 0x20                       # stable-retro would keep that one to itself
        pad = Pad(session)
        Traveller(pad, Rom.load()).wait_until(lambda now: now.playing and now.grounded)
        return session.clone_state()
    finally:
        session.close()


@pytest.fixture
def console(beginning, rom):
    session = bare.connect(rom.data)
    if session is None:
        pytest.skip("no C compiler")
    session.restore(beginning)
    return session


class Counting(Traveller):
    """Adds up what her ways cost her: frames, and energy as frames."""
    cost = 0.0

    def do(self, take):
        self.cost += take.line
        return super().do(take)


@cartridge
def test_she_gets_the_ball_and_knows_the_way_the_next_time(console, rom, tmp_path):
    random.seed(1)                           # ties are broken by a whim, and it can take her after energy on the way
    pad = Pad(console, unseen=True)
    samus = Counting(pad, rom, say=lambda _: None)
    samus.ways = Ways(tmp_path)
    ball, has, began = next(t for t in rom.things if t.what == MORPH_BALL), lore.Has(HAS_BALL), pad.save()
    assert samus.fetch([ball], has) == ball and has(samus.look())
    pad.load(began)
    assert not has(samus.look())
    again = Counting(pad, rom, say=lambda _: None)
    again.ways = Ways(tmp_path)
    assert again.known(again._goal(f"to the {MORPH_BALL}", ball.room))
    again.fetch([ball], has)
    assert has(again.look()) and again.cost <= 1.05 * samus.cost            # there is some whim in what he tries


@cartridge
def test_a_playthrough_of_one_objective(console, rom, tmp_path):
    billy = Adventure(console, tmp_path, say=lambda _: None, rom=rom, todo=[Objective(GET, BRINSTAR, what=MORPH_BALL, line=1)])
    billy.new_game = lambda: None                                            # the bare console can't be switched on again
    assert billy.play() and billy.journal.playthrough == 2 and billy.samus.look().has(HAS_BALL)


@cartridge
def test_another_tank_is_any_she_doesnt_have_and_he_notes_which(console, rom, tmp_path, monkeypatch):
    first, second = (Objective(GET, BRINSTAR, what=MISSILES, count=n, line=n) for n in (1, 2))
    billy = Adventure(console, tmp_path, say=lambda _: None, rom=rom, todo=[first, second])
    offered = []

    def fetch(things, has):
        offered.append(sorted(t.room for t in things))
        return next(t for t in things if t.room == offered[-1][0])
    monkeypatch.setattr(billy.samus, "fetch", fetch)
    billy._get(first)
    billy._get(second)
    billy._get(first)
    everywhere = sorted(t.room for t in lore.sought(first, rom))
    assert len(everywhere) == 2 and offered == [everywhere, everywhere[1:], everywhere[:1]]


@cartridge
def test_without_the_two_beaten_there_is_no_way_to_tourian(console, rom):
    samus = Traveller(Pad(console, unseen=True), rom, say=lambda _: None)
    with pytest.raises(Stuck, match="Kraid and Ridley"):
        samus._ride(TO_TOURIAN, False, None)
