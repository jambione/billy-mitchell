"""Playing The Legend of Zelda by the book: `skills/guidebook.py` follows the guide, and this knows how to do what it says.

The guide says what to get and in which order, the cartridge says where it is, and Link gets it (`travels.py` above ground,
`dungeons.py` below).
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ...knowledge.objectives import GET, LEAVE, Objective
from ...skills import Stuck, TheEnd
from ...skills.guidebook import Following
from ...skills.rehearsing import Copies
from ...skills.unlocking import Locked
from ...skills.ways import Ways
from ...systems.nes.controller import START
from . import lore
from .dungeons import Delver, NoSword
from .link import Pad
from .memory import GANON, GOHMAS, HIS_PRICE, MONEY_OR_LIFE, MOST_BOMBS, TAKEN, THREE_DODONGOS, WALKING, Now
from .rom import (A_BRACELET_BELOW, A_HEART_BY_THE_SEA, ABOVE, BOMBS, BRACELET, FIRST, HEART_CONTAINER, KEY, LADDER, LEVELS,
                  MAGIC_KEY, MAGIC_SWORD, PUSH, SECOND, TRIFORCE, WHITE_SWORD, Rom)

HEARTS_FOR = {WHITE_SWORD: 5, MAGIC_SWORD: 12}
A_FEW_BOMBS = 3                            # that he wants to have on him when he sets out for most dungeons
TEN_ARROWS = 10
SOME_KEYS = 3                              # that he would buy for one goal
FIT = 0.7                                  # ... and so much of his health
HURT = 0.35                                # with less than that he gives up in a dungeon and gets well first


class Adventure(Following):
    """Whoever plays Zelda by the guide."""

    def __init__(self, session, folder: Path, say: Callable[[str], None] = print, copies: Copies | None = None,
                 todo: list[Objective] | None = None, rom: Rom | None = None) -> None:
        self.pad = Pad(session)
        self.link = Delver(self.pad, rom or Rom.load(), copies, say, self.milestone)
        self.say = say
        self.todo = lore.objectives() if todo is None else todo
        self.keep_a_journal(folder)
        self.link.ways = Ways(self.journal.folder / "ways")

    def close(self) -> None:
        if self.link.copies:
            self.link.copies.close()

    # --- the game as a whole ----------------------------------------------------------------------------
    def new_game(self) -> None:
        """The game's own menus: a new player without much of a name, and off he goes."""
        self.pad.reset()
        for _ in range(200):
            if (now := self.link.look()).mode == WALKING and now.playing:
                return
            self.pad.do((3, START), (20, 0))
        raise Stuck("the game doesn't begin")

    def save(self) -> bytes:
        return self.pad.save()

    def load(self, state: bytes) -> None:
        self.pad.load(state)

    def clock(self) -> int:
        return self.pad.frames

    def describe(self, o: Objective) -> str:
        return lore.describe(o)

    def can_do_without(self, o: Objective) -> bool:
        return self.may_leave_out(o)

    def may_leave_out(self, o: Objective) -> bool:
        if o.kind != GET or o.what in lore.NEEDED:
            return False
        rom = self.link.rom.in_quest(self._quest_of(o))
        if o.what == BRACELET:                               # is a dungeon behind a rock?
            doors = {rom.entrances[level] for level in LEVELS}
            return not any(secret.deed == PUSH and secret.room in doors for secret in rom.secrets)
        return o.what != MAGIC_KEY or rom.quest == FIRST     # later there are more locks than keys, and a key is 80 rupees

    def _quest_of(self, o: Objective) -> int:
        first_ends = next((g.line for g in self.todo if g.kind == LEAVE), o.line)
        return SECOND if o.line > first_ends else FIRST

    def what_helps(self, o: Objective, trouble: str, left_out: list[Objective]) -> list[Objective]:
        return sorted(left_out[::-1], key=self.may_leave_out)              # what he shouldn't have left out comes first

    def hard(self, o: Objective) -> bool:
        return o.what == TRIFORCE

    def put_right(self, trouble: list[str], safe: bytes) -> bytes:
        """Back to before it went wrong, and off again in better shape."""
        self.say(f"      that didn't work: {trouble[-1]}")
        self.load(safe)
        now = self.link.look()
        too = "is too hurt" if now.health < HURT * now.most_health else "has too few bombs" if (
            now.bombs < self._bombs_for(now)) else "has too little money" if now.rupees < self._money_for(now) else ""
        if now.level != ABOVE and too:
            self.say(f"      he {too} to go on here")
            try:
                self.link.come_out()
            except Stuck:
                self.load(safe)
        if self.link.look().level == ABOVE:
            self.link.get_well(FIT, 6)
        return self.save()

    # --- the kinds of objective ------------------------------------------------------------------------
    def _dungeon(self, o: Objective) -> int:
        """The number the game goes by for it."""
        return self.link.rom.dungeon(o.place % 10)

    def _go(self, o: Objective) -> None:
        if not self.link.look().piece(level := self._dungeon(o)):
            self._enter(level)

    def _bombs_for(self, now: Now, level: int | None = None) -> int:
        """How many he wants to have on him. Three Dodongos eat two each."""
        rom, level = self.link.rom, level or now.level
        several = any(rom.who(level, room) == THREE_DODONGOS for room in rom.around(level))
        return now.bag[MOST_BOMBS] - 2 if several else A_FEW_BOMBS

    def _money_for(self, now: Now, level: int | None = None) -> int:
        """What somebody in there asks of him, or costs him: every arrow is a rupee."""
        rom, level = self.link.rom, level or now.level
        who = {rom.who(level, room) for room in rom.around(level)}
        return HIS_PRICE if MONEY_OR_LIFE in who else TEN_ARROWS if who & (GOHMAS | {GANON}) else 0

    def _enter(self, level: int) -> None:
        """Be in this dungeon. If he isn't yet, he goes there fit and with something in his bag."""
        if (now := self.link.look()).level == level:
            return
        self.link.come_out()
        if self.link.look().swordless:
            self.link.get_the_sword_back()
        while (now := self.link.look()).bombs < self._bombs_for(now, level):
            self.link.buy(BOMBS)
        self.link.earn(self._money_for(now, level))
        self.link.get_well(FIT, 8)
        self.link.visit(self.link.rom.entrances[level])

    def _with_keys(self, o: Objective, level: int, do: Callable[[], None]) -> None:
        """Do that in this dungeon, and buy a key if there aren't enough of them, or see to his sword."""
        for bought in range(SOME_KEYS + 1):
            self._enter(level)
            try:
                return do()
            except NoSword:
                self.link.come_out()
            except Locked:
                if bought == SOME_KEYS or self.may_leave_out(o):
                    raise
                self.say("      he needs another key")
                self.link.come_out()
                self.link.buy(KEY)

    def _get(self, o: Objective) -> None:
        if o.place:
            return self._get_below(o)
        now = self.link.look()
        if o.what == HEART_CONTAINER:
            return self._get_a_heart(o)
        if o.what == BOMBS:
            if now.bombs:
                return
        elif now.has(o.what):
            return
        self.link.come_out()
        if (hearts := HEARTS_FOR.get(o.what, 0)) and now.most_health // 256 + 1 < hearts:
            raise Stuck(f"nobody gives him that before he has {hearts} hearts")
        if o.what == BRACELET:
            self.link.fetch_from(A_BRACELET_BELOW)
        else:
            self.link.buy(o.what)

    def _get_a_heart(self, o: Objective) -> None:
        """There are several about, each in a cave of its own."""
        self.link.come_out()
        now = self.link.look()
        about = [*self.link.caves(HEART_CONTAINER), *([A_HEART_BY_THE_SEA] if now.has(LADDER) else [])]
        mark = "" if now.quest == 1 else f", quest {now.quest}"        # there is one behind the same door in both
        rooms = {f"{room:02X}{mark}": room for room in about if not now.notes[room] & TAKEN}
        rooms = {name: rooms[name] for name in self.which(o, rooms) if name in rooms}
        if not rooms:
            return
        room = self.link.nearest_cave(rooms.values())
        if room == A_HEART_BY_THE_SEA:
            self.link.fetch_from(room)
        else:
            self.link.fetch(HEART_CONTAINER, room)
        self.it_was(o, f"{room:02X}{mark}")

    def _get_below(self, o: Objective) -> None:
        level, now = self._dungeon(o), self.link.look()
        if now.piece(level) or o.what not in (HEART_CONTAINER, TRIFORCE, BOMBS) and now.has(o.what):
            return
        self._with_keys(o, level, lambda: self.link.fetch_below(o.what))

    def _leave(self, o: Objective) -> None:
        try:
            self.link.rescue_zelda()
        except TheEnd:
            if self.todo[-1] is o or self.pad.quest > 1:
                raise
            self._go_on_to_the_second_quest()

    def _go_on_to_the_second_quest(self) -> None:
        """When everybody has been thanked the game begins once more, with other dungeons."""
        for _ in range(600):
            if (now := self.link.look()).quest == 2 and now.mode == WALKING and now.playing:
                return
            self.pad.do((3, START), (20, 0))
        raise Stuck("the second quest doesn't begin")

    def _beat(self, o: Objective) -> None:
        if not self.link.look().piece(level := self._dungeon(o)):
            self._with_keys(o, level, lambda: self.link.fight_the_boss(o.what))
