"""Zelda adapter — boots and is controllable via the top-down reflex.

Requires the Zelda ROM to be present in stable-retro's experimental integration
(user-supplied ROM, copyright). Skips cleanly when the integration isn't available.
"""
import os
import sys
from collections import deque

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from billy.games.zelda import ZeldaGame  # noqa: E402
from billy.games.zelda.curiosity import (
    cave_approach_button,
    curious_exit,
    needs_cave_approach,
    requires_start_cave_inspection,
)  # noqa: E402
from billy.games.zelda.vision import detect_cave_mouths  # noqa: E402
from billy.games.zelda.explore import pick_explore_direction  # noqa: E402
from billy.games.zelda.hazard_hooks import ZeldaHazardHooks  # noqa: E402
from billy.games.zelda.perception import build_scene  # noqa: E402
from billy.games.zelda.reflex import ZeldaReflex  # noqa: E402
from billy.games.zelda.start_cave import INTERIOR_PLAN  # noqa: E402
from billy.knowledge.cache import CacheEntry  # noqa: E402
from billy.games.zelda.walkthrough import (
    LEVEL_1_SCREEN,
    SEA_EAST_SCREEN,
    current_phase,
    grid_to_screen,
)  # noqa: E402
from billy.systems.nes import controller as c  # noqa: E402


def _has_rom() -> bool:
    try:
        import warnings
        warnings.filterwarnings("ignore")
        import stable_retro as retro
        from stable_retro.data import Integrations
        env = retro.make("LegendOfZeldaPRG0-Nes", render_mode="rgb_array",
                         inttype=Integrations.EXPERIMENTAL)
        env.close()
        return True
    except Exception:
        return False


def test_zelda_level_semantics():
    game = ZeldaGame()
    ow = ("overworld", 119)
    ow2 = ("overworld", 120)
    dg = ("dungeon-1", 0)
    assert not game.level_cleared(ow, ow2)
    assert game.screen_changed(ow, ow2)
    assert game.level_cleared(ow, dg)
    assert not game.search_area_advance(ow, ow2)


def test_walkthrough_grid_mapping():
    assert grid_to_screen(8, 8) == 119
    assert grid_to_screen(16, 8) == SEA_EAST_SCREEN
    assert grid_to_screen(8, 4) == LEVEL_1_SCREEN


def test_explore_anti_oscillation():
    """Prefer unvisited east over backtracking west."""
    visited = {119, 120}
    btn, label, dest = pick_explore_direction(
        120, visited, recent=deque([119, 120]), sword_level=1)
    assert dest != 119


def test_explore_start_cave_before_sword():
    btn, label, dest = pick_explore_direction(
        119, {119}, sword_level=0, link_x=120, link_y=141)
    assert dest == 119
    assert btn in (c.LEFT, c.UP)
    assert "inspect" in label or "walkthrough" in label


def test_explore_east_after_sword():
    btn, label, dest = pick_explore_direction(
        119, {119}, sword_level=1, link_x=120, link_y=141)
    assert btn == c.RIGHT and dest == 120
    assert "east" in label


def test_curiosity_start_screen_targets_nw_cave():
    curious = curious_exit(119, {119}, sword_level=0, link_x=120, link_y=141)
    assert curious is not None
    btn, label, dest = curious
    assert dest == 119
    assert btn in (c.LEFT, c.UP)


def test_start_screen_wont_wander_before_sword():
    assert requires_start_cave_inspection(119, {119}, sword_level=0)
    assert not requires_start_cave_inspection(119, {119}, sword_level=1)
    btn, label, dest = pick_explore_direction(
        119, {119}, sword_level=0, link_x=120, link_y=141)
    assert dest == 119
    btn2, _, dest2 = pick_explore_direction(
        119, {119}, sword_level=1, link_x=120, link_y=141)
    assert dest2 == 120


def test_curiosity_continues_north_through_cave_chain():
    btn, label, dest = pick_explore_direction(
        103, {119, 103}, sword_level=1, max_hearts=5)
    assert btn == c.UP and dest == 87
    assert "curious" in label or "walkthrough" in label


def test_cave_approach_when_far_from_mouth():
    assert needs_cave_approach(119, 120, 141)
    approach = cave_approach_button(119, 120, 141)
    assert approach is not None
    btn, note = approach
    assert btn in (c.LEFT, c.UP)
    assert "inspect-cave-approach" in note
    assert not needs_cave_approach(119, 65, 85)


