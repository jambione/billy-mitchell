"""Phantasy Star II's maps as something to find the way in (`skills/wayfinding.py` does the finding).

A spot is (map, x, y) in 16px cells. What a push does is decided the way the game decides it: solid ground, doors
you walk up into, stairs, chutes and pits that carry you to another map, a world map whose edges meet.

The sea belongs to the Jet Scooter. Riding it is moving about on a map of its own (AFLOAT), where a spot is the lower
right of the four cells it takes up. The dams have their doors out there, and white water leads down under the sea,
for whoever has the Marueragum to breathe with. The teleport stations go between the towns of one planet he has been
to, and the spaceship between the two planets. Lutz takes whoever has the Neisword aboard Noah, and from anywhere on
it the sword leads back to him.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from functools import cached_property

from ...skills import Stuck
from ...skills.wayfinding import Charm, Passage, Riding, Step
from .rom import (AFLOAT, DEZOLIS, FURNITURE, LUTZ, LUTZ_HALL, MAP_COUNT, NOAH, OVERWORLD, SPACEPORT, TELEPORT, TOWER,
                  TOWN, WARP, WHITE_WATER, Cell, Event, GameMap, Rom, Spot, Thing)

UP, DOWN, LEFT, RIGHT = (0, -1), (0, 1), (-1, 0), (1, 0)
STEPS = (UP, DOWN, LEFT, RIGHT)

SHOCK_COST = 40        # a step on a floor that hurts, in ordinary steps
WARP_COST = 4          # the fade in and out
STATION_COST, FLIGHT_COST = 25, 40

TOWNS = range(4, 10), range(10, 13)                          # by planet: Mota's, Dezo's
ROOF = 2                                                     # of the Central Tower, on the list at its door
PADS = (DEZOLIS, 60, 79), (4, 31, 16)                        # where the spaceship puts him down
NEISWORD = 108
ABOARD, AT_LUTZ = (NOAH[0], 32, 107), (LUTZ_HALL, 16, 16)    # where Lutz puts him down, and where the sword does
TEMPLES = 0x43, 0x48, 0x52, 0x53                             # the ground floors of Naval, Menobe, Ikuto and Guaron


class World(Riding):
    understood = False                     # by the people of Dezo's towns: without that no door there is any use
    sees_temples = False                   # which takes the Prism
    has_sword = False                      # the one that leads back from Noah

    def __init__(self, rom: Rom) -> None:
        self.rom = rom
        self._standing: dict[int, set[Cell]] = {}

    def steps_from(self, spot: Spot) -> tuple[Step, ...]:
        steps = super().steps_from(spot)
        if spot[0] in TOWNS[1] and not self.understood:
            steps = tuple(s for s in steps if s.door is None)
        elif spot[0] == DEZOLIS and not self.sees_temples:
            steps = tuple(s for s in steps if s.to is None or s.to[0] not in TEMPLES)
        elif spot[0] in NOAH and self.has_sword:
            steps += (Step(Charm(NEISWORD), AT_LUTZ, FLIGHT_COST, True),)
        return steps

    def map(self, m: int) -> GameMap:
        return self.rom.map(m)

    # --- what stands in the way -----------------------------------------------------------------
    def cells(self, t: Thing) -> tuple[Cell, ...]:
        """Where nobody can stand because of it. Most things take one cell, a chest three in a row."""
        return self.rom.cells(self.rom.size(t.kind), t.px, t.py)

    def fixed(self, m: int) -> set[Cell]:
        """Cells taken by things that never move (chests stay where they are, opened or not)."""
        if m not in self._standing:
            self._standing[m] = {c for t in self.map(m).things if t.is_chest or t.kind in FURNITURE
                                 for c in self.cells(t)}
        return self._standing[m]

    @cached_property
    def doors(self) -> dict[Spot, Thing]:
        """Every door that has to be opened with something, by each of the cells it fills."""
        return {(m, *cell): t for m in range(MAP_COUNT) for t in self.map(m).things if t.is_door
                for cell in self.cells(t)}

    def hurts(self, spot: Spot) -> bool:
        """Is this floor electrified? Every step on it costs everyone health, and so does standing there."""
        m, x, y = spot
        return self.map(m).shocks(x, y)

    # --- one step ---------------------------------------------------------------------------------
    def step(self, at: Spot, way: tuple[int, int]) -> tuple[Spot, bool] | Event | None:
        """Where a push takes you: (spot, by a warp?), the building you walked into, or None (blocked)."""
        m, x, y = at
        g = self.map(m)
        nx, ny = x + way[0], y + way[1]
        if g.edges_wrap:
            nx, ny = nx % g.width, ny % g.height
        if not g.inside(nx, ny):
            return None
        if g.solid(nx, ny):
            if not g.special(nx, ny) or (g.tileset == TOWN and way != UP):
                return None
            event = g.event_at(nx, ny)
            return event if event is None or event.kind != WARP else (self.landing(event.to), True)
        away = g.carries_to(nx, ny)
        return (self.landing(away), True) if away else ((m, nx, ny), False)

    def landing(self, to: Spot) -> Spot:
        """Whoever comes out of a door in the water finds the scooter under them, and whoever falls onto another pit
        falls on."""
        m, x, y = to
        if m == OVERWORLD and self.at_sea(x, y):
            return AFLOAT, x, y
        below = self.map(m).below(x, y)
        return self.landing(below) if below else to

    def walks(self, spot: Spot) -> Iterator[Step]:
        for way in STEPS:
            to = self.step(spot, way)
            if to is None:
                continue
            if isinstance(to, Event):
                yield Step(way, None, door=to)
                continue
            (m, x, y), warps = to
            if (x, y) in self.fixed(m):
                continue
            cost = 1 + (WARP_COST if warps else 0) + (SHOCK_COST if self.hurts(to[0]) else 0)
            yield Step(way, to[0], cost, warps)

    # --- the Jet Scooter ----------------------------------------------------------------------------
    def aboard(self, spot: Spot) -> bool:
        return spot[0] == AFLOAT

    def _hull(self, x: int, y: int) -> list[Cell]:
        g = self.map(AFLOAT)
        return [((x - dx) % g.width, (y - dy) % g.height) for dy in (0, 1) for dx in (0, 1)]

    def mounts(self, waits_at: Spot) -> dict[Spot, tuple[int, int]]:
        return self.beside(OVERWORLD, self._hull(*waits_at[1:]))

    def at_sea(self, x: int, y: int) -> bool:
        """Is there room for the scooter? It needs water under all of it."""
        return not any(self.map(AFLOAT).solid(*cell) or cell in self.fixed(AFLOAT) for cell in self._hull(x, y))

    @cached_property
    def dives(self) -> set[Spot]:
        """Where the scooter would be on top of the white water. It never gets there: he goes down instead."""
        white = {c for t in self.map(AFLOAT).things if t.id == WHITE_WATER for c in self.cells(t)}
        return {(AFLOAT, x + dx, y + dy) for x, y in white for dx in (0, 1) for dy in (0, 1)}

    def _push(self, spot: Spot, way: tuple[int, int]) -> Spot:
        sea = self.map(AFLOAT)
        return AFLOAT, (spot[1] + way[0]) % sea.width, (spot[2] + way[1]) % sea.height

    def rides(self, spot: Spot) -> Iterator[Step]:
        if spot in self.dives:
            yield Step(DOWN, self.rom.sea_bed, WARP_COST, True)
            return
        sea = self.map(AFLOAT)
        for way in STEPS:
            to = self._push(spot, way)
            if self.at_sea(*to[1:]) or to in self.dives:
                yield Step(way, to)
                continue
            for cell in set(self._hull(*to[1:])) - set(self._hull(*spot[1:])):
                if sea.door(*cell) and (event := sea.event_at(*cell)):
                    yield Step(way, self.landing(event.to), 1 + WARP_COST, True)
                    break

    def shores(self, spot: Spot) -> Iterator[tuple[tuple[int, int], Spot]]:
        land = self.map(OVERWORLD)
        for way in STEPS:
            far = [2 * d if d < 0 else d for d in way]             # its other three cells are up and left of the spot
            x, y = (spot[1] + far[0]) % land.width, (spot[2] + far[1]) % land.height
            if not self.at_sea(*self._push(spot, way)[1:]) and not land.solid(x, y) and not land.special(x, y):
                yield way, (OVERWORLD, x, y)

    def beside(self, m: int, cells: Iterable[Cell]) -> dict[Spot, tuple[int, int]]:
        """Every spot next to `cells` you can stand on, and the way to face them from there."""
        out: dict[Spot, tuple[int, int]] = {}
        g, cells = self.map(m), list(cells)
        for x, y in cells:
            for dx, dy in STEPS:
                sx, sy = x - dx, y - dy
                if g.inside(sx, sy) and not g.solid(sx, sy) and (sx, sy) not in (*cells, *self.fixed(m)):
                    out.setdefault((m, sx, sy), (dx, dy))
        return out

    # --- the teleport stations, the spaceship, and Lutz -------------------------------------------------
    def goes(self, visited: Iterable[int], flies: bool) -> dict[Spot, tuple[Step, ...]]:
        """What he can take from where: a station lists the other towns on the planet he has been to."""
        out = {}
        for planet in TOWNS:
            stops = {m: self.doorstep(m, TELEPORT) for m in planet if m in visited}
            for m, here in stops.items():
                there = [spot for n, spot in stops.items() if n != m]
                out[here] = tuple(Step(Passage(UP, row), to, STATION_COST, True) for row, to in enumerate(there))
        if flies:
            out[self.doorstep(TOWNS[0][0], TOWER)] = (Step(Passage(UP, ROOF), PADS[0], FLIGHT_COST, True),)
            out[PADS[0]] = (Step(Passage(LEFT), PADS[1], FLIGHT_COST, True),)
        if self.has_sword:
            lutz = self.thing(LUTZ_HALL, lambda t: t.id == LUTZ)
            for spot, way in self.beside(LUTZ_HALL, self.cells(lutz)).items():
                out[spot] = (Step(Passage(way), ABOARD, FLIGHT_COST, True),)
        return out

    def outside(self, m: int) -> Spot:
        """Just outside a place: where its way out leads, or if the cartridge doesn't say, before the door that leads
        in."""
        if m in NOAH:
            return AT_LUTZ
        way_out = self.map(m).way_out or next(
            ((o, e.x, e.y + 1) for o in (OVERWORLD, DEZOLIS) for e in self.map(o).events
             if e.kind == WARP and e.to[0] == m), None)
        if way_out is None:
            raise Stuck(f"no telling where map {m:#x} is")
        return self.landing(way_out)

    def doorstep(self, m: int, kind: int) -> Spot:
        """Where to stand in a town for its one door of a kind."""
        door = next(e for e in self.map(m).events if e.kind == kind)
        return m, door.x, door.y + 1

    # --- encounters ------------------------------------------------------------------------------------
    def wild(self, m: int) -> bool:
        """Do enemies attack here? (Not in towns.)"""
        g = self.map(m)
        return g.tileset != TOWN and (m in (OVERWORLD, AFLOAT) or bool(g.enemies[0] or g.enemies[1]) or m in (1, 2, 3))

    def thing(self, m: int, wanted: Callable[[Thing], bool]) -> Thing | None:
        return next((t for t in self.map(m).things if wanted(t)), None)
