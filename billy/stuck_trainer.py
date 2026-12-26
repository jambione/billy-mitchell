"""Where Billy is stuck, and what he does about it.

`StuckTracker` keeps count of the lives that ended at each spot since he last got past it. The spot that
is stopping him NOW is his wall (`StuckTracker.wall`): the one place he works on between attempts and,
when that fails, asks a human to show him. Getting past a spot takes it off the list, however many lives
it once cost.

For a wall, this module:
  1. Runs extended offline search from captured approach + known bootstrap states
  2. Banks only verified survivors (lift_cacheable / pit_cacheable gates)
  3. Optionally quick-trains a section sub-policy when search finds partial progress
  4. Files the demo request (`request_demo`), one per game, that Remix picks up
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Literal

from . import config
from .abstractions import Plan
from .knowledge.cache import SolutionCache

RemedyKind = Literal["frame_search", "pit_search", "section_train"]

def _stuck_file() -> Path:
    """Live path — always follows config.DATA_DIR (tests monkeypatch that)."""
    return config.DATA_DIR / "stuck.json"


def _auto_state_dir() -> Path:
    return config.DATA_DIR / "rl" / "states" / "auto"


def _demo_requests_file() -> Path:
    return config.DATA_DIR / "demo_requests.jsonl"


@dataclass(frozen=True)
class StuckRemedy:
    """Game-defined recipe for breaking a recurring hazard stall."""
    kind: RemedyKind
    level_label: str
    death_x: int
    goal_x: int
    savestate_paths: tuple[str, ...] = ()
    bank_x_lo: int = 0          # only bank if start x is in [lo, hi]
    bank_x_hi: int = 9999
    section_out: str = ""       # for section_train
    section_timesteps: int = 100_000


@dataclass
class StuckRecord:
    level_label: str
    death_bucket: int
    game: str = ""              # cli_name scope — smb vs smb_lost no longer collide on "1-1"
    deaths: int = 0             # lives that ended here since he last got past it
    last_death_x: int = 0
    remediated: bool = False
    captured_states: list[str] = field(default_factory=list)   # approaches for the offline search
    area: list = field(default_factory=list)   # Observation.place: progress restarts in each area
    last_at: float = 0.0        # when a life last ended here; 0 = logged before this was kept
    solved: bool = False        # he worked out a way past after the latest one
    way_in: str = ""            # savestate a human can start a demo from


class StuckTracker:
    """Lives lost at each spot since Billy last got past it — persists from session to session."""

    NEAR = config.CACHE_BUCKET_PX * 2   # lives that end this close together ended at the same thing

    def __init__(self, path: Path | None = None) -> None:
        self.path = path if path is not None else _stuck_file()
        self.records: dict[tuple[str, str, int], StuckRecord] = {}
        self._load()

    @staticmethod
    def death_bucket(death_x: int) -> int:
        return death_x // config.CACHE_BUCKET_PX

    def _key(self, game: str, level_label: str, death_x: int) -> tuple[str, str, int]:
        return game, level_label, self.death_bucket(death_x)

    def note_death(self, game: str, level_label: str, death_x: int, frontier: int, *,
                   area: tuple = (), lives: int = 1) -> StuckRecord:
        """A life ended here (a death, or a dead end). `frontier` is the furthest this life STOOD in the
        area: whatever lies well behind it is beaten. Not how far he flew, nor how far some search claims
        to reach; both have wiped the count at places he couldn't pass."""
        self.passed(game, level_label, area, upto=frontier)
        key = self._key(game, level_label, death_x)
        rec = self.records.setdefault(key, StuckRecord(level_label, key[2], game))
        if rec.remediated or not rec.last_at or rec.area != list(area):
            # Taught since, logged before dates were kept, or the same x somewhere else: count afresh.
            rec.remediated, rec.deaths = False, 0
        rec.deaths += lives
        rec.last_death_x, rec.area = death_x, list(area)
        rec.last_at, rec.solved = time.time(), False
        self._save()
        return rec

    def passed(self, game: str, level_label: str, area: tuple | None = None, *,
               upto: int | None = None) -> None:
        """He got past this area (None = the whole level), or past the part of it well behind `upto`:
        nothing there is stopping him any more."""
        for rec in self.records.values():
            if (rec.game == game and rec.level_label == level_label
                    and (area is None or rec.area == list(area))
                    and (upto is None or rec.last_death_x + self.NEAR <= upto)):
                rec.deaths = 0
        self._save()

    def note_solved(self, game: str, level_label: str, death_x: int) -> None:
        rec = self.records.get(self._key(game, level_label, death_x))
        if rec is not None:
            rec.solved = True
            self._save()

    def note_way_in(self, game: str, level_label: str, death_x: int, state_path: str) -> None:
        rec = self.records.get(self._key(game, level_label, death_x))
        if rec is not None:
            rec.way_in = state_path
            self._save()

    def wall(self, game: str, *, threshold: int) -> StuckRecord | None:
        """The place that's stopping Billy NOW in this game, or None. Of the spots that have ended
        `threshold` lives since he last got past them, it's the one that ended a life most recently.
        One he has just worked out gets twice as long, to try the answer first."""
        counted = [r for r in self.records.values()
                   if r.game == game and r.last_at and r.deaths and not r.remediated]
        for rec in sorted(counted, key=lambda r: r.last_at, reverse=True):
            near = [r for r in counted if (r.level_label, r.area) == (rec.level_label, rec.area)
                    and abs(r.last_death_x - rec.last_death_x) <= self.NEAR]
            lives = sum(r.deaths for r in near)
            if lives >= threshold * (2 if rec.solved else 1):
                return replace(rec, deaths=lives, last_death_x=max(r.last_death_x for r in near))
        return None

    def note_capture(self, game: str, level_label: str, death_x: int, state_path: str) -> None:
        key = self._key(game, level_label, death_x)
        rec = self.records.get(key)
        if rec is None:
            return
        if state_path not in rec.captured_states:
            rec.captured_states.append(state_path)
            self._save()

    def stuck_at(self, game: str, level_label: str, death_x: int, *,
                 threshold: int | None = None) -> StuckRecord | None:
        key = self._key(game, level_label, death_x)
        rec = self.records.get(key)
        if rec is None:
            return None
        cap = threshold if threshold is not None else config.STUCK_DEATH_THRESHOLD
        if rec.deaths >= cap and not rec.remediated:
            return rec
        return None

    def mark_remediated(self, game: str, level_label: str, death_x: int) -> None:
        for rec in self.records.values():
            if (rec.game == game and rec.level_label == level_label
                    and abs(rec.last_death_x - death_x) <= self.NEAR):
                rec.remediated, rec.deaths = True, 0
        self._save()

    def mark_level_remediated(self, game: str, level_label: str) -> int:
        """Mark every death-bucket on this level as taught/fixed (Remix success).

        Zeros death counts so discovery does not re-queue from stale history. New deaths after
        this call clear `remediated` via note_death and can re-open the wall. Returns how many
        records were updated. Also backfills empty `game` on legacy rows that match the label."""
        n = 0
        for rec in self.records.values():
            if rec.level_label != level_label:
                continue
            if rec.game and rec.game != game:
                continue
            rec.remediated = True
            rec.deaths = 0
            if not rec.game:
                rec.game = game
            n += 1
        if n:
            self._save()
        return n

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            rows = json.loads(self.path.read_text())
        except (json.JSONDecodeError, OSError):
            return
        for row in rows:
            game = row.get("game", "")
            key = (game, row["level_label"], row["death_bucket"])
            self.records[key] = StuckRecord(**{k: row[k] for k in StuckRecord.__dataclass_fields__
                                               if k in row})

    def _save(self) -> None:
        config.ensure_dirs()
        rows = []
        for rec in self.records.values():
            rows.append({
                "game": rec.game,
                "level_label": rec.level_label,
                "death_bucket": rec.death_bucket,
                "deaths": rec.deaths,
                "last_death_x": rec.last_death_x,
                "remediated": rec.remediated,
                "captured_states": rec.captured_states,
                "area": rec.area,
                "last_at": rec.last_at,
                "solved": rec.solved,
                "way_in": rec.way_in,
            })
        self.path.write_text(json.dumps(rows, indent=0))