def test_vision_detects_nw_black_square_cave():
    import numpy as np
    frame = np.full((224, 240, 3), 180, dtype=np.uint8)
    # NW cave mouth (16×16) — tile column 3, row 4
    frame[64:80, 48:64] = 0
    mouths = detect_cave_mouths(frame)
    assert mouths
    x, y = mouths[0]
    assert x < 100
    assert 60 <= y <= 90


def test_curious_exit_prefers_visible_black_square_cave():
    curious = curious_exit(
        119, {119}, cave_mouths=((60, 76),), sword_level=1, link_x=120, link_y=141)
    assert curious is not None
    btn, label, dest = curious
    assert btn == c.RIGHT and dest == 120


def test_objective_score_weights_exploration():
    ram = bytearray(0x800)
    ram[112] = 100
    ram[132] = 141
    ram[18] = 5
    ram[16] = 0
    ram[235] = 119
    ram[1647] = 0x22
    ram[1645] = 5
    ram[1649] = 1
    ram[1623] = 1
    ram[1569] = 119
    ram[1570] = 120
    s = build_scene(bytes(ram))
    base = s.objective_score()
    ram[1571] = 135
    s2 = build_scene(bytes(ram))
    assert s2.objective_score() > base


def test_a_scroll_is_one_change_of_screen():
    # For half a second of every scroll the room number goes back to the old room. Taken at its word,
    # Billy had "come back to #121", and began the line he'd been shown there all over again, for ever.
    def seen(mode, room, coming):
        ram = bytearray(0x800)
        ram[112], ram[132], ram[18], ram[235], ram[236] = 240, 133, mode, room, coming
        return build_scene(bytes(ram)).map_location
    crossing = [(5, 121, 121), (7, 121, 121), (7, 122, 122), (7, 121, 122), (7, 122, 122), (5, 122, 122)]
    assert [seen(*frame) for frame in crossing] == [121, 121, 122, 122, 122, 122]


def test_observe_monotone_progress_survives_knockback():
    """Combat knockback drops link_x; progress must not shrink on the same screen."""
    game = ZeldaGame()

    def ram_at(link_x: int) -> bytearray:
        ram = bytearray(0x800)
        ram[112] = link_x
        ram[132] = 141
        ram[18] = 5
        ram[16] = 0
        ram[235] = 124
        ram[1647] = 0x22
        ram[1645] = 5
        ram[1649] = 1
        ram[1623] = 1
        ram[1569] = 124
        ram[1570] = 125
        ram[1571] = 126
        return ram

    peak = game.observe(0, bytes(ram_at(220)))
    knocked = game.observe(1, bytes(ram_at(180)))
    assert peak.progress > knocked.raw.objective_score()
    assert knocked.progress == peak.progress
    assert knocked.level_key == ("overworld", 124)

    new_screen = bytearray(ram_at(40))
    new_screen[235] = 125
    new_screen[1569] = 125
    advanced = game.observe(2, bytes(new_screen))
    assert advanced.level_key == ("overworld", 125)
    assert advanced.progress >= advanced.raw.objective_score()


def test_cave_interior_reflex_emits_contiguous_plan():
    """Pre-sword cave interior must commit the full ROM macro, not one step per tick."""
    reflex = ZeldaReflex()
    ram = bytearray(0x800)
    ram[18] = 11
    ram[16] = 0
    ram[235] = 119
    ram[1647] = 0x22
    ram[112] = 112
    ram[132] = 210
    ram[1623] = 0
    scene = build_scene(bytes(ram))
    from billy.abstractions import Observation
    obs = Observation(
        frame=1, progress=scene.objective_score(), score=0,
        level_label=scene.room_label, level_key=("overworld", 119),
        dead=False, summary="", ascii_map="", raw=scene, elevation=scene.link_y)
    reflex.reset(obs)
    decision = reflex.step(obs)
    assert decision.plan == INTERIOR_PLAN
    assert len(decision.plan) > 1
    assert "full" in decision.note


def test_post_sword_phase_advances_to_east_to_sea():
    assert current_phase(
        map_location=119, sword_level=1, max_hearts=3,
        visited={119}, in_cave=False) == "east_to_sea"


def test_stale_cache_allows_cave_macro_replay_in_cave():
    hooks = ZeldaHazardHooks()
    ram = bytearray(0x800)
    ram[18] = 11
    ram[16] = 0
    ram[235] = 119
    ram[1647] = 0x22
    ram[112] = 112
    ram[132] = 210
    ram[1623] = 0
    scene = build_scene(bytes(ram))
    from billy.abstractions import Observation
    obs = Observation(
        frame=1, progress=500, score=0, level_label=scene.room_label,
        level_key=("overworld", 119), dead=False, summary="", ascii_map="",
        raw=scene, elevation=scene.link_y)
    cached = CacheEntry(plan=INTERIOR_PLAN, reach_after=1500)
    assert not hooks.stale_cache(obs, cached)


