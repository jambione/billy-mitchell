"""Reading a map seen from above (`billy/skills/strolling.py`), on a made-up island."""
import pickle

from billy.skills.strolling import Plane

ISLAND = ["..........",
          ".####.###.",
          ".#..#...#.",
          ".#..#.#.#.",
          ".####.#.#.",
          "......#..>"]             # whoever is on > stays there
WIDE = len(ISLAND[0])


def at(x, y):
    return y * WIDE + x


class Island(Plane):
    size = WIDE * len(ISLAND)

    def ways_to(self, place):
        y, x = divmod(place, WIDE)
        for dx, dy in (1, 0), (-1, 0), (0, 1), (0, -1):
            a, b = x + dx, y + dy
            if 0 <= a < WIDE and 0 <= b < len(ISLAND) and ISLAND[b][a] not in "#>":
                yield at(a, b), 5.0


def test_it_goes_round_the_walls_and_the_nearest_of_several_counts():
    far = Island().distances([at(9, 0)])
    assert far.get(at(0, 0)) == 45.0 and far.get(at(0, 5)) == 70.0
    assert Island().distances([at(9, 0), at(0, 4)]).get(at(0, 5)) == 5.0


def test_where_no_way_leads_it_says_so():
    assert Island().distances([at(9, 0)]).get(at(2, 2)) is None
    assert Island().distances([at(9, 0)]).get(at(8, 5)) is not None and Island().distances([at(9, 0)]).get(-1) is None


def test_a_way_can_go_in_one_direction_only():
    assert Island().distances([at(9, 4)]).get(at(9, 5)) is None                              # there is no leaving it
    assert Island().distances([at(9, 5)]).get(at(9, 4)) == 5.0


def test_the_way_itself_place_by_place():
    way = [place for place, _ in Island().distances([at(5, 5)]).way(at(5, 0))]
    assert way[0] == at(5, 0) and way[-1] == at(5, 5) and len(way) == 6


def test_it_looks_no_farther_than_it_has_to():
    assert Island().distances([at(9, 0)], within=20.0).get(at(0, 5)) is None
    assert Island().distances([at(9, 0)], here=at(8, 0)).get(at(8, 0)) == 5.0


def test_the_copies_get_the_distances_but_not_the_way():
    far = pickle.loads(pickle.dumps(Island().distances([at(9, 0)])))
    assert far.get(at(0, 0)) == 45.0 and far.way(at(0, 0)) == []
