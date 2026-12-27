"""Things Billy can do in more than one game.

A skill is written once, against what it needs from a game, and never against any particular game. What it needs
are the abstract methods of its class, so a new game gets the skill by filling those in, and Python refuses to
start if one is missing. The skills build on each other:

    find the way          wayfinding.py    the cheapest walk to anything, across maps, stairs and doors
    ride                  wayfinding.py    where feet can't go: a boat, a horse, whatever waits where he left it
    travel                travelling.py    actually getting there, through fights, talk, crowds and locked doors,
                                           and up to people who won't hold still
    rehearse              rehearsing.py    play it through on copies of the game first, then do what went best
    win a fight           battling.py      just hit, or work it out round by round, or run; remember what works
    look after the party  caring.py        heal without waste, and know when to turn back
    train                 training.py      fight near home until strong or rich enough, skipping fights not worth it
    shop                  shopping.py      get what's needed for whoever needs it, earning the money first
    dress                 outfitting.py    everybody in the best there is, found or bought; the rest is sold
    explore               exploring.py     work through a list: things to find, people to ask, a boss to beat
    follow a guide        guidebook.py     carry out a guide's objectives, check each, and do better every time
    play a role           questing.py      all of that together, for a game with a party
    run and jump          leaping.py       work out every step and jump on copies of the game, and get there; in a
                                           fight also: just have a go, a thousand times, and keep the best
    cross the land        crossing.py      the same, led by a map with gravity (footing.py) or one seen from
                                           above (strolling.py), to any place on it
    hunt for supplies     hunting.py       shoot whoever is about, for what they leave behind
    beat somebody big     duelling.py      wear somebody down who hits back
    clear a room          clearing.py      beat everybody in it, all at once or bit by bit
    use the right item    wielding.py      find out what works on what, spare what runs out, say what is missing
    find the keys         unlocking.py     through locked doors, fetching the keys in the right order
    find what is hidden   searching.py     push blocks, sound out walls, look under things; one step or several

What helps them: ways.py keeps the ways he knows by heart, journal.py what he learns from one playthrough to the next,
and strategy.py decides what to leave out next time.

`python run.py --skills` prints them with the games that have them. The tactics in `knowledge/skills.py` are
something else: ideas for a jump or a stomp that seed a search, picked by how alike two situations look.
"""
from __future__ import annotations

from abc import ABC
from typing import ClassVar


class Stuck(Exception):
    """The game did not do what every attempt expected. The message says what, in plain words."""


class Weary(Exception):
    """Too badly hurt to go on, and nothing left to heal with."""


class WipedOut(Exception):
    """Nobody is left standing."""


class NeedsHelp(Exception):
    """He has tried what he knows and can't get on. The message says at what."""


class Enough(Exception):
    """He was asked to stop, and has just saved."""


class TheEnd(Exception):
    """The story is over: he has seen the ending."""


class Skill(ABC):
    """Something Billy can do in any game that fills in the abstract methods."""

    name: ClassVar[str] = ""

    def say(self, text: str) -> None:
        """What he is up to, for whoever is listening."""

    def milestone(self) -> None:
        """Something worth keeping has just been done. Whoever keeps a journal saves here."""

    @classmethod
    def about(cls) -> str:
        return (cls.__doc__ or "").strip().split("\n\n")[0].replace("\n", " ").replace("    ", "")

    @classmethod
    def needs(cls) -> list[str]:
        """What a game has to provide for this one, beyond the skills it builds on."""
        inherited = set().union(*(getattr(b, "__abstractmethods__", ()) for b in cls.__bases__))
        return sorted(set(getattr(cls, "__abstractmethods__", ())) - inherited)


def know_how() -> list[type[Skill]]:
    """Every skill he has, each after the ones it builds on."""
    from . import (battling, caring, clearing, crossing, duelling, exploring, guidebook, hunting, leaping,  # noqa: F401
                   outfitting, questing, rehearsing, searching, shopping, training, travelling, unlocking,
                   wayfinding, wielding)
    found: list[type[Skill]] = []

    def add(cls: type) -> None:
        for sub in cls.__subclasses__():
            if sub.__dict__.get("name") and sub.__module__.startswith(__name__) and sub not in found:
                found.append(sub)
            add(sub)

    add(Skill)
    return sorted(found, key=lambda c: (len([b for b in c.__mro__ if b in found]), c.name))


def report(players: dict[str, tuple[type, ...]]) -> str:
    """The skills in plain words, with the games that have each. `players`: game -> its classes that have skills."""
    lines = []
    for skill in know_how():
        games = [g for g, classes in players.items() if any(issubclass(c, skill) for c in classes)]
        lines += [f"{skill.name}", f"    {skill.about()}", f"    used in: {', '.join(games) or 'no game yet'}",
                  f"    a new game provides: {', '.join(skill.needs()).replace('_', ' ') or 'nothing more'}"]
    return "\n".join(lines)
