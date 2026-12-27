"""Billy's skills on a game they know nothing about (`toy_rpg.py`)."""
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

import toy_leaper
import toy_room
import toy_rpg as toy
import toy_vault
import toy_workshop
from billy.knowledge.objectives import BUY, EXPLORE, GET, GIVE, GO, JOIN, REST, TRAIN, Boss, Find, Objective
from billy.skills import NeedsHelp, Skill, Stuck, TheEnd, Weary, WipedOut, know_how, report, training
from billy.skills.exploring import Lead
from billy.skills.journal import Journal, Notes
from billy.skills.rehearsing import MODEST, Copies
from billy.skills.strategy import Strategy, Stretch
from billy.skills.training import LONG, TASTE, Foes, Ground
from test_unlocking import House
from billy.skills.wayfinding import Charm, Passage, Swap


def play(folder, cls=toy.Player, **kw):
    p = cls(folder, **kw)
    assert p.play()
    return p


# --- the skills themselves ----------------------------------------------------------------------------------
def test_a_new_game_gets_every_skill_by_filling_in_what_they_need():
    names = [s.name for s in know_how()]
    assert names == sorted(set(names), key=names.index) and len(names) == 20
    mine = (toy.World, toy.Fighter, toy.Player, toy_leaper.Leaper, toy_room.Swordsman,
            toy_workshop.Handyman, toy_vault.Burglar, House)
    assert all(any(issubclass(c, s) for c in mine) for s in know_how())


def test_a_game_that_leaves_something_out_is_told_what():
    class Half(toy.Player):
        rest = Skill.about              # stands in for "not written yet"
    Half.__abstractmethods__ = frozenset({"rest"})
    with pytest.raises(TypeError, match="rest"):
        Half("nowhere")


def test_the_skills_can_be_listed_with_the_games_that_have_them():
    text = report({"toy": (toy.World, toy.Player)})
    assert "follow a guide" in text and "used in: toy" in text
    assert "rehearse" in text and "used in: no game yet" in text


# --- finding the way and getting there ----------------------------------------------------------------------
def test_a_route_goes_round_what_hurts_and_into_the_right_door():
    w, thorns = toy.World(), ("cave", 4, 1)

    def across(avoid=()):
        return [leg.spot for leg in w.route(("cave", 3, 1), lambda s: s == ("cave", 5, 1), avoid=avoid).legs]
    assert thorns not in across() and len(across()) == 8
    assert thorns in across(avoid={("cave", 4, 4)})                     # now they are the only way
    route = w.route(("moor", 1, 1), door=lambda d: d == "S")
    assert route.door[0] == "S" and route.legs[-1].spot in {("village", 6, 1), ("village", 7, 2)}


def test_a_place_that_cant_be_reached_is_said_so(tmp_path):
    p = toy.Player(tmp_path)
    with pytest.raises(Stuck, match="no way to the moon"):
        p.go(goal=lambda s: s[0] == "moon", what="the moon")


def test_somebody_in_the_road_is_walked_round(tmp_path):
    p = toy.Player(tmp_path)
    p.s["at"], p.s["walker"] = ("village", 3, 2), ("village", 4, 2)
    p.go(goal=lambda s: s == ("village", 5, 2))
    assert p.spot() == ("village", 5, 2)


def test_somebody_who_wont_move_is_spoken_to(tmp_path):
    p = toy.Player(tmp_path)
    p.s["talk"], p.s["sentry"] = False, ("moor", 12, 4)              # right in front of the cave
    p.go_to("cave")
    assert p.spot()[0] == "cave" and p.said == ["words"]


def test_a_locked_door_is_opened_only_with_the_key(tmp_path):
    p = toy.Player(tmp_path)
    p.s["at"], p.s["talk"] = ("cave", 7, 3), False
    with pytest.raises(Stuck, match="locked"):
        p.go(goal=lambda s: s == ("cave", 9, 3))
    p.s["party"]["Ada"]["things"].append("Rusty Key")
    p.go(goal=lambda s: s == ("cave", 9, 3))
    assert p.s["unlocked"]


# --- riding, and asking people --------------------------------------------------------------------------
HERMITAGE = ("lake", 12, 2)


def test_he_crosses_the_water_on_the_raft_and_finds_it_there_again(tmp_path):
    p = toy.Player(tmp_path)
    p.s["talk"] = False
    route = p.way(goal=lambda s: s == HERMITAGE)
    assert sum(isinstance(leg.way, Swap) for leg in route.legs) == 2                 # on and off, planned in one go
    p.go(goal=lambda s: s == HERMITAGE)
    assert p.spot() == HERMITAGE and p.s["raft"][0] == 9                             # it waits on this side now
    p.go(goal=lambda s: s[0] == "village")
    assert p.spot()[0] == "village" and p.s["raft"][0] == 3


def test_without_the_raft_there_is_no_way(tmp_path):
    p = toy.Player(tmp_path)
    p.s["talk"], p.s["raft"] = False, None
    assert p.way(goal=lambda s: s == HERMITAGE) is None


def test_he_can_be_told_to_get_on_and_stay_on(tmp_path):
    p = toy.Player(tmp_path)
    p.go(goal=p.world.aboard)
    assert p.spot() == ("afloat", 3, 2) and p.s["raft"] is None


def test_he_takes_what_goes_there_when_it_goes_and_he_has_the_fare(tmp_path):
    p = toy.Player(tmp_path)
    p.s["talk"], cave = False, lambda s: s[0] == "cave"
    takes_the_cart = lambda: any(isinstance(leg.way, Passage) for leg in p.way(cave).legs)
    assert not takes_the_cart()
    p.s["cart"] = True
    assert takes_the_cart()
    p.go(cave)
    assert p.spot()[0] == "cave" and p.money() == 55
    p.s["at"], p.s["gold"] = ("village", 5, 3), 4
    assert not takes_the_cart()


def test_a_charm_takes_him_there_from_wherever_he_is(tmp_path):
    p = toy.Player(tmp_path)
    p.s["talk"], p.s["at"], village = False, ("cellar", 4, 2), lambda s: s[0] == "village"
    assert len(p.way(village)) > 20
    p.s["party"]["Bo"]["things"].append("Feather")
    assert [type(leg.way) for leg in p.way(village).legs] == [Charm]
    p.go(village)
    assert p.spot() == ("village", 5, 3)
    p.s["at"] = ("moor", 5, 2)                                                       # it only works underground
    assert not any(isinstance(leg.way, Charm) for leg in p.way(village).legs)


def test_he_gets_from_people_what_is_neither_sold_nor_lying_about(tmp_path):
    p = play(tmp_path, todo=[Objective(GET, "lake", what="Pearl", line=1)])
    assert p.holds("Ada", "Pearl") == 1 and "words" in p.said                        # the hermit never stood still


