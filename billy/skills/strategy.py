"""How little is enough: what to leave out the next time round, and whether that paid.

The first time through a guide Billy does what it says. That is more than he needs, so from then on he tries less: less
training, no fighting for the money for gear he may be able to do without, and no going out of his way for things that
only make it easier. One change in every whole playthrough would take for ever. So the guide is cut into stretches, each ending with something hard, and he changes something in
many of them at once, but never in two in a row: what a change costs may only show in the stretch after it, where the
strength or the money is missing. If the two together were quicker than ever before he stays with it. If not, he goes
back to how it was and tries smaller steps, one thing at a time, until there is nothing left to try.
"""
from __future__ import annotations

from dataclasses import dataclass, field

STEPS = 6                      # the first step down is a sixth of the way
WITHOUT, WITH = 1, 2           # whether to have something is a setting too: do without it, or go to the trouble


@dataclass
class Stretch:
    """What he knows about one stretch of the guide. Its settings are how far to train somebody, and whether to go to the
    trouble of having something."""
    best: dict[str, int] = field(default_factory=dict)       # setting -> how much, in the quickest way he knows
    frames: int = 0                                          # how long the stretch took that way
    short: dict[str, int] = field(default_factory=dict)      # setting -> the most that turned out to be too little
    idle: list[str] = field(default_factory=list)            # settings that made no difference last time
    trying: list[str] = field(default_factory=list)          # those he makes do with less of this time
    used: dict[str, int] = field(default_factory=dict)       # this time round: the settings, ...
    spent: int = 0                                           # ... and how long it has taken
    at_once: bool = True                                     # try less of everything at once, or of one thing?
    tries: int = 0

    def least(self, which: str) -> int:
        return self.short.get(which, 0) + 1

    def enough(self, which: str, asked: int) -> int:
        """How much has been enough so far. What was enough once stays enough, whatever bad luck he has had since."""
        return self.best.get(which, asked)

    def left(self) -> list[str]:
        """What there could still be less of."""
        return [which for which, much in self.best.items() if much > self.least(which) and which not in self.idle]

    def less(self, which: str) -> int:
        """How much to try next: a big step down where little is known, smaller ones the closer he gets."""
        much, least = self.best[which], self.least(which)
        return max(least, much - max(1, (much - least) // STEPS))

    def settle(self, after: Stretch) -> None:
        """He tried less here. Keep it if that paid, this stretch and the one after it taken together."""
        self.tries += 1
        less = [which for which in self.trying if self.used.get(which, self.best[which]) < self.best[which]]
        if self.spent + after.spent < self.frames + after.frames:
            self.best.update(self.used)
            self.frames, after.frames = self.spent, after.spent
        elif len(less) > 1:
            self.at_once = False                             # no telling which of them it was
        else:
            self.short.update((which, self.used[which]) for which in less)


@dataclass
class Strategy:
    """How strong to be, and what to go to any trouble for, on each stretch of the guide."""
    stretches: dict[str, Stretch] = field(default_factory=dict)            # in the order of the guide
    at: str = ""                                                           # the one he is in
    training: str = ""                                                     # the training he did last, ...
    trained_at: str = ""                                                   # ... and the stretch that was in
    frames: int = 0                                                        # his quickest playthrough

    @classmethod
    def read(cls, written: dict) -> Strategy:
        return cls(**{**written, "stretches": {k: Stretch(**v) for k, v in written["stretches"].items()}})

    def enter(self, stretch: str) -> None:
        if stretch != self.at:                               # keep them in the order he comes to them
            self.at, self.stretches[stretch] = stretch, self.stretches.pop(stretch, Stretch())

    def took(self, frames: int) -> None:
        self.stretches[self.at].spent += frames

    def planned(self, stretch: str, which: str, asked: int) -> int:
        """How much of something it is going to be on that stretch this time, where the guide asks for `asked`."""
        s = self.stretches.get(stretch) or Stretch()
        return s.less(which) if which in s.trying else s.enough(which, asked)

    def aim(self, which: str, asked: int) -> int:
        """The same for where he is, now that it has come to it."""
        self.stretches[self.at].used[which] = much = self.planned(self.at, which, asked)
        return much

    def level(self, which: str, asked: int, now: int) -> int:
        """How far to train somebody who is at level `now`."""
        self.training, self.trained_at = which, self.at
        return now if now >= self.stretches[self.at].enough(which, asked) else self.aim(which, asked)

    def worth_it(self, which: str) -> bool:
        """Is this worth the trouble: fighting for the money it costs, or going to get it?"""
        return self.aim(which, WITH) == WITH

    def missed(self, which: str) -> None:
        """He did without it, and had to go back for it. Never again."""
        for s in self.stretches.values():
            if s.used.get(which) == WITHOUT:
                s.short[which], s.used[which] = WITHOUT, WITH
                s.best[which] = WITH

    def beaten(self, level: int) -> None:
        """That wasn't strong enough, and he is going to train one more: he should have done so the last time he
        trained."""
        if self.training:
            s = self.stretches[self.trained_at]
            s.short[self.training] = max(level, s.short.get(self.training, 0))
            s.used[self.training] = level + 1

    def finish(self, frames: int) -> bool:
        """The playthrough is over: settle what paid, and what to try next. Was it his quickest?"""
        self.stretches = {name: s for name, s in self.stretches.items() if s.spent}          # the guide may have changed
        row = list(self.stretches.values())
        for before, s, after in zip([Stretch(), *row], row, [*row[1:], Stretch()]):
            if s.trying:
                s.settle(after)
            elif not before.trying:                          # else it wasn't as it has been before
                s.frames = min(s.frames or s.spent, s.spent)
        for s in row:
            s.best = {**s.used, **s.best}                    # whatever came up for the first time
            s.idle = [which for which in s.best if which not in s.used]
            s.used, s.spent, s.trying = {}, 0, []
        self._try_less(row)
        self.at = self.training = self.trained_at = ""
        better = not self.frames or frames < self.frames
        self.frames = frames if better else self.frames
        return better

    def begin_again(self) -> None:
        """This playthrough isn't going to be finished: it says nothing about what pays."""
        for s in self.stretches.values():
            s.used, s.spent = {}, 0
        self.at = self.training = self.trained_at = ""

    def _try_less(self, row: list[Stretch]) -> None:
        """Next time, wherever there is something left to try, but no two in a row: first what has waited longest."""
        for i in sorted(range(len(row)), key=lambda i: row[i].tries):
            if not any(s.trying for s in row[max(0, i - 1):i + 2]):
                row[i].trying = row[i].left() if row[i].at_once else row[i].left()[:1]

    @property
    def settled(self) -> bool:
        """Nothing left to try: he knows no quicker way."""
        return bool(self.frames) and not any(s.left() for s in self.stretches.values())
