"""Phantasy Star II by its guide: only what is particular to that game (what it shares with others is in
`test_rpg_skills.py`). The first two parts need no cartridge: the game's memory is made up byte by byte, and so are the
maps. The rest reads the user's own and is skipped without it."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from billy.games.psii import lore, memory
from billy.games.psii.adventure import Adventure
from billy.games.psii.errands import MUSIK, Errands
from billy.games.psii.hands import (END_OF_FALL, HEAL_CURE, MENU, NO, WHO_USES, YES, YES_NO, Hands, in_turn,
                                    paged)
from billy.games.psii.memory import BATTLE, ENDING, INDOORS, WALKING
from billy.games.psii.rom import (AFLOAT, DARK_FORCE, DEZO_DUNGEON, DEZOLIS, HOSPITAL, LUTZ_HALL, MOTHER_BRAIN, NEI,
                                  NOAH, OVERWORLD, ROLF, RUDO, TOWN, WARP, Event, GameMap, Rom, Technique, Thing)
from billy.games.psii.world import AT_LUTZ, DOWN, NEISWORD, PADS, RIGHT, TOWNS, UP, World
from billy.knowledge.objectives import BUY, EXPLORE, REST, TRAIN, Objective
from billy.skills.travelling import ARRIVED
from billy.skills.wayfinding import Charm, Step
from billy.systems.genesis.controller import A, START


# --- the game's memory ------------------------------------------------------------------------------------
class Ram:
    """Work memory the way the emulator hands it out: the two bytes of every word the wrong way round."""

    def __init__(self, mode=WALKING, spot=(4, 10, 12), party=((ROLF, 50, 80),)):
        self.raw = bytearray(0x10000)
        self.byte(0xF600, mode)
        self.stand(spot)
        self.word(0xC600, len(party) - 1)
        for i, (who, hp, full) in enumerate(party):
            self.word(0xC608 + 2 * i, who)
            self.word(0xC002 + 0x40 * who, hp)
            self.word(0xC004 + 0x40 * who, full)

    def byte(self, a, v):
        self.raw[a ^ 1] = v

    def word(self, a, v):
        self.byte(a, v >> 8)
        self.byte(a + 1, v & 0xFF)

    def stand(self, spot):
        m, x, y = spot
        self.word(0xC640, m)
        self.word(0xE400, 0x14)
        self.word(0xE40A, 16 * x + 8)
        self.word(0xE40E, 16 * y + 8)

    def carry(self, who, *items, worn=()):
        self.byte(0xC027 + 0x40 * who, len(items))
        for i, item in enumerate(items):
            self.byte(0xC028 + 0x40 * who + i, item | (0x80 if item in worn else 0))

    def ask(self, window, last=1):
        self.word(0xDE04, 1)
        self.word(0xDE54, window)
        self.byte(0xDE51, last)

    @property
    def now(self):
        return memory.read(bytes(self.raw))


def test_his_place_and_everyones_health_are_read_from_memory():
    ram = Ram(spot=(9, 33, 7), party=((ROLF, 50, 80), (RUDO, 0, 90)))
    ram.carry(ROLF, 17, 42, 17, worn=(42,))
    ram.word(0xC040 * 1 + 0x40, 0x8000)                                # Rudo, poisoned before he fell
    now = ram.now
    assert now.spot == (9, 33, 7) and now.walking
    rolf, rudo = now.party
    assert (rolf.who, rolf.hp, rolf.max_hp, rolf.alive, rolf.poisoned) == (ROLF, 50, 80, True, False)
    assert rolf.spare == [17, 17] and rolf.free_slots == 13 and now.carries(17) == 2
    assert not rudo.alive and rudo.poisoned and rudo.items == ()


def test_the_scooter_is_a_place_of_its_own():
    ram = Ram(spot=(OVERWORLD, 80, 40))
    ram.byte(0xC716, 1)
    ram.word(0xC654, 16 * 30)
    ram.word(0xC656, 16 * 70)
    assert ram.now.map == OVERWORLD and ram.now.scooter == (70, 30)
    ram.word(0xC652, 1)
    ram.word(0xE40A, 16 * 70)                                            # what he rides is two cells wide and high
    ram.word(0xE40E, 16 * 30)
    assert ram.now.spot == (AFLOAT, 70, 30) and ram.now.aligned and ram.now.scooter is None


def test_the_ending_is_no_scene_and_no_fight():
    assert [Ram(mode).now.over for mode in (0, 4, ENDING, WALKING, INDOORS, BATTLE)] == [True] * 3 + [False] * 3


def test_a_dead_sound_player_is_told_from_a_paused_game():
    ram = Ram()
    assert not memory.silenced(bytes(ram.raw))
    ram.byte(0xD012, 0x38)
    assert memory.silenced(bytes(ram.raw))
    ram.word(0xF63A, 1)
    assert not memory.silenced(bytes(ram.raw))


# --- his hands on the pad, in a film ----------------------------------------------------------------------
class Film:
    """Stands in for the emulator: `scene(frame, ram)` says what the memory looks like at any frame, whatever is
    pressed. Only the menu opens when it is asked to, and only from frame `free` on."""

    def __init__(self, scene, free=0):
        self.scene, self.free, self.frame, self.menu, self.pressed = scene, free, 0, False, []

    def read_state(self):
        ram = Ram()
        self.scene(self.frame, ram)
        if self.menu:
            ram.ask(MENU)
        return SimpleNamespace(ram=bytes(ram.raw))

    def send_plan(self, plan):
        for step in plan:
            self.pressed.append(step.buttons)
            self.menu = self.menu or step.buttons == A and self.frame >= self.free
            self.frame += step.frames

    def clone_state(self):
        return self.frame, self.menu

    def restore(self, state):
        self.frame, self.menu = state

    @contextmanager
    def search_mode(self):
        pressed = len(self.pressed)
        yield
        del self.pressed[pressed:]


def hands_in(film):
    return Hands(film, None, None)


def test_the_ending_is_watched_to_the_end():
    def scene(frame, ram):
        ram.byte(0xF600, ENDING if frame < 5000 else 0)
        ram.word(0xDE04, 1)
    film = Film(scene)
    assert hands_in(film).converse().over
    assert 5000 <= film.frame < 5010 and not any(film.pressed)           # and nobody presses anything


def test_a_long_fall_isnt_over_before_he_has_landed():
    """On the way down there are moments when everything looks as if he could walk."""
    top, bottom, floors = 0x61, 0x53, 14

    def scene(frame, ram):
        floor = min(floors, frame // 86)
        ram.stand((top - floor, 34, 21) if floor < floors else (bottom, 34, 21))
        ram.word(0xF734, floor < floors and frame % 86 < 20)
    film = Film(scene, free=86 * floors)
    assert hands_in(film).step(DOWN, (bottom, 34, 21), warps=True) == ARRIVED
    assert 86 * floors <= film.frame < END_OF_FALL + 300


def test_a_dead_sound_player_is_started_again():
    def scene(frame, ram):
        ram.byte(0xD012, 0 if START in film.pressed else 0x38)
    film = Film(scene)
    assert hands_in(film).free_to_walk() and film.pressed.count(START) == 2           # pause, and go on
    film.pressed.clear()
    film.scene = lambda frame, ram: None
    assert hands_in(film).free_to_walk() and START not in film.pressed


def test_answers_in_turn_and_then_yes():
    say = in_turn(YES, NO)
    assert [say(None) for _ in range(4)] == [YES, NO, YES, YES]


def test_a_long_list_is_turned_over_to_the_page_he_wants():
    first, second = SimpleNamespace(window=WHO_USES + 1), SimpleNamespace(window=WHO_USES + 2)
    assert paged(first, 5, 8) == 5                                       # all on one page
    assert paged(first, 5, 12) == 6 and paged(first, 9, 12) == 0         # "next" is on top
    assert paged(second, 9, 12) == 2


# --- what to say and whom to take ----------------------------------------------------------------------------
def test_the_hospital_puts_the_worn_out_right_and_cures_the_poisoned():
    ram = Ram(party=((ROLF, 80, 80), (RUDO, 40, 90), (3, 70, 70)))
    ram.word(0xC000 + 0x40 * 3, 0x8000)
    ram.ask(HEAL_CURE)
    answer = lambda: Errands._hospital_answer(Errands, ram.now)
    assert Errands.hurt(ram.now) == [1, 2] and answer() == 0             # first Rudo: heal ...
    ram.word(0xC002 + 0x40 * RUDO, 90)
    assert Errands.hurt(ram.now) == [2] and answer() == 1                # ... then who is only poisoned: cure
    ram.word(0xC000 + 0x40 * 3, 0)
    assert Errands.hurt(ram.now) == [] and answer() is None
    ram.ask(YES_NO)
    assert answer() == NO                                                # "anybody else?"


def test_rolf_always_comes_nei_wont_stay_behind_and_there_is_room_for_four():
    party = lambda *who: SimpleNamespace(party=lambda: list(who))
    amy, hugh, anna = 3, 4, 5
    assert Adventure.company(party(ROLF, NEI), [RUDO], only=False) == [ROLF, RUDO, NEI]
    assert Adventure.company(party(ROLF, RUDO, amy, NEI), [hugh], only=False) == [ROLF, hugh, NEI, RUDO]
    assert Adventure.company(party(ROLF, RUDO, amy, hugh), [RUDO, anna], only=True) == [ROLF, RUDO, anna]
    assert Adventure.company(party(ROLF, NEI, hugh), [RUDO], only=True) == [ROLF, RUDO, NEI]


def test_what_a_technique_does_is_in_its_kind():
    kinds = [("hits", 0x81, 40), ("heals", 0x09, 20), ("protects", 0x14, 0)]
    for what, kind, power in kinds:
        t = Technique(1, "X", 2, power, kind)
        assert [w for w in ("hits", "heals", "protects") if getattr(t, w)] == [what]
    assert Technique(1, "X", 2, 20, 0x0C).for_everyone and not Technique(1, "X", 2, 20, 0x09).for_everyone


# --- a world of three little maps ------------------------------------------------------------------------------
FLOOR, WALL, PIT, DOOR = 0, 1, 4, 5
FLAGS = bytes({WALL: 0x0F, PIT: 0xF0, DOOR: 0xFF}.get(i, 0) for i in range(256))


class Cartridge:
    """As much of one as `World` needs. A map is rows of blocks, each four cells big."""
    sea_bed = (0x13, 1, 1)

    def __init__(self, **changes):
        self.maps = {}
        for m, rows in changes.pop("maps", {}).items():
            self.maps[m] = GameMap(
                m, DEZO_DUNGEON, 2 * len(rows[0]), 2 * len(rows), bytes(b for row in rows for b in row), FLAGS,
                False, [], [], None, (0, 0), **changes)

    def map(self, m):
        return self.maps[m]

    def size(self, kind):
        return 0


def test_a_pit_over_a_pit_drops_him_all_the_way():
    rows = {0x56: [[FLOOR, PIT]], 0x55: [[FLOOR, PIT]], 0x54: [[FLOOR, PIT]], 0x53: [[FLOOR, FLOOR]]}
    world = World(Cartridge(maps=rows, _pit=(-1, 0, 0)))
    assert world.step((0x56, 1, 0), RIGHT) == ((0x53, 2, 0), True)
    assert world.step((0x56, 0, 0), RIGHT) == ((0x56, 1, 0), False)


def test_outside_is_before_the_door_if_the_cartridge_doesnt_say():
    cartridge = Cartridge(maps={2: [[FLOOR]], OVERWORLD: [[FLOOR]], DEZOLIS: [[FLOOR]]})
    cartridge.maps[DEZOLIS].events.append(Event(5, 9, WARP, (2, 1, 1)))
    assert World(cartridge).outside(2) == (DEZOLIS, 5, 10)
    assert World(cartridge).outside(NOAH[0]) == AT_LUTZ                  # nobody walks there or back


def test_what_he_carries_decides_what_is_open_to_him():
    world, inn, temple = World(Cartridge()), Step(UP, None, door="a hospital"), Step(UP, (0x53, 1, 1), 5, True)
    town, ice, aboard = (TOWNS[1][0], 1, 1), (DEZOLIS, 1, 1), (NOAH[1], 1, 1)
    world._known.update({town: (inn,), ice: (temple,), aboard: ()})
    assert not world.steps_from(town) and not world.steps_from(ice) and not world.steps_from(aboard)
    world.understood = world.sees_temples = world.has_sword = True
    assert world.steps_from(town) == (inn,) and world.steps_from(ice) == (temple,)
    assert [(s.way, s.to) for s in world.steps_from(aboard)] == [(Charm(NEISWORD), AT_LUTZ)]


def test_beside_something_is_never_on_it():
    world = World(Cartridge(maps={7: [[FLOOR, FLOOR], [FLOOR, FLOOR]]}))
    assert world.beside(7, [(1, 1), (2, 1)]) == {
        (7, 1, 0): DOWN, (7, 2, 0): DOWN, (7, 0, 1): RIGHT, (7, 3, 1): (-1, 0), (7, 1, 2): UP, (7, 2, 2): UP}


def test_what_blocks_the_way_until_it_is_beaten_counts_as_a_door():
    chest = 0x39
    assert Thing(chest, DARK_FORCE, 0, 0).is_door and not Thing(chest, 0x20F, 0, 0).is_door
    assert Thing(chest, 0x20F, 0, 0).is_chest and not Thing(chest, DARK_FORCE, 0, 0).is_chest


# --- the user's own cartridge ----------------------------------------------------------------------------------
cartridge = pytest.mark.skipif(not (Rom.available() and lore.GUIDE.exists()), reason="no cartridge, or no guide")


@pytest.fixture(scope="module")
def grown_up():
    """The world for somebody who has everything that opens a way."""
    world = World(Rom.load())
    world.understood = world.sees_temples = world.has_sword = True
    world.waits_at = (AFLOAT, 89, 115)
    world.passages = world.goes(range(13), flies=True)
    return world


@cartridge
def test_everywhere_the_guide_sends_him_he_can_get_to_and_back_from(grown_up):
    world, rom = grown_up, grown_up.rom
    paseo = world.map(lore.PASEO).way_out
    reached = world.reach(paseo)
    comes_from = {}
    for spot in reached:
        for step in world.steps_from(spot):
            comes_from.setdefault(step.to, []).append(spot)
            if spot[0] == AFLOAT and not step.warps:                     # the scooter waits where he gets off it
                comes_from.setdefault(spot, []).append(step.to)
    home, queue = {paseo}, [paseo]
    for spot in queue:
        for before in comes_from.get(spot, ()):
            if before not in home:
                home.add(before)
                queue.append(before)
    assert not set(reached) - home                                       # no place to be stuck in

    maps, places, chests = {spot[0] for spot in reached}, 0, 0
    for o in lore.objectives(rom):
        if o.place is None:
            continue
        floors = lore.DUNGEONS[o.place] if isinstance(o.place, str) else {"": (o.place,)}
        rooms = [m for floor in floors.values() for m in floor]
        assert set(rooms) & maps, o.place
        places += 1
        for f in o.finds:
            held = [(m, t) for m in floors.get(f.floor, rooms) for t in world.map(m).chests
                    if (holds := rom.treasure(t.chest)).item == f.thing or f.thing is None and holds.money == f.money]
            if held:                                                     # the rest somebody has on them
                chests += 1
                assert any(s in home for m, t in held for s in world.beside(m, world.cells(t))), (o.place, f)
    assert places > 200 and chests > 80


@cartridge
def test_the_guide_leads_from_the_first_town_to_the_last_boss():
    rom = Rom.load()
    todo = lore.objectives(rom)
    assert todo[0].place == lore.PASEO and todo[-1].place == "noah"
    assert [b.lower() for b in todo[-1].bosses] == ["dark force", "mother brain"]
    assert {b.lower() for o in todo for b in o.bosses} >= set(lore.BOSSES)
    found = {f.thing for o in todo if o.kind == EXPLORE for f in o.finds}
    nei_things = {i for i, item in enumerate(rom.items) if item.name.startswith("NEI") and i != NEISWORD}
    assert len(nei_things) == 8 and nei_things <= found                  # without all of them there is no ending


@cartridge
def test_nobody_gets_past_dark_force(grown_up):
    world, (lower, upper) = grown_up, NOAH
    ends = {(upper, *cell) for t in world.map(upper).things if t.id == MOTHER_BRAIN for cell in world.cells(t)}
    gate = {spot for spot, t in world.doors.items() if t.id == DARK_FORCE}
    assert ends and gate
    before = {(m, x, y + 1) for m, x, y in ends}
    assert world.route(AT_LUTZ, lambda s: s in before, avoid=gate) is None
    route = world.route(AT_LUTZ, lambda s: s in before)
    assert route.legs[0].spot[0] == lower and gate & {leg.spot for leg in route.legs}
    back = world.route(route.legs[-1].spot, door=lambda e: e.kind == HOSPITAL)
    assert back.legs[0].spot == AT_LUTZ and back.legs[-1].spot[0] in TOWNS[1]


@cartridge
def test_he_plays_the_beginning(tmp_path):
    """The real game for a few seconds: shopping, dressing, fighting till he is stronger, and a night's rest."""
    from billy.games.psii.game import PsiiGame

    knife = next(i for i, item in enumerate(Rom.load().items) if item.name == "KNIFE")
    todo = [Objective(BUY, lore.PASEO, (NEI,), knife, line=1), Objective(TRAIN, lore.PASEO, (ROLF,), 2, line=2),
            Objective(REST, lore.PASEO, line=3)]
    session = PsiiGame().system.connect()
    try:
        session.wait_until_live()
        billy = Adventure(session, tmp_path, say=lambda _: None, todo=todo)
        began = billy.hands.now()
        assert billy.play() and billy.journal.playthrough == 2
        now = billy.hands.now()
        assert billy.level(ROLF) == 2 and billy.rested() and began.member(ROLF).level == 1
        assert now.spot[0] == lore.PASEO and billy.battles > 1 and billy.knows(now.member(ROLF)).count(MUSIK) == 0
        assert (tmp_path / "journal.json").exists()
    finally:
        session.close()
