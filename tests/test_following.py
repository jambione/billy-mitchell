"""Following a guide without doing all it says: on an errand along a made-up road."""
import json

import pytest

from billy.knowledge.objectives import BEAT, GET, GO, Objective
from billy.skills import NeedsHelp, Stuck
from billy.skills.guidebook import Following
from billy.skills.strategy import WITH, WITHOUT

A_MILE = 600                                                                # frames
WHERE = {"boots": 3, "lamp": 4, "rope": 12, "map": 14, "key": 6}            # how many miles down the road things lie


class Errand(Following):
    """Somebody walking up and down a road, getting things and coming to a gate."""
    must_have = {"key"}                                                     # everybody knows that one is needed
    opens = {"key"}                                                         # what it takes to get through the gate
    out_of_reach = frozenset()

    def __init__(self, folder, todo):
        self.at, self.has, self.frames, self.water, self.said = 0, set(), 0, 0, []
        self.todo = todo
        self.keep_a_journal(folder)

    def say(self, text):
        self.said.append(text)

    def new_game(self):
        self.at, self.has = 0, set()

    def save(self):
        return json.dumps([self.at, sorted(self.has)]).encode()

    def load(self, state):
        self.at, has = json.loads(state)
        self.has = set(has)

    def clock(self):
        return self.frames

    def describe(self, o):
        return f"{o.kind} {o.what or o.place}"

    def put_right(self, trouble, safe):
        self.load(safe)
        return safe

    def may_leave_out(self, o):
        return o.kind in (GO, GET) and o.what not in self.must_have

    def hard(self, o):
        return o.kind == BEAT

    def used_up(self):
        return (self.water,)

    def walk(self, to):
        self.frames, self.water, self.at = self.frames + A_MILE * abs(to - self.at), self.water + abs(to - self.at), to

    def _go(self, o):
        self.walk(o.place)

    def _get(self, o):
        if o.what in self.out_of_reach:
            raise Stuck("it is out of reach")
        self.walk(WHERE[o.what])
        self.has.add(o.what)

    def _beat(self, o):
        self.walk(o.place)
        if not self.has >= self.opens:
            raise Stuck("the gate won't open")


def guide(*what, gate=8):
    """Things to get and places to go, in this order, and then a gate."""
    todo = [Objective(GO, place=w) if isinstance(w, int) else Objective(GET, what=w) for w in what]
    todo.append(Objective(BEAT, place=gate, what="the gate"))
    return [Objective(**{**o.__dict__, "line": n}) for n, o in enumerate(todo, 1)]


def played(folder, todo, cls=Errand, times=1):
    out = []
    for _ in range(times):
        out.append(cls(folder, todo))
        assert out[-1].play()
    return out


def test_the_first_time_he_does_all_the_guide_says_and_then_only_what_he_needs(tmp_path):
    first, second = played(tmp_path, guide("boots", "lamp", "key", "map"), times=2)
    assert first.has == {"boots", "lamp", "key", "map"} and first.journal.finished == [20 * A_MILE]
    assert second.has == {"key"} and second.journal.finished[-1] == 8 * A_MILE
    assert any("not this time" in line for line in second.said) and second.journal.left_out == []


def test_what_he_cant_do_without_he_goes_back_for_and_never_leaves_out_again(tmp_path):
    class Dark(Errand):
        opens = {"key", "lamp"}
    runs = played(tmp_path, guide("boots", "lamp", "rope", "key"), cls=Dark, times=6)
    assert any("can't do without after all: get lamp" in line for line in runs[1].said)
    assert all(run.has >= {"key", "lamp"} for run in runs)
    assert not any("after all" in line for run in runs[2:] for line in run.said)
    assert "rope" not in runs[-1].has                                       # the boots lie on the way: he may take them
    assert runs[-1].journal.finished[-1] == 8 * A_MILE == min(runs[-1].journal.finished)
    assert runs[-1].journal.strategy.settled


def test_what_helps_is_tried_first_and_what_cant_be_had_is_no_help(tmp_path):
    class Choosy(Errand):
        opens = {"key", "boots"}

        def _get(self, o):
            if o.what == "lamp" and self.journal.playthrough > 1:
                raise Stuck("it has been stolen")
            super()._get(o)

        def what_helps(self, o, trouble, left_out):
            assert trouble == "the gate won't open"
            return sorted(left_out, key=lambda m: ["lamp", "boots", "rope"].index(m.what))
    _, second = played(tmp_path, guide("boots", "lamp", "rope", "key"), cls=Choosy, times=2)
    assert second.has == {"key", "boots"}                                   # not the rope: that wasn't needed any more
    assert any("he can't get it: it has been stolen" in line for line in second.said)


