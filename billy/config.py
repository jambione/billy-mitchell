"""Engine configuration for Billy Mitchell (game-agnostic).

Endpoints, model ids, filesystem paths, and the loop tunables shared by every game. The
emulator now runs in-process (stable-retro), so there is no file-IPC protocol here anymore.
Game-specific physics/reflex constants live with each game (e.g. games/smb/tuning.py).
"""
from __future__ import annotations

import os
from pathlib import Path

# --- Repo / data paths ------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
ROMS_DIR = REPO_ROOT / "roms"
DATA_DIR = REPO_ROOT / "data"              # lessons.jsonl, solutions.jsonl, metrics
LESSONS_FILE = DATA_DIR / "lessons.jsonl"
SOLUTIONS_FILE = DATA_DIR / "solutions.jsonl"   # position-keyed solution cache (the policy)
TAPES_FILE = DATA_DIR / "tapes.jsonl"           # whole-trajectory level replays (search→0)
SKILLS_FILE = DATA_DIR / "skills.jsonl"         # transferable abstract tactics (cross-game)
LESSON_PATHS_FILE = DATA_DIR / "lesson_paths.jsonl"   # death lessons as whole replayable paths
METRICS_FILE = DATA_DIR / "metrics.jsonl"
ROUTES_FILE = DATA_DIR / "routes.jsonl"         # discovered level topology (clears/warps/screens)
CHECKPOINTS_DIR = DATA_DIR / "checkpoints"      # furthest level-start savestates (cross-session resume)

RAM_SIZE = 0x800            # NES work RAM 0x0000-0x07FF (first 2KB of env.get_ram())

# --- LM Studio (OpenAI-compatible) ------------------------------------------------------
LMSTUDIO_BASE_URL = os.environ.get("LMSTUDIO_BASE_URL", "http://localhost:1234/v1")
# Strategy/analysis model. Qwen2.5-Coder-7B (MLX, 4-bit) is fast on Apple Silicon; swap to a
# general instruct model via BILLY_CHAT_MODEL for richer persona/strategy if you load one.
CHAT_MODEL = os.environ.get("BILLY_CHAT_MODEL", "qwen2.5-coder-7b-instruct-mlx")
EMBED_MODEL = os.environ.get("BILLY_EMBED_MODEL", "text-embedding-nomic-embed-text-v1.5")
LLM_TIMEOUT_S = float(os.environ.get("BILLY_LLM_TIMEOUT", "120"))

# --- Engine loop tunables (game-agnostic) -----------------------------------------------
# Game-specific reflex/physics constants live with each game (e.g. games/smb/tuning.py).
BILLY_PLAN_MAX_FRAMES = 90  # cap on a single Billy LLM macro before re-observing
KB_TOP_K = 4                # lessons retrieved into Billy's prompt
# Safety cap (~10 game-minutes) per attempt; override with BILLY_MAX_FRAMES for quick benchmarks.
MAX_ATTEMPT_FRAMES = int(os.environ.get("BILLY_MAX_FRAMES", 60 * 60 * 10))

# Continuous playthrough: keep going past each level clear, checkpointing the new level.
# Env-overridable so a "full clear" run can let one attempt blaze through many levels.
MAX_LEVELS_PER_ATTEMPT = int(os.environ.get("BILLY_MAX_LEVELS", 8))   # stop an attempt after this many clears
RESPAWNS_PER_ATTEMPT = int(os.environ.get("BILLY_RESPAWNS", 3))       # retries from checkpoint per attempt

