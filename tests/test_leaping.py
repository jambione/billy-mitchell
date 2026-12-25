"""Running, jumping, crossing the land, hunting and fighting, in a world nobody has seen (`toy_leaper.py`)."""
import pytest

import toy_leaper as toy
from billy.skills import Stuck
from billy.skills.duelling import Beaten
from billy.skills.footing import FALLING
from billy.skills.leaping import HALFWAY, Style, _Point
from billy.skills.rehearsing import Copies
from billy.skills.ways import ByHeart, Step, Ways


@pytest.fixture(scope="module")
def copies():
    c = Copies(toy.open_copy, workers=4, racing=True)
    yield c
    c.close()


def way_to(p, letter, *ways):
    """The aim of getting to a place with a name, as `cross_to` would set it, when he knows these ways by heart."""
    now, spots, known = p.look(), p.game.world.named[letter], ByHeart()
    for steps in ways:
        known.learn([steps])
    return p.toward(p.far_from(spots, now), toy.At(tuple(spots)), now, known=known)


# --- the map -------------------------------------------------------------------------------------------------
def test_the_map_knows_what_is_too_high_and_where_he_falls():
    g = toy.Ground(toy.World(toy.CAVE))
    (star,), (start,), (ledge,) = (g.world.named[c] for c in "*oa")
    far = g.distances([star])
    assert far.get(ledge, g.jumping) is not None                            # from ledge to ledge
    assert g.distances([ledge]).get((14, 12), g.jumping) is None            # nobody comes out of the pit again
    down, up = g.distances([start]).get(star, g.jumping), far.get(start, g.jumping)
    assert down is not None and up is not None and down != up               # up there and down again are two ways
    high = toy.Ground(toy.World([row.replace("a", ".") for row in toy.CAVE[:7]] + ["#" + "." * 38 + "#"] * 3 + toy.CAVE[-3:]))
    assert high.distances([star]).get(start, high.jumping) is None          # without the ledges it is out of reach


def test_the_way_on_the_map_leads_there_and_no_jump_is_higher_than_he_can():
    g = toy.Ground(toy.World(toy.CAVE))
    (star,), (start,) = g.world.named["*"], g.world.named["o"]
    way = g.distances([star]).way(start, g.jumping)
    assert way[0][0] == start and way[-1][0] == star
    ground = start[1]
    for (x, y), _ in way:
        ground = y if g.world.solid(x, y + 1) else ground                   # where he stood last
        assert ground - y <= g.rise


def test_with_a_limit_the_map_only_looks_as_far_as_that():
    g = toy.Ground(toy.World(toy.CAVE))
    (star,), (start,) = g.world.named["*"], g.world.named["o"]
    whole = g.distances([star]).get(start, g.jumping)
    assert g.distances([star], within=whole / 2).get(start, g.jumping) is None
    assert g.distances([star], here=start).get(start, g.jumping) == whole


# --- running and jumping --------------------------------------------------------------------------------------
def test_he_gets_across_the_cave_unhurt():
    p = toy.Leaper()
    now = p.go("c")
    assert now.tile == p.game.world.named["c"][0] and now.health == 20


def test_he_gets_up_to_the_ledges():
    p = toy.Leaper()
    assert p.go("*").got == ((29, 3),)


def test_what_cant_be_reached_is_said_so():
    p = toy.Leaper(toy.Game([row.replace("##", "..") if 3 < i < 8 else row for i, row in enumerate(toy.CAVE)]))
    with pytest.raises(Stuck, match="no way to the star on the map"):
        p.go("*", "to the star")
    p = toy.Leaper()
    with pytest.raises(Stuck, match="can't find a way there"):
        p.go("c", limit=3)


def test_searching_leaves_the_game_as_it_was():
    p = toy.Leaper()
    before = p.game.save()
    take = p.work_out(way_to(p, "a"))
    assert p.game.save() == before and p.game.pressed == []
    p.do(take)
    assert p.game.save() == take.state and p.game.pressed == take.pressed