def test_he_has_room_for_what_he_is_going_to_get(tmp_path):
    p = toy.Player(tmp_path, todo=[Objective(GET, "lake", what="Pearl", line=1)])
    begin = p.game.begin

    def with_full_bags():
        begin()
        for them in p.s["party"].values():
            them["things"] = ["Twig"] * 4
    p.game.begin = with_full_bags
    assert p.play() and p.have("Pearl")
    assert min(p.room(who) for who in p.party()) >= 0


def test_some_people_want_to_be_asked_twice(tmp_path):
    p = toy.Player(tmp_path)
    p.s["talk"], p.s["coy"] = False, 1
    p.fetch("Pearl", "lake")
    assert p.have("Pearl") and p.said.count("words") == 2


def test_he_remembers_what_led_on_to_what_he_was_after(tmp_path):
    """The old woman only talks when asked again, and then there is a box that wasn't there before."""
    p = toy.Player(tmp_path)
    p.s["talk"] = False
    asked, state = [], dict(box=False, got=False)

    def lead(name, x, do):
        return Lead(name, frozenset({("moor", x, 2)}), lambda: (asked.append(name), do()))

    def leads():
        yield lead("boy", 5, lambda: None)
        yield lead("old woman", 9, lambda: state.update(box=asked.count("old woman") > 1))
        if state["box"]:
            yield lead("box", 12, lambda: state.update(got=True))

    def look():
        return any(p.follow_up("moor", leads, lambda: [] if state["got"] else ["ring"], "it") for _ in range(2))

    assert look() and asked == ["boy", "old woman", "old woman", "box"]
    asked.clear()
    state.update(box=False, got=False)
    p.s["at"] = ("village", 5, 3)
    assert look() and asked == ["old woman", "old woman", "box"]


def test_a_boss_is_on_the_list_and_everyone_is_patched_up_first(tmp_path):
    p = _bags(toy.Player(tmp_path), Ada="Herb Herb Herb Sword", Bo="Herb Herb Herb")
    p.wear("Ada", "Sword")
    p.s["at"], p.s["unlocked"], p.s["steps"] = ("cellar", 9, 1), True, 0
    p.s["party"]["Ada"]["hp"] = 12
    met = []
    fight = p.fight
    p.fight = lambda: (met.append((p.s["foe"][0], p.s["party"]["Ada"]["hp"])), fight())
    assert p.explore("cave", [Boss("Toad")]) == []
    assert met == [("toad", 20)] and p.s["beaten"] == {"toad"}
    assert p.explore("cave", [Boss("Toad")]) == [] and len(met) == 1                 # once is enough


def test_where_the_story_leaves_no_way_home_he_looks_into_everything_until_there_is_one(tmp_path):
    p = toy.Player(tmp_path)
    p.s["talk"] = False
    looked, look_at = [], p.game.look_at
    p.game.look_at = lambda thing: (looked.append(thing), look_at(thing))
    assert not p.cut_off()
    p._get_out()
    assert looked == [] and p.spot() == ("village", 5, 3)                            # nothing to get out of
    for expected in (["bones", "bell"], ["bones", "bell", "bell"]):                  # the second time he knows
        p.s["at"] = ("pit", 1, 1)
        assert p.cut_off()
        p._get_out()
        assert looked == expected and not p.cut_off()


def test_he_says_so_if_there_is_no_way_out(tmp_path):
    p = toy.Player(tmp_path)
    p.s["at"], p.s["talk"] = ("pit", 1, 1), False
    p.game.look_at = lambda thing: None
    with pytest.raises(Stuck, match="no way out"):
        p._get_out()
    assert not p.running_home


def test_he_remembers_which_spots_were_a_waste_of_time(tmp_path):
    only_the_crown = Objective(EXPLORE, "cave", finds=(Find("F2", "Crown"),), line=1)
    first, second = play(tmp_path, todo=[only_the_crown]), play(tmp_path, todo=[only_the_crown])
    assert first.holds("Ada", "Crown") == second.holds("Ada", "Crown") == 1
    assert len(first.s["opened"]) == 3 and len(second.s["opened"]) == 2            # the key is still needed for it


def test_what_was_no_use_before_is_looked_into_when_nothing_else_is_left(tmp_path):
    p = toy.Player(tmp_path, todo=[Objective(EXPLORE, "cave", finds=(Find("F2", "Crown"),), line=1)])
    p.looked["cave"] = {str(at): [] for at in [*toy.CHESTS, ("cellar", 2, 2)]}
    assert p.play() and p.holds("Ada", "Crown") == 1


def test_when_nobody_there_has_it_he_says_so(tmp_path):
    p = toy.Player(tmp_path, todo=[Objective(GET, "village", what="Pearl", line=1)])
    with pytest.raises(NeedsHelp, match="nobody there has it"):
        p.play()
    assert "words" in p.said                                                         # he did ask


# --- what to wear, and what to get rid of -----------------------------------------------------------------
def _bags(p, **things):
    for who, what in things.items():
        p.s["party"][who]["things"] = what.split()
    p.s["talk"] = False
    return p


def test_a_find_goes_to_whoever_gains_most_by_it(tmp_path):
    p = _bags(toy.Player(tmp_path), Ada="Club Sword Twig", Bo="")
    p.wear("Ada", "Club")
    p.dress()
    party = p.s["party"]
    assert (party["Ada"]["worn"], party["Bo"]["worn"]) == ("Club", "Sword")          # and a twig is no use to either


def test_what_cant_be_replaced_is_carried_by_whoever_leads(tmp_path):
    p = _bags(toy.Player(tmp_path), Ada="Herb", Bo="Pearl Herb Crown")
    p.sort_out()
    assert sorted(p.s["party"]["Ada"]["things"]) == ["Crown", "Herb", "Pearl"]
    assert p.s["party"]["Bo"]["things"] == ["Herb"]


def test_what_the_guide_needs_next_stays_with_whoever_comes_along(tmp_path):
    todo = [Objective(JOIN, None, ("Ada",), count=1, line=1), Objective(GIVE, "village", ("Ada",), "Sword", line=2),
            Objective(JOIN, None, ("Ada", "Bo"), line=3), Objective(GIVE, "village", ("Bo",), "Crown", line=4)]
    p = _bags(toy.Player(tmp_path, todo=todo), Bo="Sword Crown Herb")
    p._join(todo[0])
    assert p.party() == ["Ada"] and p.s["party"]["Ada"]["things"] == ["Sword"]
    assert p.s["away"]["Bo"]["things"] == ["Crown", "Herb"]                          # these can wait for Bo


