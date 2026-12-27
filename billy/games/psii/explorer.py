"""Exploring a dungeon for what a guide says is in it (`skills/exploring.py` decides where to look next).

The cartridge tells where the chests are. What isn't in a chest (a letter on a dead man, a girl to rescue) is
found by searching the things standing about on the floor the guide names, and what isn't lying about at all by
asking the people there.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from functools import lru_cache

from ...knowledge.objectives import Boss, Find
from ...skills import Stuck
from ...skills.exploring import AT_THEIR_BEST, Exploring, Lead
from . import hands as H
from . import lore
from .errands import MUSIK, SMALL_KEY, Errands
from .memory import Now, byte, chest_locked, chest_open, dealt_with, word
from .rom import LUTZ, LUTZ_HALL, NOAH, PEOPLE, Spot, Thing

Standing = tuple[int, Thing]             # (map, what stands there)


class Explorer(Errands, Exploring):

    def maps(self, place: int | str) -> list[int]:
        """Every map of a place the guide names."""
        if isinstance(place, str):
            return [m for floor in lore.DUNGEONS[place].values() for m in floor]
        return [place]

    def inside(self, place: int | str) -> bool:
        return self.spot()[0] in self.maps(place)

    # --- chests and things ------------------------------------------------------------------------------
    def opened(self, chest: int) -> bool:
        return chest_open(self.hands.ram, chest)

    def stand_at(self, m: int, thing: Thing) -> None:
        """Walk up to something and turn to it."""
        self.approach(lambda: self._round(m, thing), f"what stands at {(thing.x, thing.y)} on map {m:#x}")

    def _round(self, m: int, thing: Thing) -> dict[Spot, tuple[int, int]]:
        """Everywhere to stand for it, and the way to face from there."""
        return self.world.beside(m, self.world.cells(thing) or [(thing.x, thing.y)])

    def open_chest(self, m: int, thing: Thing) -> None:
        """Go to a chest, unlock it if it needs it, and take what's in it."""
        before = self.hands.now()
        for _ in range(4):
            if self.opened(thing.chest):
                break
            self.stand_at(m, thing)
            if chest_locked(self.hands.ram, thing.chest):
                self.unlock(lambda ram: not chest_locked(ram, thing.chest), "the chest")
            self.hands.search()
        if not self.opened(thing.chest):
            raise Stuck(f"the chest at {(thing.x, thing.y)} on map {m:#x} won't open")
        self._report(before)

    def search(self, m: int, thing: Thing) -> None:
        before = self.hands.now()
        self.stand_at(m, thing)
        self.hands.search()
        self._report(before)

    def challenge(self, m: int, boss: Thing) -> None:
        """Walk up to somebody and start the fight they have been waiting for."""
        self.stand_at(m, boss)
        self.hands.search()

    def fill(self, m: int, slot: Thing) -> None:
        """Put into a slot whatever fits."""
        self.stand_at(m, slot)
        self.unlock(lambda ram: dealt_with(ram, slot.id), "the slot")

    def open_up(self, gate: Spot) -> None:
        """One door has neither lock nor key: it listens for a tune. And Dark Force lets nobody past."""
        door = self.world.doors.get(gate)
        if door is not None and door.id in lore.BOSSES.values():
            self.patch_up(AT_THEIR_BEST)
            self.challenge(gate[0], door)
            return
        if door is None or door.id not in lore.OPENED_BY_MUSIK:
            super().open_up(gate)
            return
        m, piano = lore.OPENED_BY_MUSIK[door.id]
        player = next((p.who for p in self.hands.now().party if p.alive and p.plays_piano), None)
        if player is None:
            raise Stuck("nobody here can play the piano")
        self.stand_at(m, self.world.thing(m, lambda t: t.id == piano))
        self.cast(player, MUSIK)
        if not dealt_with(self.hands.ram, door.id):
            raise Stuck("the door doesn't care for the tune")

    def _report(self, before: Now) -> None:
        now = self.hands.now()
        news = [item.name.title() for i, item in enumerate(self.rom.items)
                for _ in range(now.carries(i) - before.carries(i))]
        if now.money > before.money:
            news.append(f"{now.money - before.money} meseta")
        self.say(f"      found {', '.join(news)}" if news else "      nothing there")

    # --- people -----------------------------------------------------------------------------------------
    def people(self, place: int | str) -> Iterator[Lead]:
        for m in self.maps(place):
            for t in self.world.map(m).things:
                if t.kind in PEOPLE and (now := self._whereabouts(m, t)):
                    yield Lead((m, t.id), frozenset(self._round(m, now)), lambda m=m, t=t: self.talk_to(m, t))
            for t in self._left_for_him(m):
                yield self._lead(m, t, self.open_chest)

    def _whereabouts(self, m: int, person: Thing) -> Thing | None:
        """People wander about, and some leave. Which is only to be seen from the same map."""
        if self.hands.now().map != m:
            return person
        return next((t for t in self._around() if t.id == person.id), None)

    def _around(self) -> Iterator[Thing]:
        """What there is on the map he is on, as things are now."""
        ram = self.hands.ram
        for a in range(0xE800, 0xF000, 0x40):
            if word(ram, a) and byte(ram, a + 2) & 0x80:
                yield Thing(word(ram, a), word(ram, a + 0x2E), word(ram, a + 0x0A), word(ram, a + 0x0E))

    def _left_for_him(self, m: int) -> list[Thing]:
        """Chests that weren't there until somebody put them there."""
        if self.hands.now().map != m:
            return []
        always = {t.chest for t in self.world.map(m).chests}
        return [t for t in self._around() if t.is_chest and t.chest not in always and not self.opened(t.chest)]

    def talk_to(self, m: int, person: Thing) -> None:
        """Walk up to somebody and hear what they have to say."""
        for _ in range(6):
            self.approach(lambda: self._round(m, self._whereabouts(m, person) or person), "somebody to ask")
            if self.hands.search():
                return
        raise Stuck(f"couldn't get a word out of the one at {(person.x, person.y)} on map {m:#x}")

    # --- Lutz -------------------------------------------------------------------------------------------
    def heal(self) -> None:
        """Aboard Noah the Neisword leads back to Lutz, and he heals everyone who isn't poisoned, for nothing."""
        if self._lutz_is_near() and self.hurt(self.hands.now()):
            lutz = self.world.thing(LUTZ_HALL, lambda t: t.id == LUTZ)
            self.stand_at(LUTZ_HALL, lutz)
            self.hands.search(lambda _: H.NO)               # "are you ready?"
        super().heal()

    def escape(self) -> None:
        """Out of a dungeon, unless there is no hurry to get to a town."""
        if not self._lutz_is_near() or not all(m.alive and not m.poisoned for m in self.hands.now().party):
            super().escape()

    def _lutz_is_near(self) -> bool:
        self.survey()
        return self.world.has_sword and self.spot()[0] in (*NOAH, LUTZ_HALL)

    # --- a whole dungeon --------------------------------------------------------------------------------
    def missing(self, place: str, finds: Sequence[Find | Boss]) -> list[Find | Standing]:
        """The finds nobody has yet, the slots that still want the key the guide says to use there, the boss."""
        chests, loose = self._where(place, tuple(f for f in finds if isinstance(f, Find)))
        ram, now = self.hands.ram, self.hands.now()
        last = (*lore.SLOTS, *(lore.BOSSES.get(f.name.lower()) for f in finds if isinstance(f, Boss)))
        return ([f for f, (_, t) in chests if not chest_open(ram, t.chest)]
                + [f for f in loose if not now.carries(f.thing)]
                + [(m, t) for m in self.maps(place) for t in self.world.map(m).things
                   if t.id in last and not dealt_with(ram, t.id)])

    def leads(self, place: str, finds: Sequence[Find | Standing]) -> Iterator[Lead]:
        last = [f for f in finds if not isinstance(f, Find)]
        if len(last) == len(finds):                               # what may end the visit comes last
            for m, t in last:
                boss = t.id not in lore.SLOTS
                yield replace(self._lead(m, t, self.challenge if boss else self.fill), hard=boss)
        chests, loose = self._where(place, tuple(f for f in finds if isinstance(f, Find)))
        ram, key = self.hands.ram, self.hands.now().carries(SMALL_KEY)
        for _, (m, t) in chests:
            if not chest_open(ram, t.chest) and (key or not chest_locked(ram, t.chest)):
                yield self._lead(m, t, self.open_chest)
        for m in {m for f in loose for m in self._floor(place, f.floor)}:
            yield from self._standing_about(m)

    def _standing_about(self, m: int) -> Iterator[Lead]:
        """Things to search that are no chests."""
        for t in self.world.map(m).things:
            if not t.is_chest and not t.is_door and t.kind not in PEOPLE and t.id not in lore.HANDS_OFF:
                yield self._lead(m, t, self.search)

    def within_reach(self) -> Iterator[Lead]:
        for m in {spot[0] for spot in self.world.reach(self.spot())}:
            yield from self._standing_about(m)
            yield from self.people(m)
            for t in self.world.map(m).chests:
                if not self.opened(t.chest):
                    yield self._lead(m, t, self.open_chest)

    def _lead(self, m: int, t: Thing, do) -> Lead:
        return Lead((m, t.x, t.y), frozenset(self._round(m, t)), lambda: do(m, t))

    @staticmethod
    def _floor(place: str, floor: str) -> Iterable[int]:
        floors = lore.DUNGEONS[place]
        return floors.get(floor, [m for maps in floors.values() for m in maps])

    @lru_cache(maxsize=64)
    def _where(self, place: str, finds: tuple[Find, ...]) -> tuple[list[tuple[Find, Standing]], list[Find]]:
        """Which chest holds which find, and which finds must be somewhere else. A guide can get an amount of
        money wrong; then any money on that floor will do."""
        chests: list[tuple[Find, Standing]] = []
        loose: list[Find] = []

        def free(f: Find) -> list[tuple[Standing, object]]:
            taken = [s for _, s in chests]
            return [((m, t), self.rom.treasure(t.chest)) for m in self._floor(place, f.floor)
                    for t in self.world.map(m).chests if (m, t) not in taken]

        for f in finds:
            fits = [s for s, holds in free(f)
                    if (holds.item == f.thing if f.thing is not None else holds.money == f.money)]
            chests += [(f, s) for s in fits[:f.count]]
            if not fits:
                loose.append(f)
        for f in [f for f in loose if f.thing is None]:
            loose.remove(f)
            chests += [(f, s) for s, holds in free(f) if holds.money][:1]
        return chests, loose