def test_in_a_hurry_he_wont_take_longer_than_asked():
    p = toy.Leaper()
    aim = way_to(p, "a")
    cost = p.work_out(aim).line
    assert p.work_out(aim, at_most=cost / 2) is None
    better = p.work_out(aim, at_most=cost)
    assert better is None or better.line < cost


def test_if_he_doesnt_get_all_the_way_he_goes_part_of_it():
    p = toy.Leaper()
    aim = way_to(p, "c")
    assert p.work_out(aim, limit=10) is None                                # so near it isn't worth while
    take = p.work_out(aim, limit=120)
    assert take.line >= HALFWAY and p.can_pause(take.outcome)
    assert p.frames_to(aim.far, take.outcome) < p.frames_to(aim.far, p.look())
    assert p.go("c", limit=120).tile == p.game.world.named["c"][0]          # and gets there bit by bit


def test_a_long_way_he_goes_a_leg_at_a_time():
    p = toy.Leaper()
    p.a_leg, legs, do = 80.0, [], p.do
    p.do = lambda take: (legs.append(take), do(take))[1]
    assert p.go("c").tile == p.game.world.named["c"][0]
    assert len(legs) > 1 and all(p.can_pause(leg.outcome) for leg in legs)


# --- a way he knows by heart ----------------------------------------------------------------------------------
def test_a_way_he_has_gone_before_he_goes_again_at_once():
    p = toy.Leaper()
    aim = way_to(p, "*")
    first, tries = p.work_out(aim), p.tries
    assert first.steps[0].left == first.line and [s.left for s in first.steps] == sorted(
        (s.left for s in first.steps), reverse=True)
    p.tries = 0
    again = p.work_out(way_to(p, "*", first.steps))
    assert again.line <= first.line and p.tries < tries / 2


def test_he_follows_it_from_wherever_he_comes_across_it():
    p = toy.Leaper()
    whole = p.work_out(way_to(p, "*"))
    p.game.do((16, toy.LEFT))                                               # he starts from somewhere else this time
    alone, p.tries = p.work_out(way_to(p, "*")), 0
    known = p.work_out(way_to(p, "*", whole.steps))
    assert known.outcome.got == alone.outcome.got and known.line <= 1.1 * alone.line


def test_what_comes_in_his_way_he_gets_round_and_then_goes_on_with_it():
    p = toy.Leaper()
    steps = p.work_out(way_to(p, "c")).steps
    p.game.s["bugs"] = [(x - 60, y, going) for x, y, going in p.game.s["bugs"]]            # they are elsewhere today
    take = p.work_out(way_to(p, "c", steps))
    assert take.outcome.tile == p.game.world.named["c"][0] and take.outcome.health == 20


def test_round_after_round_he_gets_quicker_and_never_slower():
    p = toy.Leaper()
    costs, trails = [], []
    for _ in range(5):
        take = p.work_out(way_to(p, "*", *trails))
        costs.append(take.line)
        trails.append(take.steps)
    assert costs == sorted(costs, reverse=True)


def test_a_long_way_never_gets_longer_either():
    """Quicker at first is no use if it leads him into somebody's arms later on."""
    p = toy.Leaper()
    p.a_leg, p.ways, start, took = 80.0, Ways(), p.game.save(), []
    for _ in range(6):
        p.game.load(start)
        assert p.go("c", goal="to the far side").health == 20
        took.append(p.game.s["frame"])
    assert took == sorted(took, reverse=True) and p.ways.to("to the far side")