def test_stale_cache_stales_macro_on_pre_sword_overworld():
    hooks = ZeldaHazardHooks()
    ram = bytearray(0x800)
    ram[18] = 5
    ram[16] = 0
    ram[235] = 119
    ram[1647] = 0x22
    ram[112] = 120
    ram[132] = 141
    ram[1623] = 0
    scene = build_scene(bytes(ram))
    from billy.abstractions import Observation
    obs = Observation(
        frame=1, progress=500, score=0, level_label=scene.room_label,
        level_key=("overworld", 119), dead=False, summary="", ascii_map="",
        raw=scene, elevation=scene.link_y)
    cached = CacheEntry(plan=INTERIOR_PLAN, reach_after=1500)
    assert hooks.stale_cache(obs, cached)


def test_zelda_stale_cache_before_sword():
    hooks = ZeldaHazardHooks()
    ram = bytearray(0x800)
    ram[18] = 5
    ram[16] = 0
    ram[235] = 119
    ram[1647] = 0x22
    ram[112] = 120
    ram[132] = 141
    scene = build_scene(bytes(ram))
    from billy.abstractions import Observation, Step
    from billy.knowledge.cache import CacheEntry
    obs = Observation(
        frame=1, progress=500, score=0, level_label=scene.room_label,
        level_key=("overworld", 119), dead=False, summary="", ascii_map="",
        raw=scene, elevation=scene.link_y)
    cached = CacheEntry(plan=[Step(8, c.LEFT)], reach_after=600)
    assert hooks.stale_cache(obs, cached)
    ram[1623] = 1
    scene2 = build_scene(bytes(ram))
    obs2 = Observation(
        frame=1, progress=1500, score=0, level_label=scene2.room_label,
        level_key=("overworld", 119), dead=False, summary="", ascii_map="",
        raw=scene2, elevation=scene2.link_y)
    # Short partial plans stay stale post-sword (edge ping-pong guard).
    assert hooks.stale_cache(obs2, cached)
    ram[18] = 11
    scene3 = build_scene(bytes(ram))
    obs3 = Observation(
        frame=1, progress=1500, score=0, level_label=scene3.room_label,
        level_key=("overworld", 119), dead=False, summary="", ascii_map="",
        raw=scene3, elevation=scene3.link_y)
    assert hooks.stale_cache(obs3, cached)


def test_zelda_hazard_hooks_combat_zone():
    hooks = ZeldaHazardHooks()
    ram = bytearray(0x800)
    ram[18] = 5
    ram[16] = 0
    ram[235] = 119
    ram[1647] = 0x22
    ram[113] = 140
    ram[133] = 140
    ram[848] = 1
    scene = build_scene(bytes(ram))
    from billy.abstractions import Observation
    obs = Observation(
        frame=1, progress=500, score=0, level_label=scene.room_label,
        level_key=("overworld", 119), dead=False, summary="", ascii_map="",
        raw=scene, elevation=scene.link_y)
    assert hooks.in_special_zone(obs)
    assert hooks.stall_break_exempt(obs)


def test_zelda_perception_ignores_phantom_enemy_slots():
    """Slots with stale x/y but enemy_type=0 must not count as on-screen enemies."""
    ram = bytearray(0x800)
    ram[18] = 5
    ram[16] = 0
    ram[235] = 103
    ram[1647] = 0x22
    ram[113] = 112
    ram[133] = 125
    ram[848] = 0
    ram[114] = 140
    ram[134] = 140
    ram[849] = 7
    scene = build_scene(bytes(ram))
    assert scene.enemy_count() == 1
    assert scene.enemies[0].enemy_type == 7


def test_zelda_perception_reads_ground_items():
    ram = bytearray(0x800)
    ram[18] = 11
    ram[16] = 0
    ram[235] = 119
    ram[1647] = 0x22
    ram[113] = 120
    ram[133] = 128
    ram[173] = 2
    ram[112] = 112
    ram[132] = 140
    scene = build_scene(bytes(ram))
    assert scene.item_count() == 1
    assert scene.items[0].x == 120
    assert scene.enemy_count() == 0
    near = scene.nearest_ground_item()
    assert near is not None
    dx, dy, item = near
    assert item.item_type == 2


