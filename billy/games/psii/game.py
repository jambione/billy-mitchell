"""Phantasy Star II (Genesis) — Game adapter: RAM Scene + exploration-credit progress.

Zelda's shape, RPG-tuned: level identity is the probed place key, progress within a place is
monotone EXPLORATION credit (distinct 16px tiles seen this visit) — so search/tapes value
"cover new ground", the RPG's equivalent of the platformer's x-frontier. Battles/EXP/death
are not yet perceived (their RAM addresses are deferred until Billy's own exploration
reaches the overworld; town has no encounters, so dead=False is honest here, and an attempt
ends on the frame budget rather than game over).
"""
from __future__ import annotations

from ...abstractions import BootError, Game, Observation, ReflexPolicy, Session, Step
from ...systems.genesis import controller as C
from ...systems.genesis.system import GenesisSystem
from .perception import build_scene
from .reflex import PsiiReflex


class PsiiGame(Game):
    name = "Phantasy Star II"
    RETRO_GAME = "PhantasyStarII-Genesis-v0"

    TILE_CREDIT = 16     # progress units per newly-seen 16px tile (this visit)
    takes_demos = False  # that credit lives in this object, not in the game: replaying a demo earns none

    def __init__(self) -> None:
        self.system = GenesisSystem(self.RETRO_GAME)
        self._last_good: tuple[int, str, tuple] = (0, "psii", ("psii", 0, 0, 0))
        # Per-place visited tiles, kept for the whole session: re-entering a map RESUMES its
        # exploration count (progress stays monotone within a visit, and covering new ground
        # always beats re-treading — the search signal an explorer needs).
        self._place_tiles: dict[tuple, set[tuple]] = {}

    def observe(self, frame: int, ram: bytes, rgb=None) -> Observation:
        s = build_scene(ram, frame)
        if s.in_play:
            level_key = ("psii",) + s.place
            tiles = self._place_tiles.setdefault(level_key, set())
            tiles.add(s.tile)
            progress = len(tiles) * self.TILE_CREDIT   # monotone: the set only grows
            label = f"psii {s.place[0]}.{s.place[1]}{'+' if s.outdoor else '-'}"
            self._last_good = (progress, label, level_key)
        else:
            progress, label, level_key = self._last_good
        return Observation(
            frame=frame,
            progress=progress,
            score=0,
            level_label=label,
            level_key=level_key,
            dead=False,      # no battle perception yet — town has no encounters
            summary=s.summary(),
            ascii_map="",
            raw=s,
            elevation=s.y // 16,
        )

    def make_reflex(self) -> ReflexPolicy:
        return PsiiReflex()

    def by_the_guide(self, session: Session, folder, say):
        from ...skills.rehearsing import Copies
        from .adventure import Adventure
        from .fighter import open_copy
        return Adventure(session, folder, say, Copies(open_copy))

    def skilled_players(self) -> tuple[type, ...]:
        from .adventure import Adventure
        from .fighter import Fighter
        from .world import World
        return World, Fighter, Adventure

    # NOTE deliberately no tape_moves() override: non-empty opts into the whole-trajectory
    # EVOLVE loop (right for reactive shmups), which would REPLACE the cache/search/reflex
    # path. An RPG wants position-keyed learning + screen banking — the Zelda mode.

    def guide_query(self, obs: Observation) -> str:
        s = obs.raw
        if s is None:
            return obs.summary
        where = "outside in Mota" if s.outdoor else "inside a building in Paseo"
        return f"Phantasy Star II, early game near Paseo, {where}; what should Rolf do next?"

    def level_cleared(self, prev_key: tuple, new_key: tuple) -> bool:
        return False                       # story flags come with the battle-probe follow-up

    def screen_changed(self, prev_key: tuple, new_key: tuple) -> bool:
        return prev_key != new_key         # every place hop banks a route transition

    def search_area_advance(self, start_key: tuple, end_key: tuple) -> bool:
        return False                       # place ids aren't ordered — no warp semantics

    def remix_goal(self, req: dict) -> str:
        label = req.get("level_label", "?")
        if req.get("wall_kind") == "menu" or "menu" in label.lower():
            return f"close the menu at {label} and keep exploring"
        death_x = int(req.get("death_x", 0))
        return f"explore past progress≈{death_x} at {label}"

    def remix_min_progress(self) -> int:
        return 16          # one new tile of exploration credit

    def remix_past_margin(self) -> int:
        return 32          # exploration credit units, not pixels

    def remix_win(self, obs: Observation, req: dict, start_obs: Observation) -> bool:
        if getattr(start_obs.raw, "menu_open", False):
            return (not getattr(obs.raw, "menu_open", False)
                    and obs.progress > start_obs.progress)
        target = int(req.get("death_x", 0)) + self.remix_past_margin()
        return obs.raw.in_play and obs.progress >= target

    def remix_dropin_ok(self, obs: Observation, req: dict) -> bool:
        if getattr(obs.raw, "menu_open", False):
            return True
        return obs.progress < int(req.get("death_x", 0))

    def remix_on_ground(self, obs: Observation) -> bool:
        return obs.raw.in_play

    def remix_anchor_ok(self, source: str) -> bool:
        return True          # place-keyed: drop-in is the place entry

    def remix_wall_at(self, req: dict) -> str:
        label = req.get("level_label", "?")
        if req.get("wall_kind") == "menu":
            return f"menu @ {label}"
        return f"progress≈{int(req.get('death_x', 0))} @ {label}"

    def remix_overlay_hint(self, obs: Observation, req: dict) -> str:
        if getattr(obs.raw, "menu_open", False):
            return "menu open  →  close it and move on"
        target = int(req.get("death_x", 0)) + self.remix_past_margin()
        return f"progress={obs.progress}  →  need {target}"

    def boot(self, session: Session) -> Observation:
        """The integration's Start.state anchors IN PLAY (Rolf's doorstep, Paseo) — reset and
        settle a moment; no dance needed (that one-time cost lives in emulator/make_psii_state)."""
        session.reset()
        session.send_plan([Step(30, 0)])
        st = session.read_state()
        obs = self.observe(st.frame, st.ram, getattr(st, "rgb", None))
        if not (obs.raw and obs.raw.in_play):
            raise BootError(f"PSII boot not in play: {obs.summary}")
        return obs
