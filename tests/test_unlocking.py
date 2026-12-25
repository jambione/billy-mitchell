"""Finding the way through locked doors, in a made-up house."""
import pytest

from billy.skills import Stuck
from billy.skills.unlocking import Door, Find, Locked, Unlocking


class House(Unlocking):
    """Rooms are letters. `doors`: "AB" open, "A-B" locked, "A>B" only that way."""

    def __init__(self, doors, finds=(), cost=10.0):
        self.ways, self.finds = {}, dict(finds)
        for door in doors.split():
            a, b = door[0], door[-1]
            uses = {"-": "key", "*": "bomb"}.get(door[1:-1])
            self.ways.setdefault(a, []).append(Door(b, "to " + b, cost, uses))
            if ">" not in door:
                self.ways.setdefault(b, []).append(Door(a, "to " + a, cost, uses))

    def doors_of(self, room):
        return self.ways.get(room, ())

    def find_in(self, room):
        return self.finds.get(room)

    def path(self, start, goal, has=None, most=None):
        return "".join(m.door.to if m.door else "!" for m in self.plan(start, goal.__eq__, has or {}, most or {}))


KEY = Find("key", 1, 5.0)


def test_straight_through_open_doors():
    assert House("AB BC AC").path("A", "C") == "C"


def test_he_fetches_the_key_first():
    assert House("AB A-C", {"B": KEY}).path("A", "C") == "B!AC"


def test_he_leaves_a_key_that_he_does_not_need():
    assert House("AB BC", {"B": KEY}).path("A", "C") == "BC"


def test_he_does_not_waste_the_key_on_the_wrong_door():
    """One key, and behind the nearer door there is nothing."""
    assert House("A-B A-C C-D CE", {"E": KEY}).path("A", "D", {"key": 1}) == "CE!CD"


def test_a_door_he_has_opened_stays_open():
    assert House("A-B BC AD D-E E-F", {"B": KEY, "C": KEY}).path("A", "F", {"key": 1}) in ("B!C!BADEF", "BC!B!ADEF")


def test_there_may_be_several_kinds():
    assert House("AB A*C", {"B": Find("bomb", 4, 5.0)}).path("A", "C") == "B!AC"


def test_no_more_than_he_can_carry():
    house = House("AB A*C C*D", {"B": Find("bomb", 4, 5.0)})
    with pytest.raises(Stuck):
        house.path("A", "D", most={"bomb": 1})
    assert house.path("A", "D", most={"bomb": 8}) == "B!ACD"


def test_without_enough_keys_there_is_no_plan():
    with pytest.raises(Locked):
        House("AB A-C C-D", {"B": KEY}).path("A", "D")


def test_already_there():
    assert House("AB").path("A", "A") == ""


def test_a_way_that_only_goes_one_way():
    assert House("A>B BC").path("A", "C") == "BC"
    with pytest.raises(Stuck):
        House("A>B").path("B", "A")


def test_many_ways_to_waste_a_bomb_do_not_confuse_him():
    """Twenty walls to blow up that lead nowhere much, and enough bombs for most of them."""
    rooms = "BCDEFGHIJKLMNOPQRSTU"
    house = House(" ".join(f"{a}*{b}" for a, b in zip(rooms, rooms[1:])) + " A*B A*K A*U AV VW WX XY YZ" + " " + " ".join(
        f"V*{room}" for room in rooms))
    assert house.path("A", "Z", {"bomb": 16}) == "VWXYZ"
    with pytest.raises(Locked):
        house.path("Z", "0", {"bomb": 16})                       # there is no such room, and he sees that at once