def test_before_he_relies_on_the_rest_of_a_way_he_sees_it_through():
    p = toy.Leaper()
    aim = way_to(p, "c")
    first = p.work_out(aim)
    known = ByHeart(first.steps)
    judge = aim.judge(p, p.look())
    start = _Point(p.look(), p.game.save(), 0, [], None)
    pressed = len(p.game.pressed)
    assert p._see_through(start, known, judge) == first.line and len(p.game.pressed) == pressed
    p.game.load(start.state)
    x, y, _ = first.steps[len(first.steps) // 2].stance                     # these are in pairs of pixels
    p.game.s["bugs"] = [(2 * x, 2 * y + 1, 0)]                              # right in his way
    assert p._see_through(start._replace(state=p.game.save(), now=p.look()), known, judge) > first.line
    assert p._see_through(start, ByHeart(first.steps[:4]), judge) == float("inf")            # he only knows how it begins


def test_a_way_that_leads_round_in_circles_doesnt_keep_him_for_ever():
    """Two ways he knows can be put together into one that never gets there."""
    p, start = toy.Leaper(), toy.Leaper().look()
    here = p.stance(start)
    there = p.stance(p.move(toy.RIGHT, start))
    assert p.stance(p.move(toy.LEFT, p.look())) == here
    circle, p = ByHeart([Step(here, toy.RIGHT, 500.0, there), Step(there, toy.LEFT, 400.0, here)]), toy.Leaper()
    aim = way_to(p, "*")
    p.tries = 0
    assert p._see_through(_Point(start, p.game.save(), 0, [], None), circle, aim.judge(p, start)) == float("inf")
    assert p.tries < 200


# --- several at once ------------------------------------------------------------------------------------------
def test_racing_each_goes_about_it_in_its_own_way_and_the_cheapest_counts(copies):
    p = toy.Leaper(copies=copies)
    alone = toy.Leaper()
    aim = way_to(p, "*")
    take = p.work_out(aim)
    assert take.outcome.got == ((29, 3),) and p.game.pressed == []
    assert take.line <= alone.work_out(aim).line
    p.do(take)
    assert p.look() == take.outcome


def test_a_race_that_nobody_can_win_ends_too(copies):
    p = toy.Leaper(copies=copies)
    aim = way_to(p, "*")
    assert p.work_out(aim, at_most=10.0) is None


def test_after_the_first_the_others_have_a_moment_to_do_better(copies):
    p = toy.Leaper(copies=copies)
    got = copies.race(p.game.save(), "search", (way_to(p, "*"), 10**9, float("inf")), [Style(5), Style(1.01, 0, 0, 1)], 0.0, 0.5)
    assert got and len(got) <= 2                                            # though the limit is far away


def test_if_the_copies_dont_work_he_goes_on_alone():
    broken = Copies(int, workers=2, racing=True)
    p = toy.Leaper(copies=broken)
    assert p.go("a").tile == p.game.world.named["a"][0]
    assert not broken


# --- hunting and fighting --------------------------------------------------------------------------------------
def test_he_hunts_until_he_has_what_he_wants():
    p = toy.Leaper(toy.Game(toy.YARD))
    assert p.hunt(2) and p.look().coins == 2 and p.look().health >= 18


def test_where_nobody_is_left_there_is_nothing_to_hunt():
    p = toy.Leaper(toy.Game(toy.YARD))
    assert not p.hunt(9, limit=2000) and p.look().coins <= 3


def test_he_beats_who_is_big_and_hits_back():
    p = toy.Leaper(toy.Game(toy.SHRINE))
    now = p.beat("S", "to beat the statue")
    assert now.statue == 0 and now.health >= 10


def test_and_better_with_several_at_it(copies):
    p = toy.Leaper(toy.Game(toy.SHRINE), copies)
    take = p.work_out(Beaten("S"))
    assert take.outcome.statue == 0 and take.outcome.health >= 16


def test_whoever_cant_be_beaten_is_left_alone():
    p = toy.Leaper(toy.Game(toy.SHRINE))
    p.game.s["statue"] = 10**6
    with pytest.raises(Stuck, match="to beat the statue"):
        p.beat("S", "to beat the statue", limit=300)


def test_how_much_of_a_jump_is_left_counts():
    p = toy.Leaper()
    p.game.do((1, toy.JUMP))
    levels = [next(iter(p.spots(p.look())))[1]]
    while not p.look().grounded:
        p.game.do((1, toy.JUMP))
        levels.append(next(iter(p.spots(p.look())))[1])
    assert levels[0] > FALLING and min(levels) == FALLING and levels[-1] == toy.Ground.rise + FALLING
