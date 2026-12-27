"""Using the right item, on things nobody has seen (`toy_workshop.py`)."""
import json

import pytest

import toy_room
import toy_workshop as toy
from billy.skills import Stuck
from billy.skills.rehearsing import Copies
from billy.skills.wielding import Knack, Lacks, Use


def test_he_finds_out_what_works_and_gets_past_everything():
    p = toy.Handyman()
    for _ in range(3):
        assert p.next().worked
    now = p.look()
    assert now.ahead == () and now.health == 6                              # he stepped back from the bomb
    assert dict(now.bag) == {"knife": None, "candle": None, "bomb": 1, "arrow": 4}      # and wasted nothing
    assert set(p.knack.works["bush"]) == {"knife", "candle", "bomb"} and list(p.knack.works["crack"]) == ["bomb"]
    assert "knife" in p.knack.in_vain["eye"]


def test_what_costs_least_is_what_he_uses():
    p = toy.Handyman(toy.Game(["bush"]))
    p.next()
    assert p.game.pressed == [(toy.MENU, toy.NEXT), (20, toy.USE)]          # the candle: quicker than three cuts


def test_what_he_has_in_his_hand_he_doesnt_get_out_again():
    p = toy.Handyman(toy.Game(["bush", "bush"]))
    p.next()
    before = len(p.game.pressed)
    p.next()
    assert p.game.pressed[before:] == [(20, toy.USE)]


def test_what_has_worked_once_is_all_he_thinks_of_the_next_time(monkeypatch):
    p, tried = toy.Handyman(toy.Game(["crack", "crack"])), []
    p.next()
    use = p.use
    monkeypatch.setattr(p, "use", lambda item, on, how: (tried.append(item), use(item, on, how)))
    p.next()
    assert set(tried) == {"bomb"}


def test_what_he_has_learned_can_be_written_down():
    p = toy.Handyman()
    p.next()
    written = json.loads(json.dumps(p.knack.written()))
    assert Knack.read(written) == p.knack and written["works"]["bush"]


def test_what_people_say_comes_before_what_he_makes_of_it():
    p = toy.Handyman()
    p.hearsay = {"crack": ["bomb"]}
    assert p.fitting("crack", p.look())[0] == "bomb"
    assert p.fitting("eye", p.look())[-1] == "bomb"                         # and what is scarce comes last
    p.knack.did("crack", "arrow", 5.0)
    p.knack.did_nothing("crack", "knife")
    assert p.fitting("crack", p.look()) == ["arrow", "bomb", "candle", "knife"]


def test_what_did_nothing_once_gets_another_chance_when_nothing_else_is_left():
    p = toy.Handyman(toy.Game(["bush"], bag={"knife": None}), knack=Knack(in_vain={"bush": ["knife"]}))
    assert p.next().worked and p.knack.in_vain["bush"] == []


def test_he_says_what_he_lacks():
    p = toy.Handyman(toy.Game(["crack"], bag={"knife": None, "bomb": 0}))
    with pytest.raises(Stuck, match="nothing he has does anything to the crack") as e:
        p.next()
    assert not isinstance(e.value, Lacks) and p.game.pressed == []          # it was all in his head
    p.hearsay = {"crack": ["bomb"]}
    with pytest.raises(Lacks, match="the crack takes the bomb") as e:
        p.next()
    assert e.value.items == ("bomb",)


def test_nothing_that_would_be_the_end_of_him():
    p = toy.Handyman(toy.Game(["crack"], health=2))
    assert p.next().now.health == 2
    p = toy.Handyman(toy.Game(["crack"], health=2))
    p.ways = lambda item, on: [(toy.USE, 0)]                                # right beside it only
    with pytest.raises(Stuck):
        p.next()


def test_where_nothing_is_in_the_way_he_does_nothing():
    p = toy.Handyman()
    assert p.deal_with(("bush", 4)) is None and not p.game.pressed


def test_it_goes_together_with_other_skills_that_rehearse():
    class Both(toy.Handyman, toy_room.Swordsman):
        def __init__(self):
            toy.Handyman.__init__(self)
    p = Both()
    p.move = lambda which, now: ("a step", which)
    assert p.play(3) == ("a step", 3) and p.play(Use("candle", ("bush", 3), (toy.USE, 0))).worked


def test_several_can_try_it_at_once():
    copies = Copies(toy.open_copy, workers=2)
    try:
        together, alone = toy.Handyman(copies=copies), toy.Handyman()
        for _ in range(3):
            assert together.next() == alone.next()
        assert together.knack == alone.knack and copies.workers == 2
    finally:
        copies.close()
