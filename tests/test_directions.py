"""Reading a guide that tells its way in whole sentences (`billy/knowledge/directions.py`), and one saved as rich text."""
from billy.knowledge.directions import Names, read_directions
from billy.knowledge.objectives import BEAT, GET, GO, LEAVE
from billy.knowledge.rtf import is_rtf, plain

NAMES = Names(things={"Rope": "rope", "Silver Coin": "coin", "Lantern": "lantern", "Mirror": "mirror"},
              places={"Well": "WELL", "Cellar": "CELLAR", "Attic": "ATTIC"}, bosses={"Toad King": "toad"},
              counted={"key": "key"}, start="WELL")

GUIDE = """Contents
  2.1  THE OLD WELL

==============(1.4  WHAT YOU HAVE)==============
You will find a Mirror in a drawer.

==============(2.1  THE OLD WELL)==============
You begin in the Well. Walk left and pick up the Rope, then climb it to
find two more Silver Coins.

Go back to the room where you found the Rope. If you want to, find the
Mirror here. We'll reach the Attic much later. Take the stairs leading
down to the Cellar.

==============(2.2  THE CELLAR)==============
When you enter the Cellar, open the door with five keys and locate the
Lantern. A second jump reveals a Silver Coin; use the Lantern.

In the corner you will find three keys.

MINI-BOSS: THE TOAD KING

Find yourself a corner, and hit him with the Rope.

Climb up to the Attic. You have ten minutes to escape!

==============(2.3  THANKS)==============
Find the Lantern in all of us.
"""


def read(text=GUIDE):
    return [(o.kind, o.place, o.what or "", o.count) for o in read_directions(text, NAMES, first="^2.1", last="^2.3")]


def test_what_there_is_to_be_had_where_and_who_is_in_the_way():
    assert read() == [
        (GET, "WELL", "rope", 1), (GET, "WELL", "coin", 2),
        (GO, "CELLAR", "", 1), (GET, "CELLAR", "lantern", 1), (GET, "CELLAR", "coin", 1), (GET, "CELLAR", "key", 3),
        (BEAT, "CELLAR", "toad", 1), (GO, "ATTIC", "", 1), (LEAVE, "ATTIC", "", 1)]


def test_every_objective_says_where_in_the_guide_it_is():
    lines = GUIDE.splitlines()
    rope, coins, *_ = read_directions(GUIDE, NAMES, first="^2.1", last="^2.3")
    assert "pick up the Rope" in lines[rope.line - 1] and rope.chapter == "2.1 THE OLD WELL"
    assert coins.line in (rope.line, rope.line + 1)


def test_rich_text_is_read_as_what_it_shows():
    rich = (r"{\rtf1\ansi{\fonttbl\f0\fswiss Helvetica;}{\colortbl;\red255\green255\blue255;}{\*\expandedcolortbl;;}"
            "\n" r"\f0\fs24 \cf0 Pick up the Rope\'92s end\par" "\n" r"a\tab b\~c \{d\} \\e\line \u8212 -\u228 ?h" "\\\n" "last}")
    assert is_rtf(rich) and not is_rtf(GUIDE)
    assert plain(rich) == "Pick up the Rope\u2019s end\na\tb c {d} \\e\n\u2014\u00e4h\nlast"


def test_a_guide_reads_the_same_in_rich_text():
    rich = r"{\rtf1\ansi " + GUIDE.replace("\\", "\\\\").replace("\n", "\\\n") + "}"
    assert read(plain(rich)) == read()