def test_what_somebody_is_to_have_is_handed_over_if_it_is_about(tmp_path):
    p = _bags(toy.Player(tmp_path), Ada="Sword", Bo="Herb Twig Twig Twig")
    p._give(Objective(GIVE, "village", ("Bo",), "Sword"))
    bo = p.s["party"]["Bo"]
    assert bo["worn"] == "Sword" and p.holds("Ada", "Sword") == 0
    assert bo["things"] == ["Herb", "Twig", "Twig", "Sword"] and p.money() == 61      # a twig had to go to make room


def test_what_the_story_can_do_without_is_skipped_when_it_fails_the_same_way_twice(tmp_path):
    p = toy.Player(tmp_path, todo=[Objective(GIVE, "village", ("Ada",), "Sword", line=1)])
    asked = []

    def sold_out(*_):
        asked.append(1)
        raise Stuck("there is none left")
    p.buy = sold_out
    assert p.play() and len(asked) == 2 and "skipping that" in " ".join(p.said)


def test_somebody_who_wandered_off_is_fetched_before_it_gets_hard(tmp_path):
    todo = [Objective(JOIN, None, ("Ada", "Bo"), line=1), Objective(TRAIN, "village", ("Ada",), 2, line=2)]
    p = toy.Player(tmp_path, todo=todo)
    gather, asked = p.gather, []
    p.gather = lambda who: (asked.append(sorted(p.party())), gather(who))
    join = p._join
    p._join = lambda o: (join(o), p.s["away"].update(Bo=p.s["party"].pop("Bo")) if len(asked) == 1 else None)
    assert p.play() and asked == [["Ada", "Bo"], ["Ada"]] and p.party() == ["Ada", "Bo"]


def test_if_they_wont_come_back_he_goes_on_without_them_and_asks_only_once(tmp_path):
    todo = [Objective(JOIN, None, ("Ada",), line=1), *[Objective(TRAIN, "village", ("Ada",), n, line=n) for n in (2, 3)]]
    p = toy.Player(tmp_path, todo=todo)
    p.todo[0] = Objective(JOIN, None, ("Ada", "Cy"), line=1)
    p.journal.next = 1
    p.new_game()
    p.journal.save(p.save())
    assert p.play() and sum("going on without" in text for text in p.said) == 1


def test_a_full_bag_is_cleared_of_what_nobody_needs_before_buying(tmp_path):
    p = _bags(toy.Player(tmp_path), Ada="Club Twig Herb Twig", Bo="Club")
    p.wear("Ada", "Club"), p.wear("Bo", "Club")
    p.stock_up("Herb", "Ada", 1, "village")
    assert sorted(p.s["party"]["Ada"]["things"]) == ["Club", "Herb", "Herb"] and p.money() == 60 + 2 - 8


def test_if_that_isnt_enough_the_least_useful_goes_but_never_a_key(tmp_path):
    p = _bags(toy.Player(tmp_path, todo=[Objective(GIVE, "village", ("Bo",), "Twig")]), Ada="Rusty_Key Herb Herb Twig")
    p.s["party"]["Ada"]["things"][0] = "Rusty Key"
    assert p.surplus("Ada", 1) == ["Herb"]                                           # the guide still wants the twig
    p.s["party"]["Ada"]["things"] = ["Rusty Key", "Crown", "Pearl", "Rusty Key"]
    p.said.clear()
    assert p.stock_up("Herb", "Ada", 1, "village") == 0 and "no room" in p.said[-1]


def test_money_goes_into_the_best_there_is_for_whoever_needs_it_most(tmp_path):
    p = _bags(toy.Player(tmp_path), Ada="Club", Bo="")
    p.wear("Ada", "Club")
    p.s["gold"] = 115
    assert p.outfit("village")
    assert (p.s["party"]["Bo"]["worn"], p.s["party"]["Ada"]["worn"], p.money()) == ("Sword", "Club", 25)
    assert not p.outfit("village")


def test_he_doesnt_buy_what_he_has_better_already(tmp_path):
    todo = [Objective(BUY, "village", ("Ada",), "Club", line=1), Objective(BUY, "village", ("Bo",), "Club", line=2)]
    p = toy.Player(tmp_path, todo=todo)
    p.new_game = lambda: (p.game.begin(), _bags(p, Ada="Sword", Bo="Club"), p.wear("Ada", "Sword"), p.wear("Bo", "Club"))
    assert p.play() and p.holds("Ada", "Club") == 0 and p.holds("Bo", "Club") == 1 and p.money() == 60


# --- fights -------------------------------------------------------------------------------------------------
def test_everybody_gets_something_to_heal_with_if_there_is_money_to_spare(tmp_path):
    p = _bags(toy.Player(tmp_path), Ada="Club Twig", Bo="Club")
    p.wear("Ada", "Club"), p.wear("Bo", "Club")
    p.s["gold"] = 100
    p.lay_in("village", keep=90)
    assert "Herb" not in p.s["party"]["Ada"]["things"] and p.money() == 101                # nobody needs a twig
    p.lay_in("village", finds=2)
    assert [p.holds(w, "Herb") for w in ("Ada", "Bo")] == [1, 1]
    assert p.holds("Ada", "Balm") == 2 and p.money() == 79                                 # and against poison
    p.lay_in("village", finds=2)
    p.lay_in("village", finds=5)
    assert p.money() == 79


def test_a_fight_goes_the_way_the_best_rehearsal_went(tmp_path):
    p = toy.Player(tmp_path)
    p.s["foe"], p.s["talk"] = ("ghost", 13, 20, 10), False
    lines = [toy.Line("strike", i) for i in range(6)]
    alone = []
    for line in lines:
        with p.game.imagining():
            alone.append(p.fighter.play(line))
    take = p.fighter.best_of(lines)
    assert p.fighter.worth(take.outcome) == max(map(p.fighter.worth, alone))
    out = p.fighter.do(take)
    assert (out, p.game.save()) == (take.outcome, take.state)


def test_somebody_watching_sees_the_fight_that_was_rehearsed(tmp_path):
    p = toy.Player(tmp_path)
    p.s["foe"], p.game.watched = ("bat", 8, 9, 6), True
    take = p.fighter.best_of([toy.Line("strike", i) for i in range(4)])
    pressed = len(p.game.pressed)
    assert p.fighter.do(take) == take.outcome
    assert p.game.save() == take.state and len(p.game.pressed) > pressed          # really played, not just loaded


def test_rehearsing_on_copies_side_by_side_gives_the_same_answer(tmp_path):
    copies = Copies(toy.open_copy, workers=2)
    try:
        p = toy.Player(tmp_path, copies=copies)
        p.s["foe"] = ("ghost", 13, 20, 10)
        lines = [toy.Line("strike", i) for i in range(4)]
        together = p.fighter.best_of(lines)
        assert copies.workers == 2                              # they really came up
        p.fighter.copies = None
        assert together == p.fighter.best_of(lines)
    finally:
        copies.close()