# --- Micro-search + solution cache (the compounding-learning core) ----------------------
MICRO_SEARCH = True
SEARCH_SLOT = 1             # savestate slot reserved for search checkpoints (0 = level start)
SEARCH_HORIZON_FRAMES = 50  # frames to simulate each candidate at a live danger (quick sim)
LEARN_HORIZON_FRAMES = 150  # longer rollout for learn-from-death (must traverse the death zone)
MIN_RUNWAY_PX = 24          # learn-from-death needs at least this much room before a hazard
CACHE_BUCKET_PX = 16        # solution-cache key granularity (one NES tile)
# Route-awareness (Phase 1): a cache/route node is keyed on (level, x_band, y_band) — the y band
# disambiguates a high road from a low road at the SAME x (the high ledge vs the main path), which a
# 1-D x-only key conflated. Coarse so one flat platform stays a single node.
CACHE_Y_BAND_PX = 24
# When micro-search scores candidates, penalise one that lands on a node already proven to dead-end
# (stall-breaker fired there), and add a small GRAVITY tiebreak preferring the lower/grounded path
# when x-progress is comparable — so Billy stops greedily climbing into dead-ends / past low exits.
# (SMB elevation = mario_y, where LARGER = lower on screen, so a positive weight prefers staying low.)
ROUTE_DEAD_PENALTY = 50_000
# Phase 2a — backward dead-end propagation: when a node dead-ends, also mark+drop the last N nodes of
# the APPROACH that led there, so next pass the search avoids that branch (e.g. the high road) and the
# re-search routes the other way. The 2-D key means marking the high-road nodes dead leaves the low
# road (same x, different y band) open. Keep small — marking too much of the approach dead nukes
# legit path nodes and regresses the route.
DEADEND_BACKTRACK = 4
# Gravity tiebreak (prefer the lower road on comparable x): a blanket version cost 1-1 score (lower
# paths = fewer coins) without cracking 1-2's exit, so it's OFF by default. The real route-finding is
# dead-end memory + Phase-2 backtracking, not a blanket bias. Kept as a tunable knob.
ELEVATION_TIEBREAK = 0.0
MAX_BUCKET_VISITS = int(os.environ.get("BILLY_MAX_BUCKET_VISITS", 8))  # same hazard N times w/o passing -> give up
# Searches, or frames of play, in one life that got him no further than he had already been -> give up.
# Some places are exempt from the limit above (pipe mouths, Zelda's screen edges), where he could search
# for an hour, and he can walk in circles without searching at all. The most that still ended in
# progress, over eight test runs in four games: 8 searches, 2,700 frames.
MAX_VAIN_SEARCHES = 24
MAX_VAIN_FRAMES = 60 * 60
# Reachback verify: on an exact-key cache miss, a HIGH-reach entry banked a few buckets behind
# (typically a human demo whose exact tile the live run never lands on) is clone-verified from
# the CURRENT state and replayed only if it provably survives+advances. The verify is the gate.
REACHBACK_MIN_GAIN = int(os.environ.get("BILLY_REACHBACK_MIN_GAIN", "200"))
# Trust-replay (default): replay cached plans verbatim; a deterministic emulator reproduces them.
# Set BILLY_VERIFY_REPLAY=1 to instead clone-check each replay (re-searches on mismatch — can drift).
VERIFY_REPLAY = os.environ.get("BILLY_VERIFY_REPLAY", "0") == "1"
# Dense brute-force grid at hard walls the focused spread can't crack (e.g. 1-2's low-ceiling +
# enemy ledge at x=908). Fires ONLY as a fallback when the focused micro-search fails to progress,
# and stops at the first surviving+advancing candidate (early-exit), so its ~40-candidate cost is
# paid only at genuine walls and only until one works — then it's cached forever. On by default;
# set BILLY_EXPANDED_FALLBACK=0 to disable. (BILLY_EXPANDED_SEARCH kept as a back-compat alias.)
EXPANDED_FALLBACK = (os.environ.get("BILLY_EXPANDED_FALLBACK",
                                    os.environ.get("BILLY_EXPANDED_SEARCH", "1")) == "1")
EXPANDED_SEARCH = EXPANDED_FALLBACK   # back-compat alias

# --- Parallel micro-search (worker-pool candidate evaluation) ----------------------------
# N worker subprocesses (one emulator each — stable-retro allows one per process) evaluate
# search candidates concurrently. 0 = serial (default; the regression-guard baseline).
PARALLEL_SEARCH = int(os.environ.get("BILLY_PARALLEL_SEARCH", "0"))

# Ceiling on the frame-by-frame lift search, per death or live hazard (~4k frames per second). Without
# one, a death at 1-3's lift could search for hours with the picture frozen.
DEEP_SEARCH_FRAMES = int(os.environ.get("BILLY_DEEP_SEARCH_FRAMES", "80000"))

# Practice after a clear: emulated frames spent looking for a faster run of the level just finished
# (off-screen, ~4k frames per second; 0 turns it off). See knowledge/perfect.py.
PRACTICE_FRAMES = int(os.environ.get("BILLY_PRACTICE", "40000"))

# --- Skill distillation (cross-game transfer of banked maneuvers) ------------------------
# Significant banked crossings are distilled into `sequence` Skills (exact plan + situation
# embedding) that seed micro-search at SIMILAR hazards anywhere. Search-verified before commit.
DISTILL = os.environ.get("BILLY_DISTILL", "1") == "1"

# --- Auto-Stuck Trainer (closed-loop self-improvement) ----------------------------------
AUTO_TRAIN = os.environ.get("BILLY_AUTO_TRAIN", "1") == "1"
STUCK_DEATH_THRESHOLD = int(os.environ.get("BILLY_STUCK_DEATHS", "4"))
STUCK_SECTION_TRAIN = os.environ.get("BILLY_STUCK_SECTION_TRAIN", "1") == "1"


def ensure_dirs() -> None:
    """Create the data dir if missing. Cheap and idempotent."""
    for d in (DATA_DIR, ROMS_DIR):
        d.mkdir(parents=True, exist_ok=True)
