"""Reading a guide as a list of things to do, with a guide and a game made up for the purpose."""
import pytest

from billy.knowledge.objectives import (BUY, EARN, EVERYONE, EXPLORE, GET, GIVE, GO, JOIN, REST, SAVE, SELL, TRAIN, USE,
                                        VISIT, Find, Vocabulary, abbreviates, closest, read_objectives, sections,
                                        singular)

THINGS = {"IRON SPEAR": 40, "IRON HELM": 30, "IRON KNIFE": 10, "HERB": 5, "TONIC": 9, "OLD LAMP": 0, "BRASS KEY": 0}
PLACES = ("harbour", "hilltop", "old mine", "sunken hall", "the road")


def words() -> Vocabulary:
    return Vocabulary(
        place=lambda n: n.lower() if n.lower() in PLACES else None,
        thing=lambda p: closest(p, [(t, t) for t in THINGS], 0.8),
        people={"ada": "Ada", "bo": "Bo", "cy": "Cy"}, buildings={"lighthouse": "lighthouse"},
        outdoors=lambda p: p == "the road", leader="Ada", home="harbour", money="gold",
        sold=lambda t: THINGS[t] > 0, some=lambda t: 4)


def read(text: str, heading: str = "Harbour"):
    return read_objectives(f"# a. Start\n\n{heading}:\n{text}\n", words())


def only(text: str, kind: str):
    return [(o.who, o.what, o.count) for o in read(text) if o.kind == kind]


# --- names ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("many, one", [("Iron Knives", "Iron Knife"), ("Oak Staves", "Oak Staff"), ("Herbs", "Herb"),
                                       ("Glass", "Glass")])
def test_the_plural_of_a_name(many, one):
    assert singular(many) == one


def test_a_name_cut_short_by_the_game_is_recognised():
    assert abbreviates("CERAM KNFE", "Ceramic Knife") > 0.7 and not abbreviates("KNIFE", "Spear")
    names = [(1, "STEEL BAR"), (2, "STL HELMET"), (3, "SPEAR")]
    assert closest("Steel Bars", names) == 1 and closest("Steel Helmet", names) == 2
    assert closest("Umbrella", names) is None


# --- one sentence at a time ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, wanted", [
    ("Buy an Iron Spear for Ada.", [(("Ada",), "IRON SPEAR", 1)]),
    ("Buy Ada an Iron Spear and two Iron Knives.", [(("Ada",), "IRON SPEAR", 1), (("Ada",), "IRON KNIFE", 2)]),
    ("Buy Iron Helms for Ada and Bo.", [(("Ada", "Bo"), "IRON HELM", 1)]),
    ("Buy some Herbs for everybody.", [((EVERYONE,), "HERB", 4)]),
    ("Fight with Bo. Buy him a Tonic.", [(("Bo",), "TONIC", 1)]),
    ("If you want, buy an Iron Spear for Ada.", []),
    ("Buy an Umbrella for Ada.", []),
])
def test_what_to_buy_and_for_whom(text, wanted):
    assert only(text, BUY) == wanted


def test_the_maker_of_one_thing_is_the_maker_of_the_next():
    assert [what for _, what, _ in only("Buy the Iron Spear, Helm, and Knife for Bo.", BUY)] == [
        "IRON SPEAR", "IRON HELM", "IRON KNIFE"]


def test_things_that_arent_for_sale_are_got_and_used_not_bought():
    assert only("The old man will give you the Brass Key.", GET) == [((), "BRASS KEY", 1)]
    assert only("Use the Old Lamp to see your way.", USE) == [((), "OLD LAMP", 1)]
    assert only("Get Ada a Tonic.", GIVE) == [(("Ada",), "TONIC", 1)]                # one may be lying about already


