"""Finding what is hidden, in a vault nobody has seen (`toy_vault.py`)."""
import json

import toy_vault as toy
from billy.skills.rehearsing import Copies
from billy.skills.searching import Secrets, Suspect, pushes


def test_which_way_a_block_can_go():
    free = {(x, y) for x in range(4) for y in range(3)} - {(1, 1), (1, 0)}
    assert sorted(pushes([(1, 1)], free.__contains__)) == [((1, 1), (0, 1), (1, 0)), ((1, 1), (2, 1), (-1, 0))]


def test_he_finds_the_block_that_opens_the_door():
    p = toy.Burglar()
    assert p.search() == {("door", (4, 2))}
    now = p.look()
    assert now.bombs == 9 and (4, 2) in now.blocks                          # for real he did only that
    assert len(p.secrets.found["the vault"]) == 1


def test_he_finds_what_takes_two_pushes():
    p = toy.Burglar(toy.Game(toy.TWO_PUSHES, bombs=0))
    assert p.search() == {("door", (5, 2))}
    assert [name.split()[0] for name in p.secrets.found["the vault"]] == ["push", "push"]
    shallow = toy.Burglar(toy.Game(toy.TWO_PUSHES, bombs=0))
    shallow.deep = 1
    assert shallow.search() is None and not shallow.game.pressed


def test_the_hollow_wall_costs_one_bomb_however_many_he_has_tried():
    p = toy.Burglar(toy.Game(toy.HOLLOW))
    assert p.search() == {("hole", (4, 1))}
    assert p.look().bombs == 8 and len(p.probed) > 3


def test_what_the_guide_says_he_tries_first():
    p = toy.Burglar(toy.Game(toy.STAIRS))
    p.hearsay = ["bush"]
    assert p.search() == {("stairs", (3, 2))}
    kinds = [s.kind for s in p.probed]
    assert kinds[0] == "bush" and kinds == sorted(kinds)                    # all of the bushes, and only then the walls


def test_what_he_has_found_he_goes_straight_to_the_next_time():
    p = toy.Burglar(toy.Game(toy.TWO_PUSHES))
    p.search()
    known = Secrets.read(json.loads(json.dumps(p.secrets.written())))
    assert known == p.secrets
    again = toy.Burglar(toy.Game(toy.TWO_PUSHES), secrets=known)
    assert again.search() == {("door", (5, 2))} and len(again.probed) == 2


def test_if_it_doesnt_work_any_more_he_looks_again():
    p = toy.Burglar(secrets=Secrets(found={"the vault": ["push somewhere else"]}))
    assert p.search() and p.secrets.found["the vault"][0].startswith("push ((")


def test_where_there_is_nothing_he_looks_only_once():
    empty = [row.replace("?", "#") for row in toy.HOLLOW]
    p = toy.Burglar(toy.Game(empty))
    assert p.search() is None and p.probed and not p.game.pressed
    p.probed.clear()
    assert p.search() is None and not p.probed
    assert p.search(again=True) is None and p.probed


def test_if_he_had_to_stop_early_he_goes_on_from_there_the_next_time():
    for rows in toy.HOLLOW, toy.TWO_PUSHES:
        p, times = toy.Burglar(toy.Game(rows)), 1
        while p.search(limit=3) is None:
            times += 1
            assert times < 40
            if rows is toy.TWO_PUSHES and times > 8:
                break                                                       # two in a row take more tries than that
        assert times > 1 and len(p.probed) <= 3 * times
    assert p.search()                                                       # and nothing has been ruled out too soon


def test_a_kind_that_has_often_hidden_something_comes_first():
    p = toy.Burglar()
    for _ in range(5):
        p.secrets.tried(Suspect("bomb", 0, "wall"), False)
        p.secrets.tried(Suspect("burn", 0, "bush"), True)
    order = sorted([Suspect("bomb", 1, "wall", 0), Suspect("push", 2, "block", 0), Suspect("burn", 3, "bush", 50)],
                   key=lambda s: p._promise(s, set()))
    assert [s.kind for s in order] == ["bush", "block", "wall"]


def test_several_can_look_at_once():
    copies = Copies(toy.open_copy, workers=2)
    try:
        together, alone = (toy.Burglar(toy.Game(toy.TWO_PUSHES), c) for c in (copies, None))
        assert together.search() == alone.search() and together.look() == alone.look()
        assert together.secrets == alone.secrets and copies.workers == 2
    finally:
        copies.close()
