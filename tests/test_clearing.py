"""Clearing a room, in a room nobody has seen (`toy_room.py`) and in a cave with gravity (`toy_leaper.py`)."""
import random

import pytest

import toy_leaper
import toy_room as toy
from billy.skills import Stuck
from billy.skills.clearing import Cleared, Clearing, Target
from billy.skills.rehearsing import Copies


def beaten(now):
    return not now.later and not any(kind in toy.HITS for kind, *_ in now.foes)


def test_he_beats_everybody_and_hardly_gets_hurt():
    p = toy.Swordsman()
    now = p.clear()
    assert beaten(now) and now == p.look() and now.health >= 11


def test_whoever_cant_be_hurt_is_kept_away_from():
    rows = [*toy.ROOM[:4], "#......g...h.#", *toy.ROOM[5:]]
    p = toy.Swordsman(toy.Game(rows))
    now = p.clear()
    assert beaten(now) and [foe[0] for foe in now.foes] == ["g"] and now.health >= 11


def test_the_room_isnt_clear_while_others_are_still_to_come():
    p = toy.Swordsman(toy.Game(later="wh"))
    now = p.clear()
    assert beaten(now) and now.health >= 10


def blindly(p):
    """Up to the nearest, and hit: no thinking."""
    now = p.look()
    while now.health > 0 and not beaten(now):
        dx, dy = min(((x - now.x, y - now.y) for _, x, y, _, hits, _ in now.foes if hits), key=lambda d: abs(d[0]) + abs(d[1]))
        way = (toy.RIGHT if dx > 0 else toy.LEFT) if abs(dx) > abs(dy) else toy.DOWN if dy > 0 else toy.UP
        now = p.move(toy.HIT if max(abs(dx), abs(dy)) < toy.SWORD and now.way == way else way, now)
    return now


def test_a_crowd_that_beats_whoever_doesnt_think():
    game = dict(rows=toy.CROWD, later="hhw")
    assert blindly(toy.Swordsman(toy.Game(**game))).health == 0
    now = toy.Swordsman(toy.Game(**game)).clear()
    assert beaten(now) and now.health > 0


def test_a_room_that_is_clear_already_takes_nothing():
    p = toy.Swordsman(toy.Game(["#####", "#o..#", "#####"]))
    p.clear()
    assert not p.game.pressed


def test_a_room_that_is_too_much_at_once_he_does_bit_by_bit(monkeypatch):
    p, search, asked = toy.Swordsman(), toy.Swordsman.work_out, []

    def work_out(self, aim, limit, *more):
        asked.append(aim.hits)
        return search(self, aim, limit, *more) if aim.hits or self.hits_left(self.look()) == 1 else None
    monkeypatch.setattr(toy.Swordsman, "work_out", work_out)
    assert beaten(p.clear())
    assert [hits for hits in asked if hits] == sorted({hits for hits in asked if hits}, reverse=True)
    assert asked[:2] == [0.0, 3.0] and asked[-1] == 0.0                     # one fewer, and one fewer, and the last


def test_the_last_hit_gets_as_much_thought_as_all_the_others():
    p, asked = toy.Swordsman(), []
    p.work_out = lambda aim, limit, *more: asked.append((aim.hits, limit))
    for hits in 1, 9:
        p.targets = lambda now: [Target("the big one", hits, 9.0)]
        with pytest.raises(Stuck):
            p.clear(limit=400)
    assert asked == [(0.0, 400), (0.0, 100), (4, 400)]                      # and one who takes many is beaten by halves


class Bold(toy.Swordsman):
    """He has an eye for what a step or a blow would do."""

    def foresee(self, now, which):
        if not which:
            return now
        ahead = toy.WAYS[now.way if which == toy.HIT else which]
        if which != toy.HIT:
            x, y = now.x + toy.STRIDE * ahead[0], now.y + toy.STRIDE * ahead[1]
            return now._replace(x=x, y=y) if self.game._free(x, y) else now
        near = [foe for foe in now.foes if foe[4] and 0 < (foe[1] - now.x) * ahead[0] + (foe[2] - now.y) * ahead[1]
                <= toy.SWORD and abs((foe[1] - now.x) * ahead[1] + (foe[2] - now.y) * ahead[0]) < toy.WIDTH]
        return now._replace(foes=tuple((*foe[:4], foe[4] - (foe in near), foe[5]) for foe in now.foes))


def test_just_having_a_go_gets_there_too_and_the_best_go_counts():
    random.seed(1)
    style = next(style for style in Cleared.styles if style.daring)
    p = Bold(toy.Game(later="hh"))
    with p.stage.imagining():
        take = p.search(Cleared(), 20_000, 1e9, style)
    with p.stage.imagining():
        better = p.search(Cleared(), 20_000, take.line, style)                                # only that will do now
    assert beaten(take.outcome) and (better is None or better.line < take.line) and p.do(take) == p.look()
    with p.stage.imagining():
        assert p.search(Cleared(), 1_000, 1.0, style).line == 0.0                             # there is nothing left to do


def test_he_gets_ready_before_every_bit():
    p, ready = toy.Swordsman(), []
    p.get_ready = lambda now: ready.append(p.hits_left(now))
    p.clear(limit=400)
    assert ready and ready == sorted(ready, reverse=True)


def test_a_room_he_cant_clear_he_says_so():
    walled = ["#######", "#o#..w#", "#######"]
    p = toy.Swordsman(toy.Game(walled))
    p.targets = lambda now: [Target("behind the wall", 1, 99.0)]
    with pytest.raises(Stuck, match="to open the door"):
        p.clear("to open the door", limit=400)


def test_with_several_at_it_it_goes_better():
    copies = Copies(toy.open_copy, workers=4, racing=True)
    try:
        p = toy.Swordsman(toy.Game(later="hh"), copies)
        take = p.work_out(Cleared())
        assert beaten(take.outcome) and take.outcome.health == 12 and copies.workers == 4
        assert p.do(take) == p.look()
    finally:
        copies.close()


class Exterminator(toy_leaper.Leaper, Clearing):
    """The same skill for a game with gravity: all it takes is who is there."""

    def targets(self, now):
        return [Target((x // 8, going), 1, max(0, abs(x - now.x) - toy_leaper.REACH)) for x, _, going in now.bugs]


def test_another_kind_of_game_gets_it_by_saying_who_is_there():
    p = Exterminator(toy_leaper.Game(toy_leaper.YARD))
    now = p.clear()
    assert not now.bugs and now.health == 20