def write_trail_snapshot(snap: bytes, out_path: str, *, level_label: str,
                         approach_x: int) -> bool:
    """Persist an on-ground trail snapshot — no re-validation (vx may be >2 mid-run)."""
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_bytes(snap)
    print(f"[stuck] captured approach {level_label} x={approach_x} -> {out_path}")
    return True


def capture_approach_snapshot(session, observe, snap: bytes, out_path: str,
                              *, level_label: str, x_lo: int, x_hi: int) -> bool:
    """Save a clone snapshot if it's on-ground in the approach band (manual capture path)."""
    from .games.smb.capture_util import capture_ready, settle_mario, near_pit

    session.restore(snap)
    obs = observe()
    if obs.level_label != level_label:
        return False
    if not (x_lo <= obs.progress <= x_hi and getattr(obs.raw, "on_ground", True)):
        return False
    if not near_pit(obs):
        ok, _ = settle_mario(session, observe, allow_left=False)
        obs = observe()
        if not ok:
            return False
    if not capture_ready(obs, x_min=x_lo, x_max=x_hi, level_label=level_label):
        return False
    return write_trail_snapshot(session.clone_state(), out_path,
                                level_label=level_label, approach_x=obs.progress)


def collect_auto_states(level_label: str, record: StuckRecord) -> list[str]:
    """All auto-captured + recorded savestates for a stuck hazard. A state only works in the game it
    came from; the ones loose in auto/ date from before games were kept apart, and are Mario 1's."""
    paths = [p for p in record.captured_states if os.path.isfile(p)]
    label = level_label.replace("-", "_")
    folders = [_auto_state_dir() / (record.game or "smb")]
    if record.game in ("", "smb"):
        folders.append(_auto_state_dir())
    for folder in folders:
        if folder.is_dir():
            paths += [str(p) for p in sorted(folder.glob(f"{label}_d*.state"))]
    return list(dict.fromkeys(paths))


