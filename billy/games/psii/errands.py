"""Billy's errands in Phantasy Star II: getting about, healing, shopping, dressing, training.

Most of the know-how is in `billy/skills`; this file fills in what those skills need from this game. Every errand
looks at the game afterwards to see whether it worked, and raises `Stuck` with a plain reason if it didn't.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from contextlib import suppress
from itertools import chain

from ...skills import Stuck, TheEnd, Weary
from ...skills.caring import Health, Remedy
from ...skills.outfitting import Outfitting
from ...skills.training import Foes, Ground
from ...skills.travelling import ARRIVED, ELSEWHERE, FIGHT, SCENE
from ...skills.wayfinding import Charm, Leg, Passage, Route
from ...systems.genesis.controller import A
from . import hands as H
from . import lore
from .fighter import FOOD, Fighter, Outcome
from .hands import Hands
from .memory import BATTLE, WALKING, Member, Now, byte, dealt_with, visited, word
from .rom import (AFLOAT, CHARACTERS, CLONE_LAB, DATA_MEMORY, GAILA, HOSPITAL, HOUSE, NEI, NEIFIRST, OUTDOORS, ROLF,
                  TELEPORT, TOOLS, TOWN, Event, Rom, Spot)
from .world import NEISWORD, TOWNS, World

HEAD, RIGHT, LEFT, BODY, LEGS = range(5)
ONE_HAND, BOTH_HANDS = 2, 3
ARMOUR = {1: HEAD, 4: BODY, 5: LEGS}       # what an item's own slot number means, for the rest of the body

SMALL_KEY = 1
ANTIDOTE = 20
RES, GIRES, NARES, ANTI = 39, 40, 41, 47
CLONE_COST = 20                            # meseta for each level of whoever is brought back
STATION_FARE = 60                          # and to be teleported; next to nothing, unless that is all there is
SAVING_COST = 50                           # the time it takes to save the way the game wants it, in steps
LAST_TOWN = 0xC646, 0xC648, 0xC64A         # where he last did: map, y, x
RYUKA, HINAS, MUSIK = 49, 50, 51           # to the last town he saved in / out of a dungeon / play the piano
TELEPIPE, ESCAPIPE = 14, 15
MOGIC_CAP = 42                             # it understands the language of Dezo; only Rolf can wear it
PRISM = 13                                 # without it Dezo's temples are not to be seen
WAY_HOME = ((HINAS, ESCAPIPE), (RYUKA, TELEPIPE))          # techniques, and the things that do the same

# What heals one person: techniques, then things to eat (and by how much).
HEALING = (RES, GIRES, NARES)


class Errands(Outfitting):
    def __init__(self, hands: Hands, rom: Rom, world: World, fighter: Fighter,
                 say: Callable[[str], None] = lambda _: None) -> None:
        self.hands, self.rom, self.world, self.fighter = hands, rom, world, fighter
        self._say = say
        self.foes: dict[str, Foes] = {}
        self.dangers: dict[str, int] = {}
        self.grounds: dict[str, Ground] = {}
        self.battles = 0
        self.keys: tuple[int, ...] = ()            # what a guide says to use around here

    def say(self, text: str) -> None:
        self._say(text)

    # --- getting about --------------------------------------------------------------------------------
    def spot(self) -> Spot:
        return self.hands.now().spot

    def survey(self) -> None:
        now, ram = self.hands.now(), self.hands.ram
        self.world.waits_at = (AFLOAT, *now.scooter) if now.scooter else None
        self.world.understood, self.world.sees_temples = now.carries(MOGIC_CAP) > 0, now.carries(PRISM) > 0
        self.world.has_sword = now.carries(NEISWORD) > 0
        planets = TOWNS if self.world.understood else TOWNS[:1]
        towns = [m for m in chain(*planets) if visited(ram, m)] if now.money >= 10 * STATION_FARE else []
        self.world.passages = self.world.goes(towns, flies=dealt_with(ram, GAILA))

    def busy(self) -> str | None:
        now = self.hands.now()
        return FIGHT if now.mode == BATTLE else None if now.walking else SCENE

    def walk(self, route: Route) -> str:
        """Dezo's people only talk to somebody with a Mogic Cap on. For everything else there are better hats."""
        for i, leg in enumerate(route.legs):
            if isinstance(leg.way, Charm):
                how = self._up_to(route.legs[:i])
                if how == ARRIVED:
                    how = self._be_taken(leg)
                return self.walk(Route(route.legs[i + 1:], route.door)) if how == ARRIVED else how
        spots = [self.spot(), *(leg.spot for leg in route.legs)]
        talks = [i for i, leg in enumerate(route.legs) if isinstance(leg.way, Passage)]
        talks += [len(route.legs)] if route.door else []
        first = next((i for i in talks if spots[i][0] in TOWNS[1]), None)
        if first is None:
            self._put_on_the_cap(False)
            return self.hands.walk(route)
        how = self._up_to(route.legs[:first])
        if how != ARRIVED:
            return how
        self._put_on_the_cap(True)
        return self.hands.walk(Route(route.legs[first:], route.door))

    def _up_to(self, legs: list[Leg]) -> str:
        """Walk that far, to open the menu there. A fight may have begun with the last step."""
        how = self.hands.walk(Route(legs))
        return (self.busy() or ARRIVED) if how == ARRIVED else how

    def _be_taken(self, leg: Leg) -> str:
        """Use what leads there from here."""
        thing = leg.way.thing
        owner = next(m.who for m in self.hands.now().party if thing in m.items)
        self.use(owner, thing, done=lambda now: now.map == leg.spot[0])
        self.hands.free_to_walk()
        return ARRIVED if self.spot() == leg.spot else ELSEWHERE

    def _put_on_the_cap(self, on: bool) -> None:
        rolf = self.hands.now().member(ROLF)
        if (rolf.worn[HEAD] == MOGIC_CAP) != on:
            hat = MOGIC_CAP if on else self._best_hat(rolf)
            if hat in rolf.items:
                self.equip(ROLF, hat)

    def _best_hat(self, m: Member) -> int:
        items = self.rom.items
        return max((i for i in m.items if ARMOUR.get(items[i].slot) == HEAD and items[i].fits(m.who)),
                   key=lambda i: items[i].defence, default=0)

    def read_on(self) -> None:
        if self.hands.converse(H.in_turn(*lore.ANSWERS.get(self.spot()[0], ()))).over:
            raise TheEnd

    def linger(self) -> None:
        self.hands.wait(8)

    def face(self, way: tuple[int, int]) -> None:
        self.hands.face(way)

    def speak_to(self, ahead: Spot) -> None:
        _, x, y = self.spot()
        self.face((ahead[1] - x, ahead[2] - y))
        if self.busy() is None:
            self.hands.search()

    def crowd(self) -> set[Spot]:
        """Cells other people and things stand on right now (the game's own list of what's on this map)."""
        ram, now = self.hands.ram, self.hands.now()
        out: set[Spot] = set()
        if now.map == AFLOAT:
            return out                                     # nobody else out here
        for i in range(32):
            a = 0xE800 + 0x40 * i
            if word(ram, a) and byte(ram, a + 2) & 0x80:
                cells = self.rom.cells(word(ram, a + 0x2C), word(ram, a + 0x0A), word(ram, a + 0x0E))
                out |= {(now.map, *cell) for cell in cells}
        return out

    def shut(self) -> set[Spot]:
        ram = self.hands.ram
        return {spot for spot, t in self.world.doors.items() if not dealt_with(ram, t.id)} | self.world.dives

    def open_up(self, gate: Spot) -> None:
        """Use whatever we carry that opens doors on the one we are standing in front of."""
        here = self.spot()
        self.hands.face((gate[1] - here[1], gate[2] - here[2]))
        if gate in self.world.dives:                       # this one closes behind us every time
            below = self.rom.sea_bed[0]
            self.unlock(lambda ram: word(ram, 0xC640) == below, "the way under water")
            self.hands.free_to_walk()
        else:
            thing = self.world.doors[gate]
            self.unlock(lambda ram: dealt_with(ram, thing.id), "a door")

    def unlock(self, opened: Callable[[bytes], bool], what: str) -> None:
        """Use the things that aren't for sale on what we are facing, one after the other, until it opens."""
        now = self.hands.now()
        carried = {i: m.who for m in now.party for i in m.items if not self.rom.items[i].price}
        for key in sorted(carried, key=lambda i: (i not in self.keys, i)):
            try:
                self.use(carried[key], key, done=lambda n: opened(self.hands.ram))
                self.say(f"The {self.rom.items[key].name.title()} opens it.")
                return
            except Stuck:
                continue
        raise Stuck(f"{what} is locked, and nothing we have opens it")

    def fight(self) -> Outcome:
        before = self.health()                             # some enemies strike before there is anything to choose
        foe = str(self.fighter.ready().formation)
        out = self.fighter.fight(flee=not self.worth_fighting(foe))
        if self.hands.now().over:
            raise TheEnd
        self.battles += 1
        if out.won:
            self.foes.setdefault(foe, Foes()).add(out.gained, out.money, out.lost, out.frames)
        self.count_the_cost(before)
        if self.busy() is None:
            if self.world.hurts(self.spot()):
                self.go(goal=lambda s: not self.world.hurts(s), what="firm ground")
            self.after_a_fight()
        return out

    # --- looking after each other ---------------------------------------------------------------------
    def health(self) -> list[Health]:
        return [Health(m.who, m.hp, m.max_hp, m.poisoned) for m in self.hands.now().party]

    def remedies(self, who: int) -> list[Remedy]:
        out = []
        for m in self.hands.now().party:
            if not m.alive:
                continue
            knows = self.knows(m)
            spare = m.tp - sum(self.rom.techniques[t].cost for t, _ in WAY_HOME if t in knows)
            for tech in HEALING:
                cost, points = self.rom.techniques[tech].cost, self.rom.techniques[tech].power
                if tech in knows and cost <= spare:
                    out.append(Remedy(points, cost, lambda w=m.who, t=tech: self.cast(w, t, on=who)))
            for item, points in FOOD.items():
                if item in m.items:
                    out.append(Remedy(points, 50 + self.rom.items[item].price,
                                      lambda w=m.who, i=item: self.use(w, i, on=who)))
        return out

    def cures(self, who: int) -> list[Remedy]:
        up, cost = [m for m in self.hands.now().party if m.alive], self.rom.techniques[ANTI].cost
        out = [Remedy(0, cost, lambda w=m.who: self.cast(w, ANTI, on=who))
               for m in up if ANTI in self.knows(m) and m.tp >= cost]
        return out + [Remedy(0, self.price(ANTIDOTE), lambda w=m.who: self.use(w, ANTIDOTE, on=who))
                      for m in up if ANTIDOTE in m.items]

    def rested(self) -> bool:
        now = self.hands.now()
        return not self.hurt(now) and all(m.alive for m in now.party)

    def rest(self) -> None:
        self.revive()
        self.heal()
        self._be_known_here()

    def _be_known_here(self) -> None:
        """Ryuka leads to the town he last saved in. If that is a long way from here, he saves in this one too."""
        last, here = tuple(word(self.hands.ram, a) for a in LAST_TOWN), self.spot()[0]
        if self.world.map(here).tileset != TOWN or not self.world.map(here).buildings(DATA_MEMORY):
            return
        self.survey()
        way = self.world.route((last[0], last[2] >> 4, last[1] >> 4), lambda s: s[0] == here)
        if way is None or way.cost > SAVING_COST:
            self.enter(DATA_MEMORY, what="the Data Memory")
            self.hands.converse()

    def knows(self, m: Member) -> list[int]:
        """The techniques someone can use while walking about, in the order the menu lists them."""
        learned = self.rom.field_techniques(m.who)[:m.field_skills - m.plays_piano]
        return learned + [MUSIK] * m.plays_piano

    # --- buildings ------------------------------------------------------------------------------------
    def enter(self, kind: int, what: str = "the building") -> None:
        """Walk into the nearest building of a kind."""
        self.go(door=lambda e: e.kind == kind, what=what)

    def leave(self) -> None:
        now = self.hands.close_windows()
        if now.mode != WALKING:
            self.hands.converse(answer=lambda n: None)

    def heal(self) -> None:
        """Have the nearest hospital put everyone right; without the money for it, make do with what we carry."""
        hands = self.hands
        if not self.hurt(hands.now()):
            return
        self.enter(HOSPITAL, what="a hospital")
        hands.converse(answer=self._hospital_answer)
        self.leave()
        if self.hurt(hands.now()):
            self.patch_up(0.9)
            if self.weary(0.5):
                raise Stuck("there's no money for the hospital, and nothing to heal with")

    @staticmethod
    def hurt(now: Now) -> list[int]:
        """Rows of party members the hospital could do something for: whoever is worn out first, then the poisoned."""
        worn = [i for i, m in enumerate(now.party) if m.alive and (m.hp < m.max_hp or m.tp < m.max_tp)]
        return worn + [i for i, m in enumerate(now.party) if m.alive and m.poisoned and i not in worn]

    def _hospital_answer(self, now: Now) -> int | None:
        hurt = self.hurt(now)
        if now.window == H.HEAL_CURE:
            m = now.party[hurt[0]] if hurt else None
            return None if m is None else int(m.hp == m.max_hp and m.tp == m.max_tp)
        if now.window in (H.YES_NO, H.YES_NO_2):
            return H.YES if hurt else H.NO
        return hurt[0] if hurt else None

    def revive(self) -> None:
        """Have the Clone Lab bring back whoever fell."""
        hands = self.hands
        fallen = [m for m in hands.now().party if not m.alive]
        if not fallen:
            return
        bill = sum(CLONE_COST * m.level for m in fallen)
        if hands.now().money < bill:                   # whoever is up earns it, in fights that can't go wrong
            self.patch_up(0.9)
            self.train(lambda: self.money() >= bill, self.home(), "earning the price of a clone", rest_below=0.0)
        self.enter(CLONE_LAB, what="a clone lab")

        def answer(now: Now) -> int | None:
            down = [i for i, m in enumerate(now.party) if not m.alive]
            if now.window in (H.YES_NO, H.YES_NO_2):
                return H.YES if down else H.NO
            return down[0] if down else None

        hands.converse(answer=answer)
        self.leave()
        if any(not m.alive for m in hands.now().party):
            raise Stuck("the clone lab couldn't bring everyone back")

    # --- home -----------------------------------------------------------------------------------------
    def go_home(self, company: Iterable[int] | None = None) -> None:
        """Look in at Rolf's house (someone new may be waiting) and, if asked, set out with this company."""
        wanted = [w for w in company or () if w]              # Rolf always comes
        picking = False

        def waiting(now: Now) -> list[int]:
            here = {m.who for m in now.party}
            gone = {NEI} if dealt_with(self.hands.ram, NEIFIRST) else set()
            return [w for w in range(1, now.newest + 1) if w not in here | gone]

        def missing(now: Now) -> list[int]:
            return [w for w in wanted if w in waiting(now)]

        def right(now: Now) -> bool:
            return company is None or {m.who for m in now.party} - {0} == {w for w in wanted if w <= now.newest}

        def answer(now: Now) -> int | None:
            nonlocal picking
            if now.window == H.HOME:
                return 2 if right(now) else 1
            if now.window == H.WHO_COMES:
                picking = True
                left = missing(now)
                return waiting(now).index(left[0]) if left else None
            if picking and missing(now):
                return H.YES                                   # "do you want anyone else?"
            return H.NO                                        # "a better name for me?", "without any changes?"

        self.enter(HOUSE, what="Rolf's house")
        self.hands.converse(answer=answer)
        now = self.hands.now()
        if not right(now):
            raise Stuck("couldn't get " + ", ".join(CHARACTERS[w] for w in wanted) + " to come along")

    # --- shopping -------------------------------------------------------------------------------------
    def money(self) -> int:
        return self.hands.now().money

    def price(self, item: int) -> int:
        return self.rom.items[item].price

    def reserve(self, near: int) -> int:
        """The hospital's bill there for everybody."""
        rates = [e.rate for e in self.world.map(near).events if e.kind == HOSPITAL]
        return len(self.hands.now().party) * max(rates, default=0)

    def holds(self, who: int, item: int) -> int:
        m = self.hands.now().member(who)
        return m.items.count(item) if m else 0

    def room(self, who: int) -> int:
        m = self.hands.now().member(who)
        return m.free_slots if m else 0

    def shops_selling(self, item: int) -> Callable[[Event], bool]:
        return lambda e: e.shop is not None and item in self.rom.shop(e.shop)

    def buy(self, item: int, who: int, count: int = 1) -> None:
        """Buy `count` more of an item for a character, at the nearest shop that has it."""
        thing, sells = self.rom.items[item], self.shops_selling(item)
        goal = self.holds(who, item) + count
        cost = thing.price * count
        if self.hands.now().money < cost:
            raise Stuck(f"{count} {thing.name} costs {cost} and there are only {self.hands.now().money} meseta")
        self.go(door=sells, what=f"a shop that sells {thing.name}")

        def answer(now: Now) -> int | None:
            done = self.holds(who, item) >= goal
            if now.window == H.BUY_SELL:
                return None if done else 0
            if now.window == H.GOODS:
                return None if done else self._goods().index(item)
            if now.window == H.WHO_CARRIES:
                return None if done else self._row(now, who)
            return H.NO if done else H.YES          # "anything else?" / "that won't fit you, are you sure?"

        self.hands.converse(answer=answer)
        if self.holds(who, item) < goal:
            raise Stuck(f"{CHARACTERS[who]} came out of the shop without the {thing.name}")

    def _goods(self) -> list[int]:
        """What the shop we're standing in sells: its number is in the event that opened the door."""
        return self.rom.shop(word(self.hands.ram, 0xF766))

    def part_with(self, who: int, things: Sequence[int]) -> None:
        """Sell things nobody wears, all in one visit (tool shops buy them)."""
        left = {item: self._unworn(who, item) - n for item, n in Counter(things).items()}
        self.enter(TOOLS, what="a tool shop")

        def todo() -> int | None:
            return next((item for item, n in left.items() if self._unworn(who, item) > max(0, n)), None)

        def answer(now: Now) -> int | None:
            item = todo()
            if now.window == H.BUY_SELL:
                return None if item is None else 1
            if now.window == H.WHO_CARRIES:
                return None if item is None else self._row(now, who)
            if H.SECOND_PAGES.get(now.window, now.window) == H.ITEM_LIST:
                return None if item is None else self._item_row(now, who, item, worn=False)
            return H.NO if item is None else H.YES

        self.hands.converse(answer=answer)
        if (item := todo()) is not None:
            raise Stuck(f"the shop wouldn't take the {self.rom.items[item].name}")

    def _unworn(self, who: int, item: int) -> int:
        return self.hands.now().member(who).spare.count(item)

    @staticmethod
    def _row(now: Now, who: int) -> int:
        for i, m in enumerate(now.party):
            if m.who == who:
                return i
        raise Stuck(f"{CHARACTERS[who]} isn't in the party")

    @staticmethod
    def _item_row(now: Now, who: int, item: int, worn: bool | None = None) -> int:
        m = now.member(who)
        rows = [i for i, x in enumerate(m.items) if x == item and (worn is None or m.worn_flags[i] == worn)]
        if not rows:
            raise Stuck(f"{CHARACTERS[who]} doesn't carry that")
        return H.paged(now, rows[0], len(m.items))

    # --- what to wear -----------------------------------------------------------------------------------
    def party(self) -> list[int]:
        return [m.who for m in self.hands.now().party]

    def spare(self, who: int) -> list[int]:
        """The cheapest first: that is the least useful, at least as long as it isn't something to wear."""
        return sorted(self.hands.now().member(who).spare, key=self.price)

    def on_sale(self, near: int) -> set[int]:
        """In the shops there, and in those of every town the teleporter goes to."""
        self.survey()
        towns = {near, *(step.to[0] for step in self.world.passages.get(self.world.doorstep(near, TELEPORT), ()))}
        return {item for m in towns for e in self.world.map(m).events if e.shop is not None
                for item in self.rom.shop(e.shop)}

    def heals(self, item: int) -> int:
        return FOOD.get(item, 0)

    def relieves(self, item: int) -> bool:
        return item == ANTIDOTE

    def gain(self, who: int, item: int) -> int | None:
        """Attack and defence together. In the hands only like is held against like (one-handed weapons, two-handed
        ones, shields): which kind to fight with is a matter for the guide."""
        items, m = self.rom.items, self.hands.now().member(who)
        thing = items[item]
        if m is None or not m.alive or not thing.fits(who):
            return None

        def worth(i: int) -> int:
            return items[i].attack + items[i].defence

        if thing.slot in ARMOUR:
            worn = m.worn[ARMOUR[thing.slot]]
            return worth(item) - worth(self._best_hat(m) if worn == MOGIC_CAP else worn)
        held = [i for i in (m.worn[RIGHT], m.worn[LEFT]) if i]
        if thing.slot == ONE_HAND and len(held) < 2 and all(items[i].slot == ONE_HAND for i in held):
            return worth(item)
        like = [i for i in held if items[i].slot == thing.slot and bool(items[i].attack) == bool(thing.attack)]
        return worth(item) - min(map(worth, like)) if like else 0

    def outclassed(self, who: int, item: int) -> bool:
        return self.rom.items[item].slot in ARMOUR and super().outclassed(who, item)

    # --- the main menu ----------------------------------------------------------------------------------
    def menu(self, row: int, answers: dict[int, Callable[[Now], int | None]], done: Callable[[Now], bool],
             what: str) -> None:
        """Open the menu, choose a row, answer the windows that follow until `done`, and close everything."""
        hands = self.hands
        now = hands.now()
        if not now.walking:
            raise Stuck(f"can't open the menu here to {what}")
        for _ in range(5):
            hands.tap(A)
            if hands.wait_until(lambda n: n.window == H.MENU and n.choosing, limit=30).window == H.MENU:
                break
        hands.pick(row)
        try:
            for _ in range(200):
                now = hands.settle()
                if done(now) or now.mode != WALKING or not now.windows:
                    break
                if now.choosing:
                    pick = answers.get(H.SECOND_PAGES.get(now.window, now.window), lambda n: None)(now)
                    if pick is None:
                        break
                    hands.pick(pick)
                else:
                    hands.do((H.READ, A), (H.READ, 0))
            ok = done(hands.now())
        finally:
            if hands.now().mode == WALKING:
                hands.close_windows()
        if not ok:
            raise Stuck(f"couldn't {what}")

    def equip(self, who: int, item: int, hand: int = 0) -> None:
        """Wear something carried. `hand`: 0 right, 1 left (one-handed things only)."""
        thing = self.rom.items[item]
        if not thing.fits(who):
            raise Stuck(f"{CHARACTERS[who]} can't use a {thing.name}")
        slot = ARMOUR.get(thing.slot, RIGHT + hand)

        def worn(now: Now) -> bool:
            m = now.member(who)
            return m.worn[slot] == item or thing.slot == BOTH_HANDS and item in m.worn

        if worn(self.hands.now()):
            return
        self.menu(H.EQUIP, {
            H.WHO_EQUIPS: lambda n: self._row(n, who),
            H.EQUIP_LIST: lambda n: self._item_row(n, who, item, worn=False),
            H.WHICH_HAND: lambda n: hand,
        }, worn, f"put the {thing.name} on {CHARACTERS[who]}")

    def wear(self, who: int, item: int, count: int = 1) -> None:
        """Wear something just bought: two of a one-handed thing go in both hands, one more joins its twin."""
        thing = self.rom.items[item]
        if not thing.fits(who):
            return
        if thing.slot != ONE_HAND:
            self.equip(who, item)
            return
        worn = self.hands.now().member(who).worn
        if count > 1:
            self.equip(who, item, 0)
            self.equip(who, item, 1)
        elif worn[RIGHT] == item:
            self.equip(who, item, 1)
        else:
            weaker = min((0, 1), key=lambda h: self.rom.items[worn[RIGHT + h]].attack)
            self.equip(who, item, weaker)

    def hand_over(self, owner: int, item: int, to: int) -> None:
        had = self.holds(to, item)
        self.menu(H.ITEM, {
            H.WHO_USES: lambda n: self._row(n, owner),
            H.ITEM_LIST: lambda n: self._item_row(n, owner, item, worn=False),
            H.ITEM_ACTION: lambda n: H.GIVE,
            H.ON_WHOM: lambda n: self._row(n, to),
        }, lambda n: self.holds(to, item) > had, f"hand over the {self.rom.items[item].name}")

    def use(self, who: int, item: int, on: int | None = None, done: Callable[[Now], bool] | None = None) -> None:
        """Use a carried item, on a party member if it asks."""
        had = self.holds(who, item)
        name = self.rom.items[item].name
        self.menu(H.ITEM, {
            H.WHO_USES: lambda n: self._row(n, who),
            H.ITEM_LIST: lambda n: self._item_row(n, who, item),
            H.ITEM_ACTION: lambda n: H.USE,
            H.ON_WHOM: lambda n: self._row(n, on if on is not None else who),
        }, done or (lambda n: self.holds(who, item) < had), f"use the {name}")

    def cast(self, who: int, technique: int, on: int | None = None) -> None:
        """Use a technique out in the field."""
        before = self.hands.now().member(who).tp
        if before < self.rom.techniques[technique].cost:
            raise Weary

        def paid(now: Now) -> bool:
            return now.member(who).tp < before and not now.window

        self.menu(H.TECHNIQUE, {
            H.WHO_USES: lambda n: self._row(n, who),
            H.TECHNIQUE_LIST: lambda n: H.paged(n, self.knows(n.member(who)).index(technique),
                                                len(self.knows(n.member(who)))),
            H.ON_WHOM: lambda n: self._row(n, on if on is not None else who),
        }, paid, f"use {self.rom.techniques[technique].name}")

    # --- training ---------------------------------------------------------------------------------------
    def home(self, place: int | None = None) -> int:
        """The town with a hospital that is the shortest way from here, or from the door of a place (if there is a way
        from there: some islands take a boat, and that is wherever he left it)."""
        self.survey()
        doorsteps = [] if place is None else [self.world.outside(place)]
        for start in (*doorsteps, self.spot()):
            if route := self.world.route(start, door=lambda e: e.kind == HOSPITAL, avoid=self.shut()):
                return route.legs[-1].spot[0] if route.legs else start[0]
        raise Stuck("no town within reach")

    def escape(self) -> None:
        """Out of the dungeon, and from there to the last town he saved in: by technique if somebody can, or with the
        pipe that does the same."""
        for technique, pipe in WAY_HOME:
            now = self.hands.now()
            outdoors = now.map in OUTDOORS
            if self.world.map(now.map).tileset == TOWN or outdoors != (technique == RYUKA):
                continue
            cost = self.rom.techniques[technique].cost
            ways = [lambda w=m.who: self.cast(w, technique) for m in now.party
                    if m.alive and technique in self.knows(m) and m.tp >= cost]
            ways += [lambda w=m.who: self.use(w, pipe) for m in now.party if pipe in m.items]
            for way in ways:
                with suppress(Stuck):
                    way()
                    self.hands.free_to_walk()
                if self.hands.now().map != now.map:
                    break

    def ground(self, place: int) -> set[Spot]:
        """Open ground just outside a town or a dungeon, off every doorstep, close enough to run back, with room to
        walk up and down."""
        m, x, y = self.world.outside(place)
        g = self.world.map(m)
        doors = {(e.x + dx, e.y + dy) for e in g.events for dx in (-2, -1, 0, 1) for dy in (-2, -1, 0, 1)}
        seen, queue = {(m, x, y)}, [((m, x, y), 0)]
        out = set()
        for spot, far in queue:
            if far >= 3 and (spot[1], spot[2]) not in doors:
                out.add(spot)
            if far < 7:
                for step in self.world.steps_from(spot):
                    if step.to and not step.warps and step.to not in seen:
                        seen.add(step.to)
                        queue.append((step.to, far + 1))
        return {s for s in out if any(step.to in out and not step.warps for step in self.world.steps_from(s))}

    def pace(self, ground: set[Spot], steps: int = 400) -> None:
        """Walk up and down until something attacks, and deal with it."""
        hands, here = self.hands, self.spot()
        way = next((s for s in self.world.steps_from(here) if s.to in ground and not s.warps), None)
        if way is None:
            raise Stuck(f"no room to pace at {here}")
        back = (-way.way[0], -way.way[1])
        for i in range(steps):
            how = hands.step(way.way, way.to) if i % 2 == 0 else hands.step(back, here)
            if how == FIGHT:
                self.fight()
                return
            if how != ARRIVED:
                return