@pytest.mark.parametrize("text, wanted", [
    ("Fight around here until Ada is at level 5.", [(("Ada",), 5, 1)]),
    ("Fight until Ada gets to level 6 and Bo to level 4.", [(("Ada",), 6, 1), (("Bo",), 4, 1)]),
    ("The level of the water is high.", []),
])
def test_how_strong_to_get(text, wanted):
    assert only(text, TRAIN) == wanted


def test_the_rest_of_what_a_guide_asks_for():
    assert only("Go to the Lighthouse.", VISIT) == [((), "lighthouse", 1)]
    assert only("Build up at least 1,500 gold.", EARN) == [((), 1500, 1)]
    assert only("Sell the Iron Knife.", SELL) == [((), "IRON KNIFE", 1)]
    assert only("Put Bo and Cy in the party.", JOIN) == [(("Bo", "Cy"), None, 0)]
    assert only("Put Bo in the party alone.", JOIN) == [(("Bo",), None, 1)]
    assert [o.kind for o in read("Rest at the inn. Save.")] == [GO, REST, SAVE]
    assert [o.kind for o in read("The rest is easy. This will save money.")] == [GO]


# --- the whole book -------------------------------------------------------------------------------------------------
BOOK = """\
Somebody's guide. Not part of it:

Harbour:
Buy a Herb for Ada.

# a. The Mine

Harbour:
Buy an Iron Spear for Ada.
Save.

The Road:
Walk north. Enter the town of Hilltop for a rest, then go on.

Old Mine - Recommended Level: 7
F1 Treasures: 1,200 gold, Herb x2,
Iron Helm
B1 Treasures: Old Lamp

Old Mine:
Use the Brass Key on the gate. Go left.
Boss: The Foreman

# b. Afterwards

Harbour:
Sell the Iron Spear.

# c. Appendix

Harbour:
Buy a Tonic for Ada.
"""


def test_a_book_becomes_a_list_in_order():
    todo = read_objectives(BOOK, words(), first="mine", last="appendix")
    assert [(o.kind, o.place) for o in todo] == [
        (GO, "harbour"), (BUY, "harbour"), (SAVE, "harbour"), (GO, "hilltop"), (REST, "hilltop"),
        (TRAIN, "hilltop"), (EXPLORE, "old mine"), (GO, "harbour"), (SELL, "harbour")]
    mine = todo[6]
    assert mine.finds == (Find("F1", None, 1200), Find("F1", "HERB", 0, 2), Find("F1", "IRON HELM"),
                          Find("B1", "OLD LAMP"))
    assert mine.uses == ("BRASS KEY",) and mine.bosses == ("The Foreman",) and todo[5].what == 7
    lines = BOOK.splitlines()
    assert all(lines[o.line - 1] for o in todo) and "Iron Spear for Ada" in lines[todo[1].line - 1]


def test_shopping_for_somebody_left_behind_means_they_are_along_again():
    book = """# a. Start

Harbour:
Put Cy in the party, leaving Bo behind. Now head to Hilltop.

Hilltop:
Rest.

Harbour:
Save. Then go back up.

Hilltop:
Buy Iron Helms for Bo and Cy. Buy Ada a Tonic.
Buy an Iron Spear for Bo.
"""
    todo = read_objectives(book, words())
    kinds = [(o.kind, o.place) for o in todo]
    at = kinds.index((SAVE, "harbour")) + 1
    assert kinds[at] == (JOIN, "harbour") and set(todo[at].who) >= {"Bo", "Cy"}
    assert sum(o.kind == JOIN for o in todo) == 2                            # he says it once, and it is noticed once
    assert [o.line for o in todo] == sorted(o.line for o in todo)


def test_only_the_chapters_asked_for_are_read():
    assert [s.heading for s in sections(BOOK)][1:] == ["Harbour", "Harbour", "The Road", "Old Mine", "Old Mine",
                                                       "Harbour", "Harbour"]
    assert {s.chapter for s in sections(BOOK, "mine", "afterwards")} == {"a. The Mine"}
