"""Reading a guide that marks what counts (`billy/knowledge/signposts.py`)."""
from billy.knowledge.objectives import BEAT, GET, GO
from billy.knowledge.signposts import Signs, read_signposts

SIGNS = Signs(things={"Lantern": "lantern", "Boots": "boots", "Heavy Boots": "heavy boots", "Heart": "heart", "Crown": "crown",
                      "Soap": "soap"},
              places={"Cellar One": 1, "Cellar Two": 2}, bosses={"Toad King": "toad"}, unmarked={"old rope": "rope"},
              several=frozenset({"heart", "crown"}))

GUIDE = """
| 1. Things to know |
  * The -=CROWN=- is what it is all about.

+=======+
| 2. Before you see Cellar One |
+=======+
Itinerary:  1 heart, the boots

HEART 1:
  * Take the old rope from the wall.  Mind the -=SOAP=-, but you don't need to take that yet.

  * Go left two rooms, then into the
    shed and pick up the -=HEAVY
    BOOTS=- (20 coins)
    There is a Lantern as well, but don't buy it.

    ________
   |BB.  BBB|    Map:  Location of -=HEART=- 1
   |BB   BBB|      * Go in and get your -=HEART=-!
    ¯¯¯¯¯¯¯¯

| 3. Cellar One, "The Drain" |

Note: Be sure to have bought -=SOAP=- before you come here.

Treasure: Lantern, 1 Heart, 1 Crown

Map: -=X=-

  * Light the -=LANTERN=- that you find there.  Your -=HEAVY BOOTS=- help.

BOSS: The Toad King (a toad) - 3 hits
            Hit him with the old rope.

| 4. Cellar Two, "The Well"  |

Treasures: 1 Crown

  * Go back for the -=LANTERN=- if you lost it.

| 5. Thanks |
  * To the -=HEART=- of all of you.
"""


def read():
    return [(o.kind, o.place, o.what, o.count) for o in read_signposts(GUIDE, SIGNS, r"^2\.", r"^5\.")]


def test_everything_in_the_order_the_book_comes_to_it():
    assert read() == [
        (GET, None, "rope", 1), (GET, None, "heavy boots", 1), (GET, None, "heart", 1),
        (GET, None, "soap", 1), (GO, 1, None, 1), (GET, 1, "lantern", 1), (BEAT, 1, "toad", 1),
        (GET, 1, "heart", 2), (GET, 1, "crown", 1),
        (GO, 2, None, 1), (GET, 2, "crown", 2)]


def test_every_objective_says_where_in_the_guide_it_is():
    lines = GUIDE.splitlines()
    for o in read_signposts(GUIDE, SIGNS, r"^2\.", r"^5\."):
        assert o.line and (o.what != "heavy boots" or "Go left two rooms" in lines[o.line - 1])
        assert o.kind != GO or "Cellar" in lines[o.line - 1]