def test_there_is_no_point_in_going_where_he_wont_do_anything(tmp_path):
    todo = guide("boots", 15, "rope", "map", 2, "key", 7)                   # the 7 is on the way to the gate
    first, second = played(tmp_path, todo, times=2)
    assert [f"go {n}: not this time" in " ".join(second.said) for n in (15, 2, 7)] == [True, False, False]
    assert second.journal.finished[-1] < first.journal.finished[0] / 3


def test_another_one_is_the_same_one_every_time(tmp_path):
    coins = {"near": 2, "far": 5, "farther": 10}

    class Collector(Errand):
        """There are three coins, and the guide doesn't say which is which."""

        def may_leave_out(self, o):
            return o.line == 1

        def _get(self, o):
            if o.what in WHERE:
                return super()._get(o)
            if left := [coin for coin in self.which(o, coins) if coin not in self.has]:
                coin = min(left, key=lambda coin: abs(coins[coin] - self.at))
                self.walk(coins[coin])
                self.has.add(coin)
                self.it_was(o, coin)
    first, second = played(tmp_path, guide("coin", "coin", "coin", "key"), cls=Collector, times=2)
    assert first.has == {"key", *coins} and list(first.journal.meant.values()) == list(coins)
    assert second.has == {"key", "far", "farther"} and second.journal.meant == first.journal.meant


def test_if_nothing_helps_he_says_he_is_stuck(tmp_path):
    played(tmp_path, guide("boots", "key"))

    class Walled(Errand):
        opens = {"wings"}
    p = Walled(tmp_path, guide("boots", "key"))
    with pytest.raises(NeedsHelp, match="the gate won't open"):
        p.play()
    assert p.has == {"key", "boots"}                                        # he tried what he had left out


def test_what_doesnt_work_and_isnt_needed_he_skips_even_the_first_time(tmp_path):
    class Short(Errand):
        out_of_reach = {"lamp"}

        def can_do_without(self, o):
            return o.kind == GET and o.what not in self.must_have
    p, = played(tmp_path, guide("boots", "lamp", "key"), cls=Short)
    assert p.has == {"boots", "key"} and any("skipping that: it is out of reach" in line for line in p.said)


def test_he_knows_what_lies_ahead_used_up_last_time(tmp_path):
    todo, seen = guide("boots", "lamp", 5, "key"), []

    class Thirsty(Errand):
        def _get(self, o):
            seen.append((o.what, self.ahead(lambda o: o.kind == GO), self.ahead(lambda o: False)))
            super()._get(o)
    first, second = played(tmp_path, todo, cls=Thirsty, times=2)
    assert [ahead for _, *ahead in seen[:3]] == [[None, None]] * 3          # nobody has told him
    assert first.journal.took[f"5: {first.describe(todo[4])}"] == [2]
    assert seen[3:] == [("key", [2], [2])]                                  # and what he leaves out takes nothing

    class All(Thirsty):
        must_have = set(WHERE)
    played(tmp_path / "all", todo, cls=All, times=2)
    assert seen[-3:] == [("boots", [2], [5]), ("lamp", [1], [4]), ("key", [2], [2])]


def test_a_playthrough_goes_on_the_next_day_with_what_he_left_out_still_left_out(tmp_path):
    todo = guide("boots", "lamp", "key", "map")
    played(tmp_path, todo)
    p = Errand(tmp_path, todo)
    assert not p.play(enough=lambda: p.journal.next == 2)
    p = Errand(tmp_path, todo)
    assert len(p.journal.left_out) == 2 and p.play() and p.has == {"key"}


def test_what_he_had_to_go_back_for_counts_as_needed_from_then_on(tmp_path):
    s = Errand(tmp_path, []).journal.strategy
    s.enter("the gate")
    s.stretches["the gate"].best = {"lamp": WITH, "boots": WITHOUT}
    s.stretches["the gate"].trying = ["lamp"]
    assert not s.worth_it("lamp") and not s.worth_it("boots")
    s.missed("lamp"), s.missed("boots")
    s.finish(100)
    s.enter("the gate")
    assert s.worth_it("lamp") and s.worth_it("boots") and not s.stretches["the gate"].left()
