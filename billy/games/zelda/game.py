"""The Legend of Zelda (NES): how the rest of Billy gets at it. He plays it by its guide (`adventure.py`); what is here is
the older way, by search and reflex (`run.py --by-search`), which is also what demos are for."""
from __future__ import annotations

import re

from stable_retro.data import Integrations

from ...abstractions import BootError, Game, Observation, ReflexPolicy, Session
from ...systems.nes import controller
from ...systems.nes.system import NesSystem
from .memory import RAM_SIZE
from .perception import build_scene
from .reflex import ZeldaReflex


class ZeldaGame(Game):
    name = "The Legend of Zelda"
    RETRO_GAME = "LegendOfZeldaPRG0-Nes"

    # Combat progress: killing an enemy is worth this many progress units, and clearing a
    # screen that HAD enemies is worth a room-clear bonus. Without this, progress is
    # position-only, so a fight — where Link stands still and swings — reads as ZERO gain:
    # human fight demos couldn't bank, search couldn't value a kill, and learn-from-death
    # had nothing to optimise on combat-walled screens (the overworld #121 wall).
    KILL_CREDIT = 64
    ROOM_CLEAR_BONUS = 256

    def __init__(self) -> None:
        self.system = NesSystem(self.RETRO_GAME, retro_inttype=Integrations.EXPERIMENTAL, ram_size=RAM_SIZE,
                                every_button=True)            # START opens the menu
        self._last_good: tuple[int, str, tuple] = (0, "overworld #119", ("overworld", 119))
        self._monotone_level_key: tuple | None = None
        self._monotone_frontier: int = 0
        self._screen_enemy_hi: int = 0    # most enemies seen at once on this screen
        self._kills_credit: int = 0       # monotonic kills-observed credit for this screen

    def by_the_guide(self, session: Session, folder, say):
        from ...skills.rehearsing import Copies
        from .adventure import Adventure
        from .dungeons import open_copy
        return Adventure(session, folder, say, Copies(open_copy, racing=True))

    def skilled_players(self) -> tuple[type, ...]:
        from .adventure import Adventure
        from .dungeons import Delver
        from .land import Land
        return Land, Delver, Adventure

    def _combat_credit(self, s, level_key: tuple) -> int:
        """Monotonic per-screen combat progress (kills + room-clear), tracked adapter-side
        exactly like the monotone frontier: it only ratchets up within a screen visit."""
        if level_key != self._monotone_level_key:     # new screen — reset combat tracking
            self._screen_enemy_hi = s.enemy_count()
            self._kills_credit = 0
        else:
            self._screen_enemy_hi = max(self._screen_enemy_hi, s.enemy_count())  # late spawns
            self._kills_credit = max(self._kills_credit,
                                     self._screen_enemy_hi - s.enemy_count())
        credit = self._kills_credit * self.KILL_CREDIT
        if self._screen_enemy_hi > 0 and s.enemy_count() == 0:
            credit += self.ROOM_CLEAR_BONUS           # fought a populated screen down to zero
        return credit

    def observe(self, frame: int, ram: bytes, rgb=None) -> Observation:
        s = build_scene(ram, frame, rgb=rgb)
        if s.in_play:
            level_label = s.room_label
            level_key = (s.realm, s.map_location)
            raw_progress = s.objective_score() + self._combat_credit(s, level_key)
            if level_key != self._monotone_level_key:
                self._monotone_level_key = level_key
                self._monotone_frontier = raw_progress
            else:
                self._monotone_frontier = max(self._monotone_frontier, raw_progress)
            progress = self._monotone_frontier
            self._last_good = (progress, level_label, level_key)
        else:
            progress, level_label, level_key = self._last_good

        return Observation(
            frame=frame,
            progress=progress,
            score=s.rupees,
            level_label=level_label,
            level_key=level_key,
            dead=s.is_dying,
            summary=s.summary(),
            ascii_map=s.ascii_view(),
            raw=s,
            elevation=s.link_y,
        )

    _LEVEL_WORDS = ("One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")

    def guide_query(self, obs: Observation) -> str:
        """Walkthrough-vocabulary retrieval query. The raw summary is telemetry
        ("dungeon-1 #115 link=(120,141)") with no words in common with FAQ prose, so cosine
        retrieval surfaced junk inside dungeons — Billy stood in Level 1 'not knowing' a
        walkthrough he had fully ingested. Phrase the situation the way the FAQ writes it."""
        s = obs.raw
        if s is None or not getattr(s, "in_dungeon", False):
            return obs.summary
        lvl = max(1, int(getattr(s, "current_level", 1) or 1))
        word = self._LEVEL_WORDS[lvl - 1] if lvl <= len(self._LEVEL_WORDS) else str(lvl)
        bits = [f"Level {word} Level {lvl} dungeon walkthrough room"]
        if s.enemy_count() > 0:
            bits.append(f"kill all the enemies ({s.enemy_count()} in this room), "
                        f"one will drop a key")
        else:
            bits.append("room cleared, which door next")
        if getattr(s, "keys", 0) > 0:
            bits.append(f"{s.keys} keys held, open the locked door")
        d = getattr(s, "dungeon", None)
        if d is not None and getattr(d, "locked_doors", None):
            bits.append("locked door blocks the way")
        bits.append(obs.summary)
        return " ".join(bits)

    def make_reflex(self) -> ReflexPolicy:
        return ZeldaReflex()

    def hazard_hooks(self):
        from .hazard_hooks import ZeldaHazardHooks
        return ZeldaHazardHooks()

    def level_cleared(self, prev_key: tuple, new_key: tuple) -> bool:
        """Realm change only (overworld ↔ dungeon) — not every screen hop."""
        return prev_key and new_key and prev_key[0] != new_key[0]

    def screen_changed(self, prev_key: tuple, new_key: tuple) -> bool:
        return (prev_key != new_key
                and prev_key and new_key
                and prev_key[0] == new_key[0])

    def search_area_advance(self, start_key: tuple, end_key: tuple) -> bool:
        return False   # room id jumps are not SMB-style pipe warps

    # --- cross-session checkpoint frontier (guide-anchored) -----------------------------------
    # Screen order in the overworld grid is NOT monotonic with progress, and Zelda's `progress`
    # resets per screen, so neither can drive the "furthest" ratchet. Rank Billy by how far along
    # the FAQ route he is: phase milestone (wooden sword → sea → Level 1) as the high digits, the
    # per-scene objective score (dominated by distinct-screens-visited) as the within-phase depth.

    _PHASE_ORDER = {
        "wooden_sword": 0,
        "east_to_sea": 1,
        "pre_level1_hearts": 2,
        "level_1_approach": 3,
        "explore": 4,
    }

    def checkpoint_ready(self, obs: Observation) -> bool:
        """Safe to bank on a fresh overworld screen. The director checks this right after a screen
        change, so it fires at screen ENTRY (before Billy wanders) — keeping the saved state a true
        screen entry, consistent with `remix_anchor_ok`. Cave/dungeon interiors are skipped: their
        entries are handled by the reflex macros, not the cross-session march."""
        s = obs.raw
        return bool(getattr(s, "in_play", True)) and not getattr(s, "in_cave", False)

    def route_rank(self, obs: Observation) -> int | None:
        """How far along the FAQ guide Billy has gotten (see class note)."""
        from .walkthrough import current_phase
        s = obs.raw
        phase = current_phase(
            map_location=s.map_location,
            sword_level=s.sword_level,
            max_hearts=s.max_hearts,
            visited=set(s.visited_screens),
            in_cave=getattr(s, "in_cave", False),
        )
        phase_ord = self._PHASE_ORDER.get(phase, len(self._PHASE_ORDER))
        return phase_ord * 1_000_000 + s.objective_score()

    def _remix_target_screen(self, req: dict, obs: Observation) -> int:
        m = re.search(r"#(\d+)", req.get("level_label", ""))
        if m:
            return int(m.group(1)) + 1
        return int(getattr(obs.raw, "map_location", 0)) + 1

    def remix_goal(self, req: dict) -> str:
        label = req.get("level_label", "?")
        m = re.search(r"#(\d+)", label)
        n = int(m.group(1)) if m else 0
        return f"clear {label} alive and march east to screen #{n + 1}"

    def remix_min_progress(self) -> int:
        return 48          # trivial link_x nudges must not count as teaching #121

    def remix_win(self, obs: Observation, req: dict, start_obs: Observation) -> bool:
        target = self._remix_target_screen(req, start_obs)
        return (getattr(obs.raw, "in_play", True)
                and int(getattr(obs.raw, "map_location", 0)) >= target)

    def remix_dropin_ok(self, obs: Observation, req: dict) -> bool:
        return int(getattr(obs.raw, "map_location", 0)) < self._remix_target_screen(req, obs)

    def remix_moved_on(self, start_key: tuple, end_key: tuple) -> bool:
        return start_key != end_key

    def remix_dropin_is_safe(self, obs: Observation, req: dict) -> bool:
        """`progress` is a score here, not a place, so nowhere is "too close to the spot"."""
        return self.remix_on_ground(obs) and self.remix_dropin_level_ok(obs, req)

    def remix_anchor_ok(self, source: str) -> bool:
        return True          # screen-keyed: the drop-in IS the screen entry

    def remix_overlay_hint(self, obs: Observation, req: dict) -> str:
        target = self._remix_target_screen(req, obs)
        s = obs.raw
        return f"screen #{s.map_location}  →  need #{target}"

    def remix_wall_at(self, req: dict) -> str:
        return f"screen {req.get('level_label', '?')}"

    def remix_approach_progress_window(self, req: dict) -> tuple[int, int]:
        death_x = int(req.get("death_x", 0))
        x_min = max(0, death_x - 128)
        x_max = max(x_min + 16, death_x - 16)
        return x_min, x_max

    def remix_on_ground(self, obs: Observation) -> bool:
        return getattr(obs.raw, "in_play", True) and not obs.dead

    def boot(self, session: Session) -> Observation:
        def obs() -> Observation:
            st = session.read_state()
            return self.observe(st.frame, st.ram)

        session.reset()
        before = obs()
        session.send_plan(controller.run_right(8, sprint=False))
        after = obs()
        if not (after.raw.in_play and after.raw.link_x >= before.raw.link_x):
            raise BootError("could not gain control after reset — is the Zelda ROM imported?")
        return after