def _search_from_state(session, observe, state_path: str, remedy: StuckRemedy,
                       hooks, min_gain: int = 8) -> tuple[Plan | None, int, int, tuple]:
    """Run remedy-specific offline search from one savestate. Returns (plan, start_x, reach, lk)."""
    with open(state_path, "rb") as f:
        state_bytes = f.read()
    session.reset()
    session.env.em.set_state(state_bytes)
    session._refresh_ram()
    obs = observe()
    if obs.level_label != remedy.level_label:
        return None, 0, 0, obs.level_key
    start_x = obs.progress
    lk = obs.level_key

    if remedy.kind == "frame_search":
        asked_for = os.environ.get("BILLY_LIFT_FRAME_SEARCH")
        os.environ["BILLY_LIFT_FRAME_SEARCH"] = asked_for or "1"      # between attempts there is time for it
        os.environ["BILLY_LIFT_SEARCH_DEPTH"] = os.environ.get(
            "BILLY_STUCK_SEARCH_DEPTH", "8")
        os.environ["BILLY_LIFT_SEARCH_BEAM"] = os.environ.get(
            "BILLY_STUCK_SEARCH_BEAM", "48")
        os.environ["BILLY_LIFT_IDLE_MAX"] = os.environ.get(
            "BILLY_STUCK_IDLE_MAX", "240")
        try:
            plan, reach, crossed = hooks.try_frame_search(
                session, observe, obs, deep=True, min_gain=min_gain)
        finally:
            if asked_for is None:
                del os.environ["BILLY_LIFT_FRAME_SEARCH"]
        if plan and hooks.learn_cacheable(remedy.level_label, remedy.death_x, reach):
            return plan, start_x, reach, lk
        return None, start_x, reach, lk

    if remedy.kind == "pit_search":
        plan, reach = hooks.try_pit_search(
            session, observe, obs, death_x=remedy.death_x, min_gain=min_gain)
        if plan and hooks.learn_cacheable(remedy.level_label, remedy.death_x, reach):
            return plan, start_x, reach, lk
        return None, start_x, reach, lk

    return None, start_x, obs.progress, lk