def _wont_open():
    raise RuntimeError("no game here")


def test_copies_that_wont_open_are_given_up_on(tmp_path):
    copies = Copies(_wont_open, workers=2)
    p = toy.Player(tmp_path, copies=copies)
    p.s["foe"] = ("rat", 3, 4, 3)
    assert p.fighter.best_of([toy.Line("strike", 0)]).outcome.fallen == 0
    assert copies.workers == 0


HIM = """
import sys, time
sys.path[:0] = sys.argv[1:]
import toy_rpg as toy
from billy.skills.rehearsing import Copies
copies = Copies(toy.open_copy, workers=2)
assert copies.run([(toy.open_copy().stage.save(), "standing", ())]) and copies
print(*(p.pid for p in copies._pool._pool), flush=True)
time.sleep(60)
"""


def _still_there(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _soon(true, seconds=10):
    until = time.monotonic() + seconds
    while not (done := true()) and time.monotonic() < until:
        time.sleep(0.02)
    return done


@pytest.mark.skipif(not hasattr(os, "nice"), reason="not on this kind of computer")
def test_the_copies_let_others_go_first_and_dont_outlive_him():
    here = Path(__file__).parent
    him = subprocess.Popen([sys.executable, "-c", HIM, str(here), str(here.parent)], stdout=subprocess.PIPE, text=True)
    try:
        copies = [int(pid) for pid in him.stdout.readline().split()]
        his = os.getpriority(os.PRIO_PROCESS, him.pid)
        assert _soon(lambda: all(os.getpriority(os.PRIO_PROCESS, pid) == min(his + MODEST, 19) for pid in copies))
    finally:
        him.kill()                                              # he has no time to tell them
        him.wait()
        him.stdout.close()
    assert _soon(lambda: not any(map(_still_there, copies)))


def _facing_the_toad(folder, **kw):
    """Just hitting won't do against that one."""
    p = _bags(toy.Player(folder, **kw), Ada="Club Herb Herb Herb", Bo="Herb Herb Herb")
    p.wear("Ada", "Club")
    p.s["foe"], p.s["talk"] = ("toad", 16, 40, 25), False
    return p


def test_a_fight_that_hitting_doesnt_win_is_worked_out_round_by_round(tmp_path):
    p = _facing_the_toad(tmp_path)
    strikes = [toy.Line("strike", i) for i in range(4)]
    assert p.fighter.best_of(strikes).outcome.fallen
    out = p.fighter.battle("toad", strikes, [toy.Line("run", 0)])
    assert out.fallen == 0 and out.line.what == "think" and p.s["beaten"] == {"toad"}
    assert sum(x["things"].count("Herb") for x in p.s["party"].values()) < 6 and p.s["foe"] is None


def test_he_remembers_what_works_on_whom(tmp_path):
    p = _facing_the_toad(tmp_path)
    orders = []
    play_round = p.fighter.play_round
    p.fighter.play_round = lambda line: (orders.extend(m.name for _, m in line.orders), play_round(line))[1]
    begun = p.game.save()
    assert p.fighter.work_out("toad").outcome.won
    known = p.journal.blows["toad"]
    assert known["sling"][0] > 0 > known["sing"][0] and "sing" in orders
    orders.clear()
    p.game.load(begun)
    assert p.fighter.work_out("toad").outcome.won
    assert "sling" in orders and "sing" not in orders                          # that was no use


def test_a_fight_that_cant_be_won_is_run_away_from(tmp_path, monkeypatch):
    monkeypatch.setitem(toy.LIFE, "toad", 500)
    p = _facing_the_toad(tmp_path)
    assert p.fighter.work_out("toad") is None
    out = p.fighter.battle("toad", [toy.Line("strike", 0)], [toy.Line("run", i) for i in range(4)])
    assert out.line.what == "run" and not p.s["foe"] and "toad" not in p.s["beaten"]


# --- looking after everyone ----------------------------------------------------------------------------------
def test_the_worst_off_is_healed_first_as_long_as_there_is_something_to_heal_with(tmp_path):
    p = toy.Player(tmp_path)
    ada, bo = p.s["party"]["Ada"], p.s["party"]["Bo"]
    ada["hp"], bo["hp"], bo["things"] = 9, 2, ["Herb"]
    p.patch_up(0.5)
    assert (ada["hp"], bo["hp"], bo["things"]) == (9, 14, [])


def test_the_poisoned_are_cured_first_and_nothing_is_wasted_on_them(tmp_path):
    p = toy.Player(tmp_path)
    ada, bo = p.s["party"]["Ada"], p.s["party"]["Bo"]
    ada.update(hp=5, ill=True), bo.update(hp=6, things=["Herb", "Herb"])
    p.patch_up(0.5)
    assert (ada["hp"], bo["hp"], bo["things"]) == (5, 18, ["Herb"])                # a herb would do her no good
    bo["things"] += ["Balm"]
    p.patch_up(0.5)
    assert (ada["hp"], ada["ill"], bo["things"]) == (17, False, [])
    ada.update(hp=20, ill=True), bo.update(hp=20)
    assert not p.rested()
    p.rest()
    assert p.rested()


def _hit(p, *left):
    """A fight that leaves Ada and Bo with this much health."""
    before = p.health()
    for who, hp in zip(p.s["party"].values(), left):
        who["hp"] = hp
    p.count_the_cost(before)
    p.after_a_fight()
    return [who["hp"] for who in p.s["party"].values()]


def test_he_remembers_how_hard_a_place_hits_and_stays_ahead_of_it(tmp_path):
    p = toy.Player(tmp_path)
    p.s["party"]["Ada"]["things"] = ["Herb"] * 4
    p.be_careful(0.3, "cave")
    assert _hit(p, 17, 20) == [17, 20]                      # nothing to heal for
    assert _hit(p, 8, 20) == [20, 20]                       # 9 in one go: with 8 left another one like it would kill
    assert _hit(p, 14, 20) == [14, 20]                      # but she'd survive it with 14
    p.be_careful(0.3, "moor")
    assert _hit(p, 9, 20) == [9, 20]
    again = toy.Player(tmp_path / "next time")
    again.dangers = p.dangers                               # as the journal keeps them
    again.s["party"]["Ada"].update(hp=9, things=["Herb"])
    again.be_careful(0.3, "cave")
    again.after_a_fight()
    assert again.s["party"]["Ada"]["hp"] == 20 and again.journal.dangers == {}


def test_a_scare_fades_with_every_fight_that_isnt_as_bad(tmp_path):
    p = toy.Player(tmp_path)
    p.s["party"]["Ada"]["things"] = ["Herb"] * 4
    p.be_careful(0.3, "cave")
    _hit(p, 5, 20)
    assert p.dangers["cave"] == 15
    for _ in range(20):
        _hit(p, 18, 20)
    assert 2 < p.dangers["cave"] < 6


def test_as_long_as_he_gets_somewhere_he_isnt_too_weak(tmp_path):
    """Three times too hurt to go on, but with something new in the bag every time."""
    p = toy.Player(tmp_path, todo=[CAVE])
    explore, times = p.explore, []

    def a_bit_at_a_time(place, finds):
        times.append(len(p.missing(place, finds)))
        if len(times) == 1:
            raise Weary
        for lead in p.leads(place, finds):
            lead.look()
            if len(times) < 4:
                raise Weary
        return p.missing(place, finds)
    p.explore = a_bit_at_a_time
    assert p.play() and times == [3, 3, 2, 1] and "too hard" not in " ".join(p.said)


def test_too_little_left_for_the_worst_fight_and_nothing_to_heal_with_is_too_hurt_to_go_on(tmp_path):
    p = toy.Player(tmp_path)
    p.dangers["cave"] = 12
    p.be_careful(0.3, "cave")
    p.s["party"]["Bo"]["hp"] = 12
    with pytest.raises(Weary):
        p.after_a_fight()
    p.dangers["cave"] = 19                                  # nobody can be made safe from that: no reason to stay home
    p.after_a_fight()


def test_a_fight_nobody_survives_is_remembered_too(tmp_path):
    p = toy.Player(tmp_path)
    p.be_careful(0.3, "cave")
    with pytest.raises(WipedOut):
        _hit(p, 0, 0)
    assert p.dangers["cave"] == 20


# --- where and what to fight -----------------------------------------------------------------------------
def _train(p, level):
    p.s["talk"] = False
    p.train(lambda: p.level("Ada") >= level, "village")
    return p


def test_he_notes_what_training_somewhere_brings(tmp_path):
    p = _train(toy.Player(tmp_path), 4)
    g = p.grounds["village"]
    assert g.place == "village" and g.fights >= 10
    assert (g.exp, g.money) == (sum(f.exp for f in p.foes.values()), sum(f.money for f in p.foes.values()))
    assert sum(f.frames for f in p.foes.values()) < g.frames <= p.clock()             # walking and resting count


def test_he_trains_where_he_knows_it_pays_more(tmp_path):
    p = toy.Player(tmp_path)
    p.grounds["cave"] = Ground("cave", exp=6000, money=3000, frames=20000, fights=40)
    _train(p, 5)
    assert p.grounds["village"].fights == TASTE and p.grounds["cave"].fights > 40     # he gives this place a try first


def test_he_stays_where_he_is_if_nowhere_he_can_get_to_is_much_better(tmp_path):
    p = toy.Player(tmp_path)
    p.grounds["cave"] = Ground("cave", exp=60, money=30, frames=20000, fights=40)
    p.grounds["moon"] = Ground("moon", exp=9999, money=9999, frames=1000, fights=40)
    _train(p, 4)
    assert p.grounds["village"].fights > TASTE and p.grounds["cave"].fights == 40


def test_if_training_takes_long_he_tries_the_last_place_the_guide_took_him_to(tmp_path):
    p = toy.Player(tmp_path, todo=[Objective(EXPLORE, "cave", line=1), Objective(GO, "moon", line=2),
                                   Objective(TRAIN, "village", ("Ada",), 9, line=3)])
    p.journal.next = 2
    p.s["party"]["Ada"]["exp"] = -900                                                # this is going to take a while
    _train(p, 3)
    assert p.grounds["village"].fights == LONG and p.grounds["cave"].fights >= TASTE
    assert "moon" not in p.grounds and any("trying it near cave" in t for t in p.said)


@pytest.mark.parametrize("line, tried", [(7, 0), (8, TASTE)])
def test_at_the_same_point_of_the_story_he_knows_what_pays_without_trying(tmp_path, line, tried):
    p = toy.Player(tmp_path, todo=[Objective(TRAIN, "village", ("Ada",), 5, line=line)])
    p.grounds.stage = 7
    p.grounds["village"] = Ground("village", exp=600, money=300, frames=20000, fights=40)
    p.grounds["cave"] = Ground("cave", exp=6000, money=3000, frames=20000, fights=40)
    assert p.play()
    assert p.grounds["village"].fights == 40 + tried and p.grounds["cave"].fights != 40


def test_a_place_where_he_was_beaten_is_not_worth_going_back_to(tmp_path):
    class Doomed(toy.Player):
        def pace(self, ground):
            super().pace(ground)
            if self.clock() > 4000:
                raise WipedOut
    p = Doomed(tmp_path)
    with pytest.raises(WipedOut):
        _train(p, 9)
    assert p.grounds["village"].rate("exp") == 0


def test_a_fight_is_worth_it_if_it_pays_better_than_training_does(tmp_path):
    p = toy.Player(tmp_path)
    p.foes.update({n: Foes(met=5, exp=exp, frames=1000) for n, exp in
                   dict(rat=10, crow=30, bat=50, ghost=90, newt=60).items()})
    p.grounds["village"] = Ground("village", exp=400, money=0, frames=10000, fights=40)
    assert [n for n in p.foes if p.worth_fighting(n)] == ["crow", "bat", "ghost", "newt"]
    assert p.worth_fighting("somebody new")
    p.running_home = True
    assert not p.worth_fighting("ghost")


def test_he_wont_heal_the_fallen_with_a_herb(tmp_path):
    p = toy.Player(tmp_path)
    p.s["party"]["Bo"].update(hp=0, things=["Herb"])
    p.patch_up(0.5)
    assert p.s["party"]["Bo"]["things"] == ["Herb"] and p.weary(0.3)


# --- a whole guide ------------------------------------------------------------------------------------------
def test_he_plays_a_guide_to_the_end(tmp_path):
    p = play(tmp_path)
    assert p.holds("Ada", "Crown") == 1 and not p.have("Herb")


def test_a_boss_in_the_guide_is_beaten_before_he_goes_on(tmp_path):
    p = play(tmp_path, todo=toy.objectives(toy.WITH_BOSS))
    assert p.s["beaten"] >= {"toad"} and p.journal.next == 0
    history = [json.loads(line) for line in (tmp_path / "history.jsonl").read_text().splitlines()]
    assert len(history) == len(p.todo) and p.journal.playthrough == 2 and p.journal.next == 0


def test_with_the_end_of_the_story_the_playthrough_is_over(tmp_path):
    class Sleeper(toy.Player):
        def rest(self):
            raise TheEnd                                                             # he lived happily ever after
    p = Sleeper(tmp_path, todo=[Objective(REST, "village", line=1), Objective(GO, "moor", line=2)])
    assert p.play() and "The end!" in p.said
    assert p.spot()[0] == "village" and len(p.journal.finished) == 1 and p.journal.playthrough == 2
    assert json.loads((tmp_path / "history.jsonl").read_text())["line"] == 1


def test_he_earns_what_he_cant_pay_for(tmp_path):
    p = toy.Player(tmp_path)
    p.new_game()
    p.s["gold"] = 1
    p.stock_up("Club", "Ada", 1, "village")
    assert p.holds("Ada", "Club") == 1 and p.s["party"]["Ada"]["worn"] == "Club"


def test_a_session_can_stop_anywhere_and_the_next_goes_on(tmp_path):
    first = toy.Player(tmp_path)
    assert not first.play(enough=lambda: first.journal.next == 4)
    second = toy.Player(tmp_path)
    assert second.journal.next == 4 and second.play()
    whole = toy.Player(tmp_path / "in one go")
    assert whole.play() and whole.journal.finished == second.journal.finished


CAVE = Objective(EXPLORE, "cave", finds=(Find("F1", "Rusty Key"), Find("F1", None, 30), Find("F2", "Crown")), line=1)


def test_he_saves_after_every_find_and_goes_on_from_there(tmp_path):
    first = toy.Player(tmp_path, todo=[CAVE])
    assert not first.play(enough=lambda: bool(first.s["opened"]))                   # in the middle of the cave
    assert first.journal.next == 0 and len(first.s["opened"]) == 1
    second, seen = toy.Player(tmp_path, todo=[CAVE]), []
    assert second.play(enough=lambda: seen.append(len(second.s["opened"])))
    assert seen[1:] == [2, 3]                                                       # the first one isn't fetched again
    assert second.journal.finished == [first.clock() + second.clock()]              # and the time it took counts


def test_killed_in_the_middle_he_goes_on_from_the_last_find(tmp_path):
    first = toy.Player(tmp_path, todo=[CAVE])

    def killed():
        if len(first.s["opened"]) == 2:
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        first.play(enough=killed)
    second, seen = toy.Player(tmp_path, todo=[CAVE]), []
    assert second.play(enough=lambda: seen.append(len(second.s["opened"])))
    assert seen[1:] == [3]


def test_training_can_be_stopped_after_any_fight(tmp_path):
    todo = [Objective(TRAIN, "village", ("Ada",), 3, line=1)]
    first = toy.Player(tmp_path, todo=todo)
    assert not first.play(enough=lambda: sum(f.met for f in first.foes.values()) >= 5)
    exp = first.s["party"]["Ada"]["exp"]
    second, seen = toy.Player(tmp_path, todo=todo), []
    assert second.play(enough=lambda: seen.append(second.s["party"]["Ada"]["exp"]))
    assert exp and min(seen[1:]) >= exp and second.level("Ada") == 3


def test_stopped_between_two_purchases_he_doesnt_buy_the_first_again(tmp_path):
    todo = [Objective(BUY, "village", ("Ada", "Bo"), "Herb", count=2, line=1)]
    first = toy.Player(tmp_path, todo=todo)
    assert not first.play(enough=lambda: first.holds("Ada", "Herb") == 2)
    second = toy.Player(tmp_path, todo=todo)
    assert second.play()
    assert (second.holds("Ada", "Herb"), second.holds("Bo", "Herb")) == (2, 2)


# --- how little is enough -----------------------------------------------------------------------------------
def once_round(s, guide, takes):
    """A playthrough of a guide that is no more than {stretch: {setting: how much it asks for}}. `takes` says how long
    a stretch takes, going by what he has settled on so far. Returns what he settled on."""
    chosen, frames = {}, 0
    for stretch, asks in guide.items():
        s.enter(stretch)
        chosen.update({which: s.aim(which, asked) for which, asked in asks.items()})
        s.took(took := takes(stretch, chosen))
        frames += took
    s.finish(frames)
    return chosen


def test_the_first_time_he_does_what_the_guide_says_and_then_less_but_never_twice_in_a_row():
    guide = {str(n): {f"{n}: Ada": 12} for n in range(1, 6)}
    s, long = Strategy(), lambda stretch, chosen: 1000 + 100 * chosen[f"{stretch}: Ada"]
    assert set(once_round(s, guide, long).values()) == {12}
    assert list(once_round(s, guide, long).values()) == [11, 12, 11, 12, 11]
    assert list(once_round(s, guide, long).values()) == [11, 11, 11, 11, 11]         # the others' turn; 11 paid
    assert s.frames == 5 * 2100


def test_he_ends_up_with_as_little_as_it_takes():
    def takes(stretch, chosen):
        """Below 7 he is beaten again and again in the cave, and without the axe in the tower, which comes after it."""
        return 1000 + 50 * chosen["cave: Ada"] + (4000 if chosen["cave: Ada"] < 7 else 0) if stretch == "cave" else \
            2000 + (5000 if chosen.get("cave: axe") == 1 else 0)
    guide, s = {"cave": {"cave: Ada": 15, "cave: axe": 2}, "tower": {}}, Strategy()
    rounds = [once_round(s, guide, takes) for _ in range(20)]
    assert s.settled and rounds[-1] == {"cave: Ada": 7, "cave: axe": 2}
    assert s.frames == 1000 + 50 * 7 + 2000


def test_whether_less_paid_shows_in_the_stretch_after_it_too():
    guide, s = {"cave": {"cave: Ada": 2}, "tower": {}}, Strategy()

    def takes(stretch, chosen):
        less = chosen["cave: Ada"] < 2
        return (900 if less else 1000) if stretch == "cave" else (1200 if less else 1000)
    assert [once_round(s, guide, takes)["cave: Ada"] for _ in range(4)] == [2, 1, 2, 2]
    assert s.settled and s.stretches["tower"].frames == 1000


@pytest.mark.parametrize("cave, tower, kept", [(500, 1200, (500, 1200)), (1500, 700, (1000, 1000))])
def test_he_goes_by_how_long_both_took_the_way_he_does_it_now(cave, tower, kept):
    guide, s = {"cave": {"cave: Ada": 2}, "tower": {}}, Strategy()
    once_round(s, guide, lambda *_: 1000)
    once_round(s, guide, lambda stretch, _: cave if stretch == "cave" else tower)
    assert tuple(stretch.frames for stretch in s.stretches.values()) == kept


def test_the_first_steps_are_big_and_the_last_ones_small():
    s = Stretch(best={"Ada": 31})
    assert s.less("Ada") == 26
    s.short["Ada"] = 26
    assert s.less("Ada") == 30
    s.short["Ada"] = 29
    assert s.less("Ada") == 30


def test_what_worked_once_isnt_given_up_for_bad_luck():
    s = Strategy(stretches={"cave": Stretch(best={"cave: Ada": 5}, frames=1000)}, frames=1000)
    s.enter("cave")
    assert s.level("cave: Ada", 9, now=2) == 5
    s.beaten(5)                                                     # he trains one more this time ...
    s.took(2000)
    s.finish(2000)
    s.enter("cave")
    assert s.level("cave: Ada", 9, now=2) == 5 and s.settled        # ... but it was enough before


@pytest.mark.parametrize("beaten_in", ["cave", "tower"])
@pytest.mark.parametrize("now", [1, 3])                             # with 3 there's nothing to do, says the guide
def test_beaten_he_remembers_how_strong_he_should_have_been_when_he_last_trained(beaten_in, now):
    s = Strategy()
    s.enter("cave")
    assert s.level("cave: Ada", 3, now) == 3
    s.took(1000)
    s.enter(beaten_in)
    s.beaten(3)
    s.beaten(4)
    s.took(1000)
    s.finish(2000)
    s.enter("cave")
    assert s.level("cave: Ada", 3, now=3) == 5 and s.settled        # no less than what it took


def test_beaten_before_he_has_trained_at_all_there_is_nothing_to_learn():
    s = Strategy()
    s.enter("cave")
    s.beaten(3)
    s.took(1000)
    assert s.finish(1000) and s.settled


def test_what_makes_no_difference_isnt_tried_until_it_does_again():
    s, buy = Strategy(), {"cave": {"cave: axe": 2}}
    once_round(s, buy, lambda *_: 1000)
    once_round(s, {"cave": {}}, lambda *_: 1000)                    # he has the money this time
    assert s.settled
    assert once_round(s, buy, lambda *_: 1000) == {"cave: axe": 2}
    assert not s.settled and once_round(s, buy, lambda *_: 900) == {"cave: axe": 1}


def test_who_is_strong_enough_already_has_nothing_to_leave_out():
    s = Strategy(stretches={"cave": Stretch(best={"cave: Ada": 5}, trying=["cave: Ada"], frames=1000)}, frames=1000)
    s.enter("cave")
    assert s.level("cave: Ada", 9, now=6) == 6
    s.took(900)
    s.finish(900)
    assert s.stretches["cave"].best == {"cave: Ada": 5} and not s.stretches["cave"].short and s.settled


def test_after_one_thing_has_failed_the_next_waits_for_another_time():
    s = Strategy(stretches={"cave": Stretch(best={"a: Ada": 5, "b: Ada": 9}, trying=["a: Ada"], at_once=False,
                                            frames=1000)}, frames=1000)
    s.enter("cave")
    assert s.level("a: Ada", 5, now=1) == 4
    s.beaten(4)
    assert s.level("b: Ada", 9, now=5) == 9
    s.took(1500)
    s.finish(1500)
    assert s.stretches["cave"].trying == ["b: Ada"]


def test_a_stretch_that_is_no_longer_in_the_guide_is_forgotten():
    s = Strategy()
    once_round(s, {"cave": {"cave: Ada": 9}, "tower": {"tower: Ada": 9}}, lambda *_: 1000)
    once_round(s, {"abyss": {"abyss: Ada": 9}, "tower": {"tower: Ada": 9}}, lambda *_: 1000)
    assert list(s.stretches) == ["abyss", "tower"]


def test_he_gets_quicker_every_time_round_until_he_knows_no_better(tmp_path):
    for _ in range(12):
        p = play(tmp_path)
        if p.journal.strategy.settled:
            break
    j = p.journal
    assert j.strategy.settled and j.strategy.frames == min(j.finished) < 0.8 * j.finished[0]
    last = play(tmp_path)
    assert last.journal.finished[-1] <= 1.02 * min(j.finished)                      # and he plays it that way
    assert any("quicker than ever before" in line for line in p.said + last.said) or len(j.finished) > 2


def test_a_note_holds_from_its_stage_of_the_story_on_and_not_before():
    n = Notes()
    n.stage = 5
    n["moor"] = "rats"
    n.stage = 9
    assert n["moor"] == "rats" and not n.up_to_date("moor")
    n["moor"] = "wolves"
    n = Notes.read(json.loads(json.dumps(n.written())))                      # the next day
    for n.stage, there in (4, None), (5, "rats"), (8, "rats"), (9, "wolves"), (30, "wolves"):
        assert n.get("moor") == there and list(n) == (["moor"] if there else [])
        assert n.ahead() == ({} if there else {"moor": "rats"})              # what he is going to find there


class Changing(toy.Player):
    """Once the crown is found the moor isn't what it was."""
    passed_up = 0                                                           # fights, right at the beginning

    def fight(self):
        if self.have("Crown") and self.spot()[0] == "moor":
            self.s["foe"] = ("wolf", 3, 200, 3)
        super().fight()

    def worth_fighting(self, foe):
        worth = super().worth_fighting(foe)
        self.passed_up += self.journal.next == 0 and not worth
        return worth


def test_what_he_has_seen_late_in_the_story_doesnt_spoil_the_next_beginning(tmp_path, monkeypatch):
    monkeypatch.setattr(training, "ENOUGH_KNOWN", 3)                        # there aren't many kinds of enemy here
    todo = [Objective(TRAIN, "village", ("Ada",), 4, line=1), replace(CAVE, line=2),
            Objective(TRAIN, "village", ("Ada",), 9, line=3)]
    for _ in range(2):
        p = Changing(tmp_path, todo=todo)
        assert p.play() and p.passed_up == 0                                # no running from rats for want of wolves


def test_who_is_strong_enough_goes_straight_on(tmp_path):
    p = toy.Player(tmp_path, todo=[Objective(TRAIN, "village", ("Ada",), 1, line=1)])
    new_game = p.new_game
    p.new_game = lambda: (new_game(), p.s["party"]["Ada"].update(hp=3))
    assert p.play() and p.clock() == 0


@pytest.mark.parametrize("times, fights, sure, goes", [
    (1.3, 0, True, True), (1.1, 0, True, False),                    # he knows for certain what it pays here
    (1.6, 0, False, False), (1.3, TASTE, False, False), (1.6, TASTE, False, True),        # a few fights to go by
    (1.3, LONG, False, True)])                                      # this is taking long
def test_how_much_better_a_place_has_to_be_depends_on_how_sure_he_is(tmp_path, times, fights, sure, goes):
    p = toy.Player(tmp_path)
    p.grounds["village"] = Ground("village", exp=100, frames=1000, fights=40)
    p.grounds["cave"] = Ground("cave", exp=100 * times, frames=1000, fights=40)
    p.tasted = lambda place: sure
    assert (p._move_on("village", fights) == "cave") == goes


@pytest.mark.parametrize("times, goes", [(1.3, False), (1.6, True)])
def test_what_another_time_paid_has_to_be_much_better(tmp_path, times, goes):
    p = toy.Player(tmp_path)
    p.grounds["village"] = Ground("village", exp=100, frames=1000, fights=40)
    p.promising, p.tasted = lambda: [Ground("cave", exp=100 * times, frames=1000, fights=40)], lambda place: True
    assert (p._move_on("village", 0) == "cave") == goes


def _second_time(folder, danger, line=1):
    """He trained at the cave late in the last playthrough, and it paid. Now he is to train early in the next one."""
    p = toy.Player(folder, todo=[Objective(TRAIN, "village", ("Ada",), 4, line=line), Objective(GO, "moor", line=9)])
    j = p.journal
    j.grounds.stage, j.grounds["village"] = 1, Ground("village", exp=600, money=300, frames=20000, fights=40)
    j.grounds.stage, j.grounds["cave"] = 9, Ground("cave", exp=6000, money=3000, frames=20000, fights=40)
    if danger is not None:
        stage, worst = danger
        j.dangers.stage, j.dangers["cave"] = stage, worst
    assert p.play()
    return {place: len(notes) for place, notes in j.grounds.notes.items()}


@pytest.mark.parametrize("danger, goes", [((9, 6), True), ((1, 6), True), ((9, 16), False), ((1, 16), False), (None, False)])
def test_he_goes_early_to_where_it_paid_late_last_time_unless_it_is_too_dangerous(tmp_path, danger, goes):
    assert _second_time(tmp_path, danger)["cave"] == (2 if goes else 1)              # everybody has 20 to begin with


SWORD = [Objective(BUY, "village", ("Ada",), "Sword", count=1, line=1), replace(CAVE, line=2)]


def test_what_isnt_worth_earning_the_money_for_he_does_without(tmp_path):
    times = [play(tmp_path, todo=SWORD) for _ in range(4)]
    assert [p.s["party"]["Ada"]["worn"] == "Sword" for p in times] == [True, False, False, False]
    assert all(any("not worth earning" in t for t in p.said) for p in times[1:])
    done = times[-1].journal
    assert max(done.finished[1:]) < done.finished[0] and done.strategy.settled


def test_with_the_money_for_it_he_buys_it_all_the_same(tmp_path):
    class Rich(toy.Player):
        def new_game(self):
            super().new_game()
            self.s["gold"] = 90
    play(tmp_path, todo=SWORD)
    p = play(tmp_path, todo=SWORD, cls=Rich)
    assert p.s["party"]["Ada"]["worn"] == "Sword" and not any("not worth" in t for t in p.said)


def test_of_what_he_wont_earn_the_money_for_he_buys_as_much_as_there_is_money_for(tmp_path):
    todo = [replace(SWORD[0], what="Club", count=2), SWORD[1]]

    class Poor(toy.Player):
        def new_game(self):
            super().new_game()
            self.s["gold"] = 25
    clubs = []
    for _ in range(2):
        p = Poor(tmp_path, todo=todo)
        assert not p.play(enough=lambda: p.journal.next == 1)
        clubs.append(p.holds("Ada", "Club"))
        assert p.play()
    assert clubs == [2, 1]


def test_the_guide_is_cut_into_stretches_that_end_with_something_hard(tmp_path):
    p = toy.Player(tmp_path)
    assert not p.play(enough=lambda: p.journal.next == len(p.todo) - 1)
    cave, end = p.journal.strategy.stretches.items()
    assert "explore cave" in cave[0] and end[0] == "the end" and p.journal.strategy.at == "the end"
    assert sum(s.spent for s in (cave[1], end[1])) == p.journal.frames


class Haunted(toy.Player):
    """Nobody below level 3 has a chance against the ghost."""
    def fight(self):
        if self.s["foe"][0] == "ghost" and self.level("Ada") < 3:
            raise WipedOut
        super().fight()


def test_after_a_defeat_he_comes_back_stronger_and_remembers(tmp_path):
    guide = toy.GUIDE.replace("Recommended Level: 5", "Recommended Level: 1").replace("is at level 3", "is at level 1")
    p = Haunted(tmp_path, todo=toy.objectives(guide))
    assert p.play() and p.holds("Ada", "Crown") == 1
    assert any("too hard" in line for line in p.said)
    again = Haunted(tmp_path, todo=p.todo)
    assert again.play() and not any("too hard" in line for line in again.said)      # strong enough from the start


def test_a_defeat_costs_only_what_came_after_the_last_find(tmp_path):
    class Careful(Haunted):
        kept = None

        def _too_weak(self):
            self.kept = len(self.s["opened"])
            super()._too_weak()
    p = Careful(tmp_path, todo=[CAVE])
    assert p.play() and p.kept == 2 and p.holds("Ada", "Crown") == 1


def test_falling_on_the_way_home_doesnt_cost_the_finds_either(tmp_path):
    class Unlucky(toy.Player):
        """Too hurt to go on after the first find, and then killed on the way home."""
        troubles, kept = [Weary, WipedOut], None

        def fight(self):
            if self.s["opened"] and self.troubles:
                self.troubles = self.troubles[1:]
                raise Unlucky.troubles[-1 - len(self.troubles)]
            super().fight()

        def _too_weak(self):
            self.kept = len(self.s["opened"])
            super()._too_weak()
    p = Unlucky(tmp_path, todo=[CAVE])
    assert p.play() and not p.troubles and p.kept == 1


def test_a_save_along_the_way_that_leads_nowhere_is_given_up(tmp_path):
    class Cursed(toy.Player):
        """Whoever has taken the key can't get out of the cave alive, until they start over."""
        deaths = 0

        def rest(self):
            if self.s["opened"] and self.deaths < 2:
                self.deaths += 1
                raise WipedOut
            super().rest()

        def fight(self):
            if self.s["opened"] and not self.deaths:
                self.deaths += 1
                raise WipedOut
            super().fight()
    p = Cursed(tmp_path, todo=[CAVE])
    assert p.play() and p.deaths == 2 and p.holds("Ada", "Crown") == 1


def test_when_nothing_works_he_says_what_he_needs_help_with(tmp_path):
    p = toy.Player(tmp_path, todo=[Objective(EXPLORE, "cave", finds=(Find("F1", "Pearl"),), line=1)])
    with pytest.raises(NeedsHelp, match="cave"):
        p.play()
    assert p.journal.next == 0
