"""Following a guide: its objectives in order, each checked against the game itself, and better every time round.

`knowledge/objectives.py` turns a guide's text into a list of objectives. This skill carries them out one after
the other. The game is saved after each, and along the way too, whenever something worth keeping has been done. So a
session can stop anywhere and the next one goes on from there, and a mishap costs only what came after the last save.

How each kind of objective is carried out, and what to do when something goes wrong, is up to whoever builds on this:
one method per kind, `_get` for GET and so on. `questing.py` does it for games with a party to look after.

How far he is and what he has learned is kept in the same folder (`journal.py`): the best time for every objective, to
hold the next playthrough against, what each of them used up, and how little is enough on each stretch of the guide
(`strategy.py`). The first time he does what the guide says, after that less and less, keeping what paid. If he finds
he can't do without something he left out, he goes back for it, and won't leave it out again.
"""
from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Iterable, Sequence
from itertools import takewhile
from pathlib import Path
from typing import ClassVar

from ..knowledge.objectives import GO, Objective
from . import Enough, NeedsHelp, Skill, Stuck, TheEnd, Weary, WipedOut
from .journal import Journal
from .strategy import WITH, WITHOUT

TRIES = 5                      # how often he goes at an objective before he says he's stuck
SECOND = 60                    # frames


class Following(Skill):
    """Carry out a guide's objectives in order, check each against the game, and do better every time round."""

    name = "follow a guide"

    optional: ClassVar[frozenset[str]] = frozenset()        # kinds of objective the story goes on without
    todo: list[Objective]
    journal: Journal
    doing = ""                           # the objective he is at, in words, for whoever is watching
    _began = 0                           # when he began it
    _along: bytes | None = None          # the last save along the way that is still worth going back to
    _spent: Sequence[float] | None = None                   # what he had used up when he began it
    _enough: Callable[[], bool] = staticmethod(lambda: False)

    # --- what a game provides --------------------------------------------------------------------------
    @abstractmethod
    def new_game(self) -> None:
        """Start from the very beginning."""

    @abstractmethod
    def save(self) -> bytes:
        """The whole game as it is."""

    @abstractmethod
    def load(self, state: bytes) -> None:
        """Put a saved game back."""

    @abstractmethod
    def clock(self) -> int:
        """Frames played so far."""

    @abstractmethod
    def describe(self, o: Objective) -> str:
        """An objective in a few plain words."""

    @abstractmethod
    def put_right(self, trouble: list[str], safe: bytes) -> bytes:
        """Something went wrong, for the reasons in `trouble`, the last one last. Get into a state worth trying again
        from, and return the save to fall back on if it goes wrong again; so far that was `safe`."""

    # Most games have something to say here too, but can do without.
    def turn_to(self, o: Objective, afresh: bool) -> None:
        """He is about to begin with this one, or (not `afresh`) to go on with it."""

    def still_out(self, o: Objective) -> int:
        """How many things on an objective's list he hasn't got yet."""
        return 0

    def can_do_without(self, o: Objective) -> bool:
        """Does the story go on without this one? Then he leaves it out if it won't work."""
        return o.kind in self.optional

    def may_leave_out(self, o: Objective) -> bool:
        """Might he be quicker without this one? Then he tries that some time, though the guide asks for it."""
        return False

    def what_helps(self, o: Objective, trouble: str, left_out: list[Objective]) -> list[Objective]:
        """He is stuck at `o`. Which of the things he left out may get him on, the most likely first?"""
        return left_out[::-1]

    def used_up(self) -> Sequence[float]:
        """How much he has used up so far, since whenever, of everything he has to have enough of."""
        return ()

    def hard(self, o: Objective) -> bool:
        """Does a stretch of the guide end with this one?"""
        return False

    def open_journal(self, folder: Path) -> Journal:
        return Journal.open(folder)

    def close(self) -> None:
        """No more playing: let go of whatever was opened for it."""

    def keep_a_journal(self, folder: Path) -> None:
        self.journal = self.open_journal(Path(folder))

    # --- from the first objective to the last ----------------------------------------------------------
    def play(self, enough: Callable[[], bool] = lambda: False) -> bool:
        """Carry on from where he left off. True once the guide is done, False if `enough` stopped him."""
        j, self._enough = self.journal, enough
        state = j.checkpoint()
        self.new_game() if state is None else self.load(state)
        self._find_the_page()
        self._along = j.along()
        try:
            while j.next < len(self.todo):
                if enough():
                    return False
                if not j.part and self._skips(j.next):
                    self._pass_over(self.todo[j.next])
                else:
                    self.carry_out(self.todo[j.next])
        except Enough:
            return False
        except TheEnd:
            self.say("The end!")
        minutes, best = j.frames / SECOND / 60, j.strategy.frames / SECOND / 60
        better = j.strategy.finish(j.frames)
        self.say(f"Playthrough {j.playthrough} done in {minutes:.0f} min of play"
                 + ("" if not j.finished else f": {best - minutes:.1f} min quicker than ever before" if better
                    else f" (his best is {best:.0f})"))
        j.finished.append(j.frames)
        j.playthrough, j.next, j.at, j.frames, j.left_out = j.playthrough + 1, 0, "", 0, []
        j.save()
        return True

    # --- leaving things out, and going back for them ---------------------------------------------------
    def _skips(self, i: int) -> bool:
        """Does he leave this one out this time?"""
        o = self.todo[i]
        if not self.may_leave_out(o):
            return False
        if o.kind == GO:                                    # there is no point in going where he won't do anything
            visit = list(takewhile(lambda k: self.todo[k].kind != GO, range(i + 1, len(self.todo))))
            return bool(visit) and visit[-1] + 1 < len(self.todo) and all(map(self._skips, visit))
        return self.journal.strategy.planned(self._stretch(i), self._key(o), WITH) == WITHOUT

    def _pass_over(self, o: Objective) -> None:
        j = self.journal
        self.say(f"[{j.next + 1}/{len(self.todo)}] {self.describe(o)}: not this time")
        self._note_the_choice(o)
        if o.kind != GO:
            j.left_out.append(self._key(o))
        self._turn_the_page(0)

    def _note_the_choice(self, o: Objective) -> None:
        """Whether he does it or not: at the end he wants to know which of it paid."""
        self.journal.strategy.enter(self._stretch(self.journal.next))
        if o.kind != GO and self.may_leave_out(o):
            self.journal.strategy.aim(self._key(o), WITH)

    def _go_back(self, o: Objective, trouble: str) -> Objective | None:
        """Get one of the things he left out, after all. None if there is nothing left that might help."""
        j, state = self.journal, self.save()
        for missed in self.what_helps(o, trouble, [o for o in self.todo if self._key(o) in j.left_out]):
            self.say(f"      he can't do without after all: {self.describe(missed)}")
            j.left_out.remove(self._key(missed))
            try:
                getattr(self, f"_{missed.kind}")(missed)
            except (Weary, WipedOut, Stuck) as e:
                self.say(f"      but he can't get it: {e}")
                self.load(state)
                continue
            return missed
        return None

    def ahead(self, until: Callable[[Objective], bool]) -> list[float] | None:
        """What the objectives after this one used up last time, up to the first one of which `until` is true and including
        it. None if there is one he doesn't know about."""
        j, sums = self.journal, [0.0] * len(self.used_up())
        for i in range(j.next + 1, len(self.todo)):
            if not self._skips(i):
                if (took := j.took.get(self._key(self.todo[i]))) is None:
                    return None
                sums = [a + b for a, b in zip(sums, took)]
            if until(self.todo[i]):
                break
        return sums

    # --- one of many -----------------------------------------------------------------------------------
    def which(self, o: Objective, alike: Iterable[str]) -> list[str]:
        """A guide says "another tank" and there are several, called `alike`. Which can it be? The first time round
        whichever he gets, unless another objective is about it. From then on it is always that one: else leaving one of
        them out would only mean that he takes it for the next, and he'd never know what each of them is worth."""
        meant = self.journal.meant
        if (one := meant.get(self._key(o))) is not None:
            return [one]
        return [thing for thing in alike if thing not in meant.values()]

    def it_was(self, o: Objective, thing: str) -> None:
        self.journal.meant[self._key(o)] = thing

    def _key(self, o: Objective) -> str:
        return f"{o.line}: {self.describe(o)}"

    def _find_the_page(self) -> None:
        """Pick up at the objective he was at, wherever it is now: the guide may be read better than last time."""
        j = self.journal
        keys = [self._key(o) for o in self.todo]
        if j.at and (j.next >= len(keys) or keys[j.next] != j.at):
            line, j.part = int(j.at.split(":")[0]), j.part if j.at in keys else 0
            j.next = keys.index(j.at) if j.at in keys else sum(o.line < line for o in self.todo)

    def carry_out(self, o: Objective) -> None:
        """Do one objective, whatever it takes, and write down how it went."""
        j, words = self.journal, self.describe(o)
        self.doing = words
        self.say(f"[{j.next + 1}/{len(self.todo)}] {words}")
        self._note_the_choice(o)
        self.turn_to(o, not self._along)
        self._spent = None if self._along else self.used_up()
        self._began, safe, left = self.clock() - j.part, self.save(), self.still_out(o)
        if self._along:
            self.load(self._along)
        trouble: list[str] = []
        fetched: Objective | None = None                    # what he has just gone back for
        while True:
            try:
                if trouble:
                    safe = self.put_right(trouble, safe)
                getattr(self, f"_{o.kind}")(o)
                if fetched:
                    j.strategy.missed(self._key(fetched))
                break
            except TheEnd:
                self._write_down(o, words, self.clock() - self._began, trouble)
                raise
            except Weary:
                trouble.append("too hurt to go on")
            except WipedOut:
                trouble.append("everyone fell")
            except Stuck as e:
                trouble.append(str(e))
            if left > (left := self.still_out(o)):
                trouble = trouble[-1:]                      # he's getting somewhere: no reason to give up yet
            if trouble.count(trouble[-1]) > 1:
                if self.can_do_without(o):
                    self.say(f"      skipping that: {trouble[-1]}")
                    self.load(safe)
                    break
                if j.left_out:
                    self.load(safe)
                    if fetched := self._go_back(o, trouble[-1]):
                        safe, trouble = self.save(), []
                        self.milestone()
                        continue
            if len(trouble) == TRIES:
                raise NeedsHelp(f"{words}: {trouble[-1]}")
        self._write_down(o, words, self.clock() - self._began, trouble)

    def _stretch(self, i: int) -> str:
        """A stretch of the guide ends with something hard. Which one does this objective belong to?"""
        return next((f"{o.line}: {self.describe(o)[:40]}" for o in self.todo[i:] if self.hard(o)), "the end")

    def milestone(self) -> None:
        """Save along the way. If he has been asked to stop, this is as good a moment as any."""
        self._along = self.save()
        self.journal.save_along(self._along, self.clock() - self._began)
        if self._enough():
            raise Enough

    def _write_down(self, o: Objective, words: str, frames: int, trouble: list[str]) -> None:
        j, key = self.journal, self._key(o)
        best = j.best.get(key)
        if best is None or frames < best:
            j.best[key] = frames
        if self._spent is not None:
            j.took[key] = [now - then for now, then in zip(self.used_up(), self._spent)]
        j.note(playthrough=j.playthrough, line=o.line, objective=words, frames=frames, trouble=trouble,
               used=j.took.get(key, []))
        j.strategy.took(frames)
        self._turn_the_page(frames)
        if frames > 10 * SECOND:
            against = f" ({(frames - best) / SECOND:+.0f}s against his best)" if best else ""
            self.say(f"      done in {frames / SECOND / 60:.1f} min{against}")

    def _turn_the_page(self, frames: int) -> None:
        j = self.journal
        j.next, j.frames, j.part, self._along = j.next + 1, j.frames + frames, 0, None
        j.at = self._key(self.todo[j.next]) if j.next < len(self.todo) else ""
        j.save(self.save())