def _quick_section_train(remedy: StuckRemedy, state_paths: list[str]) -> bool:
    """Fast section PPO train when offline search only gets partial progress."""
    if not remedy.section_out or not state_paths:
        return False
    try:
        from stable_baselines3 import PPO
        from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv, VecMonitor
        from .rl.section_env import SectionEnv
    except ImportError:
        print("[stuck] section train skipped (stable-baselines3 not installed)")
        return False

    milestones = ((760, 25.0), (800, 45.0), (850, 70.0), (900, 100.0))
    n_envs = min(4, len(state_paths))

    def _make_env(state: str, seed: int):
        def _init():
            env = SectionEnv(
                state, goal_x=remedy.goal_x, landing_waits=2, randomize_frames=24,
                max_steps=220, start_x=remedy.bank_x_lo,
                back_x=max(0, remedy.bank_x_lo - 80), milestones=milestones)
            env.reset(seed=seed)
            return env
        return _init

    fns = [_make_env(state_paths[i % len(state_paths)], i) for i in range(n_envs)]
    vec = DummyVecEnv(fns) if n_envs == 1 else SubprocVecEnv(fns, start_method="spawn")
    vec = VecMonitor(vec)
    resume = remedy.section_out
    if os.path.isfile(f"{resume}.zip"):
        model = PPO.load(resume, env=vec, device="cpu")
        print(f"[stuck] resuming section train from {resume}.zip")
    else:
        model = PPO("MlpPolicy", vec, device="cpu", verbose=0, n_steps=512,
                    batch_size=256, gae_lambda=0.95, gamma=0.99, ent_coef=0.03)
    model.learn(total_timesteps=remedy.section_timesteps, progress_bar=False)
    os.makedirs(os.path.dirname(remedy.section_out) or ".", exist_ok=True)
    model.save(remedy.section_out)
    vec.close()
    print(f"[stuck] section train saved -> {remedy.section_out}.zip")
    return True


@dataclass
class RemediationResult:
    success: bool
    plan: Plan | None = None
    bank_x: int = 0
    reach: int = 0
    source: str = ""
    trained: bool = False


def remediate(session, observe, cache: SolutionCache, hooks,
              remedy: StuckRemedy, record: StuckRecord,
              *, bank_fn: Callable | None = None) -> RemediationResult:
    """Extended offline search (+ optional section train) for a stuck hazard."""
    if not config.AUTO_TRAIN:
        return RemediationResult(success=False)

    state_paths: list[str] = []
    seen: set[str] = set()
    for p in remedy.savestate_paths:
        if os.path.isfile(p) and p not in seen:
            state_paths.append(p)
            seen.add(p)
    for p in collect_auto_states(remedy.level_label, record):
        if p not in seen:
            state_paths.append(p)
            seen.add(p)

    if not state_paths:
        print(f"[stuck] no savestates for {remedy.level_label} — capture on next death")
        return RemediationResult(success=False)

    print(f"[stuck] remediating {remedy.level_label} death≈{remedy.death_x} "
          f"from {len(state_paths)} state(s)...")

    best: tuple[Plan, int, int, tuple] | None = None
    best_reach = 0
    for path in state_paths:
        plan, start_x, reach, lk = _search_from_state(
            session, observe, path, remedy, hooks)
        if plan and reach > best_reach:
            if remedy.bank_x_lo <= start_x <= remedy.bank_x_hi:
                best = (plan, start_x, reach, lk)
                best_reach = reach

    if best is not None:
        plan, bank_x, reach, lk = best
        y = 0
        if bank_fn is not None:
            bank_fn(lk, bank_x, plan, reach, y=y, source="auto_stuck")
        else:
            cache.put(lk, bank_x, plan, reach, y=y, force=True)
        try:
            from .games.smb.lift_search import persist_lift_plan
            if remedy.kind == "frame_search":
                persist_lift_plan(plan, reach)
        except ImportError:
            pass
        print(f"[stuck] ✅ banked crossing @{remedy.level_label} x={bank_x} reach={reach}")
        return RemediationResult(success=True, plan=plan, bank_x=bank_x,
                               reach=reach, source="auto_stuck_search")

    if (config.STUCK_SECTION_TRAIN and remedy.kind == "frame_search"
            and remedy.section_out and best_reach >= remedy.death_x - 120):
        trained = _quick_section_train(remedy, state_paths)
        if trained:
            for path in state_paths:
                plan, start_x, reach, lk = _search_from_state(
                    session, observe, path, remedy, hooks)
                if plan and reach > best_reach and remedy.bank_x_lo <= start_x <= remedy.bank_x_hi:
                    if bank_fn is not None:
                        bank_fn(lk, start_x, plan, reach, y=0, source="auto_stuck_train")
                    else:
                        cache.put(lk, start_x, plan, reach, force=True)
                    print(f"[stuck] ✅ post-train bank @{remedy.level_label} x={start_x} "
                          f"reach={reach}")
                    return RemediationResult(success=True, plan=plan, bank_x=start_x,
                                           reach=reach, source="auto_stuck_train",
                                           trained=True)

    print(f"[stuck] remediation miss (best_reach={best_reach}, goal={remedy.goal_x})")
    return RemediationResult(success=False)