def test_zelda_perception_decodes_start_state():
    ram = bytearray(0x800)
    ram[112] = 120
    ram[132] = 141
    ram[18] = 5
    ram[16] = 0
    ram[235] = 119
    ram[1647] = 0x22
    ram[1645] = 12
    ram[1569] = 119
    scene = build_scene(bytes(ram), frame=1)
    assert scene.in_play
    assert scene.link_x == 120
    assert scene.health == 2
    assert scene.max_hearts == 3
    assert scene.rupees == 12
    assert scene.room_label == "overworld #119"


@pytest.mark.skipif(not _has_rom(), reason="Zelda ROM not in stable-retro experimental integration")
def test_zelda_boots_and_advances():
    game = ZeldaGame()
    assert game.RETRO_GAME == "LegendOfZeldaPRG0-Nes"
    session = game.system.connect()
    session.wait_until_live()
    obs = game.boot(session)
    assert "overworld" in obs.level_label
    assert obs.progress > 0 and not obs.dead
    from billy.games.zelda.reflex import ZeldaReflex
    assert isinstance(game.make_reflex(), ZeldaReflex)
    session.close()

def test_combat_credit_banks_kills_and_room_clear():
    """Fighting must BE progress: kills and clearing a populated screen raise progress even
    though Link's position never changes — this is what lets a human fight demo bank and
    learn-from-death optimise on combat-walled screens (the #121 wall)."""
    game = ZeldaGame()

    def ram_with_enemies(n: int) -> bytes:
        ram = bytearray(0x800)
        ram[112], ram[132] = 120, 141        # Link fixed in place the whole fight
        ram[18], ram[16], ram[235] = 5, 0, 121
        ram[1647] = 0x22
        ram[1569] = 121
        for i in range(n):
            ram[848 + i] = 0x0B              # live enemy slots
            ram[113 + i] = 80 + 16 * i
            ram[133 + i] = 120
        return bytes(ram)

    three = game.observe(0, ram_with_enemies(3))
    one_killed = game.observe(1, ram_with_enemies(2))
    assert one_killed.progress >= three.progress + ZeldaGame.KILL_CREDIT
    cleared = game.observe(2, ram_with_enemies(0))
    assert cleared.progress >= one_killed.progress + ZeldaGame.KILL_CREDIT + \
        ZeldaGame.ROOM_CLEAR_BONUS - ZeldaGame.KILL_CREDIT  # 3rd kill + clear bonus
    # Monotone: respawn-flicker back to 1 enemy must not shrink progress.
    flicker = game.observe(3, ram_with_enemies(1))
    assert flicker.progress == cleared.progress


def test_combat_credit_resets_on_new_screen():
    game = ZeldaGame()

    def ram_at(screen: int, enemies: int) -> bytes:
        ram = bytearray(0x800)
        ram[112], ram[132] = 120, 141
        ram[18], ram[16], ram[235] = 5, 0, screen
        ram[1647] = 0x22
        ram[1569] = screen
        for i in range(enemies):
            ram[848 + i] = 0x0B
            ram[113 + i] = 80 + 16 * i
            ram[133 + i] = 120
        return bytes(ram)

    game.observe(0, ram_at(121, 3))
    game.observe(1, ram_at(121, 0))          # cleared screen 121
    fresh = game.observe(2, ram_at(122, 4))  # walk into a NEW populated screen
    # No stale clear-bonus or kill credit may leak into the new screen's baseline.
    assert fresh.raw.enemy_count() == 4
    assert game._kills_credit == 0 and game._screen_enemy_hi == 4


def test_guide_query_speaks_walkthrough_language_in_dungeons():
    """Retrieval needs shared vocabulary: inside a dungeon the query must say what the FAQ
    says ("Level One", "kill all the enemies", "drop a key"), not just telemetry."""
    game = ZeldaGame()
    ram = bytearray(0x800)
    ram[112], ram[132] = 120, 141
    ram[18], ram[16], ram[235] = 9, 1, 114     # dungeon mode, level 1, room 114
    ram[1647] = 0x22
    for i in range(3):
        ram[848 + i] = 0x2A
        ram[113 + i] = 80 + 16 * i
        ram[133 + i] = 120
    obs = game.observe(0, bytes(ram))
    q = game.guide_query(obs)
    assert "Level One" in q and "kill all the enemies" in q and "drop a key" in q
    assert obs.summary in q                    # telemetry still included for tie-breaks
    # Overworld keeps the plain summary (overworld retrieval already worked).
    ow = bytearray(0x800)
    ow[112], ow[132] = 120, 141
    ow[18], ow[16], ow[235] = 5, 0, 119
    ow[1647] = 0x22
    obs_ow = game.observe(1, bytes(ow))
    assert game.guide_query(obs_ow) == obs_ow.summary