def auto_state_path(level_label: str, death_x: int, approach_x: int, game: str = "") -> str:
    """Deterministic path for an approach savestate."""
    label = level_label.replace("-", "_").replace(" ", "_")
    bucket = death_x // config.CACHE_BUCKET_PX
    return str(_auto_state_dir() / game / f"{label}_d{bucket}_x{approach_x}.state")


def save_way_in(state: bytes, game: str, level_label: str, death_x: int) -> str:
    """Keep the savestate a human starts a demo of this spot from: one per spot, always the latest."""
    label = level_label.replace("-", "_").replace(" ", "_")
    out = _auto_state_dir() / game / f"{label}_d{death_x // config.CACHE_BUCKET_PX}_way_in.state"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(state)
    return str(out)


# --- asking a human -----------------------------------------------------------------------
def read_requests(requests_file: Path | None = None) -> list[dict]:
    requests_file = requests_file or _demo_requests_file()
    if not requests_file.is_file():
        return []
    out = []
    for line in requests_file.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def write_requests(rows: list[dict], requests_file: Path | None = None) -> None:
    """Save the open requests, and the same list in words in data/remix_inbox.txt."""
    config.ensure_dirs()
    (requests_file or _demo_requests_file()).write_text(
        "".join(json.dumps(r) + "\n" for r in rows))
    inbox = config.DATA_DIR / "remix_inbox.txt"
    if rows:
        inbox.write_text("".join(
            f"Billy needs you at {r.get('game')} {r.get('level_label')} (x≈{r.get('death_x')}, "
            f"cost him {r.get('deaths', '?')} lives)\n" for r in rows))
    else:
        inbox.unlink(missing_ok=True)


def _tell_the_mac(message: str) -> None:
    if platform.system() != "Darwin":
        return
    try:
        subprocess.run(
            ["osascript", "-e", f'display notification "{message}" with title "Billy Mitchell"'],
            check=False, timeout=5, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


def wall_request(wall: StuckRecord) -> dict:
    return {"game": wall.game, "level_label": wall.level_label, "death_bucket": wall.death_bucket,
            "death_x": wall.last_death_x, "deaths": wall.deaths, "state": wall.way_in}


def request_demo(game_name: str, wall: StuckRecord, *, requests_file: Path | None = None) -> bool:
    """The final remedy: nothing Billy tried gets him past his wall, so ask the human for ONE demo.

    There is one open request per game, for the place that's stopping him now: a new wall replaces the
    last request, and asking again for the same one just keeps it fresh. True if this is a new ask."""
    rows = read_requests(requests_file)
    same = any(r.get("game") == game_name and r.get("level_label") == wall.level_label
               and abs(int(r.get("death_x", 0)) - wall.last_death_x) <= StuckTracker.NEAR
               for r in rows)
    write_requests([r for r in rows if r.get("game") != game_name]
                   + [{**wall_request(wall), "game": game_name}], requests_file)
    if same:
        return False
    _tell_the_mac(f"Billy needs you at {game_name} {wall.level_label}")
    print(f"\n  [stuck] 🙋 BILLY NEEDS YOU — {wall.level_label} x≈{wall.last_death_x} has cost him "
          f"{wall.deaths} lives and he can't work it out.")
    print("  [stuck]    Show him once, and he keeps your line:")
    print(f"  [stuck]    .venv/bin/python remix.py --no-scout --only {game_name}\n")
    return True


def withdraw_requests(game_name: str, *, requests_file: Path | None = None) -> None:
    """He got past what he asked about."""
    rows = read_requests(requests_file)
    kept = [r for r in rows if r.get("game") != game_name]
    if len(kept) < len(rows):
        write_requests(kept, requests_file)
        print(f"  [stuck] 💪 got past it himself — he doesn't need your help in {game_name} any more")
