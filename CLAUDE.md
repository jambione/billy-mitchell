# CLAUDE.md — working notes for this repo

Billy Mitchell is an agentic NES game-player that **learns an exact, position-keyed policy** and
carries abstract tactics across games. Read this before changing the learning loop.

## Run / test (always use the venv)
```bash
BILLY_HEADLESS=1 .venv/bin/python -m pytest -q tests/        # tests
# Prove the compounding loop (clears 1-1 every attempt; prints search↓/replay↑ curve):
BILLY_PRACTICE=0 BILLY_HEADLESS=1 BILLY_REPEAT_LEVEL=1 BILLY_MAX_FRAMES=8000 .venv/bin/python -u run.py --attempts 10 --no-llm
# Watch the same level get faster every playthrough (practice on):
BILLY_HEADLESS=1 BILLY_REPEAT_LEVEL=1 .venv/bin/python -u run.py --attempts 10 --no-llm --game smb
# Zelda, Phantasy Star II or Metroid by its guide, without a window (w opens one, q stops him at his next save):
.venv/bin/python -u run.py --game psii          # or: --game metroid
.venv/bin/python run.py --skills        # what he can do, and in which games
```
- `.venv` has Python 3.14 + `stable-retro` (cp314 wheel) + `requests`/`numpy`. The ROMs and `data/`
  are gitignored. One-time setup: `./emulator/setup_retro.sh`.
- Env knobs: `BILLY_HEADLESS=1` (no window), `BILLY_TURBO=1` (no realtime pacing), `BILLY_MAX_FRAMES`
  (cap an attempt), `BILLY_REPEAT_LEVEL=1` (end each attempt at first clear → repeat the same level),
  `BILLY_RETRO_GAME` (integration id override).

## Architecture (the seam that matters)
Game-agnostic engine talks only to contracts in `billy/abstractions.py`:
`Session` (7 methods) · `Game` (observe/boot/make_reflex) · `Observation` (generic `progress`,
`level_key`) · `ReflexPolicy`. A new console = `systems/<x>/`; a new title = `games/<y>/`.
The retro transport (`systems/nes/retro_session.py`) is console-parameterized (controller module +
RAM size); `systems/snes/` + `games/smw/` ride it with LOGICAL buttons (A=jump→SNES B, B=run→SNES Y
via `RETRO_NAMES`) so the shared reflex carries across consoles. SMW is scaffold-only until a ROM
lands — bring-up checklist in `billy/games/smw/STATUS.md`.

Decision flow per hazard (in `director.py` `run_attempt`):
**cache-hit → verify on clone → replay** ⚡; else **micro-search on a clone (invisible) → bank** 🔍;
else **LLM**. On death → **learn-from-death** (search a survivor past the death, bank it) 🧠.

## Tiers
1. **Reflex** — `games/common/platformer.py` `PlatformerReflex(PhysicsProfile)`; routine play, no LLM.
2. **Tapes** — `knowledge/tape.py`; whole-trajectory input streams per level/screen, tape-first replay
   after a clone-verify (`tape%` column). Tapes EXTEND when exhausted (replayed chunks re-seed the
   recording — never replace a tape with a suffix), chain across screens, and persist partials to the
   frontier on a timed-out-alive attempt. A clearing tape may carry an **entry-state anchor**
   (`entry_state` sidecar) restored at level begin — this is what makes a MOVING hazard (1-3's lift,
   phase-set at level load) reproduce: the input stream only replays from that exact state. Anchored
   tapes are never dropped on a verify miss (a miss means the live approach differed, not that the
   tape is wrong). This cleared 1-3 → Billy now marches into World 2.
3. **SolutionCache** — `knowledge/cache.py`; exact verified sequences keyed `(level_key, x_bucket)`.
   The compounding memory. Persisted tiny (button steps only) to `data/solutions.jsonl`.
   **Reachback**: on a miss (or weak hit), a HIGH-reach entry a few buckets behind is clone-verified
   from the live state before replay — demos bind to their exact state, so verify decides honestly.
   **Path lessons** (`knowledge/paths.py`, `data/lesson_paths.jsonl`): a death lesson keeps the WHOLE
   input path from the exact state its stretch of play began in (a "leg": respawn, new screen, demo
   warp) through the move and the landing; the next life from that state replays it. A position key
   alone is missed whenever Billy crosses the spot mid-move. When the quick search beside a death
   finds nothing, `_work_past` searches properly from further back, a different way each life.
4. **Micro-search** — `director.py` `_micro_search`/`rollout_candidate`; runs on
   `session.clone_state()` under `search_mode()` so frames never display (no visible rewind).
   Candidates = reflex spread + Skills, incl. distilled `sequence` skills (`knowledge/distill.py` —
   significant banks auto-become transferable, console-gated, search-seeded only).
   `BILLY_PARALLEL_SEARCH=N` fans candidates out to N emulator workers (`search_pool.py`).
5. **Human demos** — PULL: `stuck_trainer.StuckTracker` counts the lives lost at each spot since he
   last got past it. The spot that has cost `stuck_death_threshold()` of them and is ending lives NOW is
   his **wall**; between attempts he works on it (`Director.work_on_wall`) and, if that fails, asks for a
   demo of it: one open request per game (`data/demo_requests.jsonl`), withdrawn once he gets past.
   A dead end counts as the lives he had left, and so does getting nowhere for `MAX_VAIN_SEARCHES` /
   `MAX_VAIN_FRAMES`. Each request carries a savestate to start from (`_way_in`: room for a run-up,
   nothing hits you in the first seconds). `remix.py` = he plays until he's stuck, you show him, repeat;
   the game waits, frozen, until you press a button. PUSH: **T in the watch window** = live
   takeover (`director._human_takeover`) — the segment banks from Billy's own live state (the
   durable carrier; mid-level savestate demos often fail verify from shifted approaches).
   One demo = cache entry + tape (`teleop.py --tape`) + distilled skill + BC warm-start
   (`train_section.py --demo`, `billy/rl/bc.py`).
6. **Walkthrough guide** — `knowledge/guide.py`; a text FAQ at `walkthrough/<SYSTEM>/<game>` is
   ingested once (LLM read merged with heuristic parse → `data/guides/`). Seeds search candidates
   + LLM prompt context. Advice only, never authority.
7. **LLM (Billy/Coach)** — only when search finds nothing / persona. Off the hot loop.

**Perfecting** — `knowledge/perfect.py`, `Director._practice`: after every clear, Billy looks off-screen
for a faster run of that level (best-first search on time lost against `Game.top_speed`), and keeps
it only if the whole level replays from its saved start without a death and the clear isn't slower.
One session is `BILLY_PRACTICE` emulated frames (40000 ≈ 10s; 0 = off, which is how the regression
guard below must be run). After a full pass with no gain the tape is marked PERFECTED. Opt a game in
with `practice_moves` + `top_speed` (SMB family only so far). It speeds up the route Billy took; it
doesn't discover shortcuts such as 1-1's underground pipe.

**Skills and playing by the guide** (`billy/skills/`, `billy/guided.py`; Phantasy Star II, Metroid, Zelda) — a second way to
play, for games that are about where to go rather than about reflexes. It shares the emulator, not the Director.
- A **skill** is an abstract class with the know-how in it: find the way, ride, travel, rehearse, win a fight, look
  after the party, train, shop, dress, explore, run and jump, cross the land, hunt, beat somebody big,
  clear a room, use the right item, find what is hidden,
  follow a guide. Its abstract methods are what a new game has to
  provide; optional hooks have harmless defaults. A game's player inherits the skills it needs. Nothing about any one
  game goes in there, and every skill is proven on a made-up game first (`tests/toy_rpg.py`, `test_rpg_skills.py`).
  These are not the tactics of `knowledge/skills.py`, which seed a search.
- `knowledge/objectives.py` reads the guide into ordered objectives (get to, train to, buy, clear, ...); the game says
  what counts as a place or a thing (`games/psii/lore.py`, which also holds what the guide leaves unsaid).
- `Rehearsing` tries things on copies of the game (one emulator per process, so each copy is a worker) and then does
  what went best. `Battling` works a hard fight out round by round.
- `Following` checks each objective against the game's memory, saves after each and along the way, and keeps a journal
  (`skills/journal.py`) in `data/adventure/<game>/`: how far he is, which fights and places pay, what hurts whom. The
  next playthrough starts from that and is held against the best time for every objective.
- `skills/strategy.py` decides what to leave out next time. The guide is cut into stretches that end with a dungeon; he
  tries less training, and no fighting for the money for gear, in many of them at once but never in two in a row, and
  keeps it only if that stretch and the next were quicker together. Changing one thing per playthrough and judging it by
  the total time got nowhere: luck in the fights hid every gain (149, 156, 149 min for the first 43 objectives).
- `games/psii/`: `rom` (maps, chests, prices from the user's cartridge), `memory` (the game's RAM), `world` (maps as a
  graph), `hands` (the pad), `fighter`, `errands` (shops, inns, gear), `explorer` (dungeons), `adventure` (the lot).
- `games/metroid/` (platform game): `rom` (map, doors, things), `terrain` (what carries Samus, as a `Footing`), `memory`,
  `samus` (her moves), `travels` (lifts, missile doors, supplies), `lairs` (bosses, escape), `lore`, `adventure`. The guide
  says what and in which order, the cartridge where; how to get there is worked out by `Leaping`: a race between copies,
  led by a map that knows gravity. Ways he has gone are kept by stance (`skills/ways.py`), which only ever suggests moves:
  the copy still has to play them.
- `games/zelda/` (seen from above): `rom` (both quests' screens, dungeons, secrets, shops: `Rom.in_quest`), `land` (what
  carries Link, as a `Plane`), `memory`, `link` (his moves, what a moment is worth), `travels` (getting about, caves, money,
  health), `dungeons` (doors, keys, blocks, bosses), `lore`, `adventure`. The dungeon numbers on the screen aren't the game's own
  in the second quest: `Rom.dungeon` translates. The old way (`game`, `perception`, ...) is `--by-search`.
- `systems/nes/bare.c`: a NES without picture and sound for the copies, exact for Metroid and Zelda
  (`tests/test_bare_nes.py`). What it can't do it reports (`CantTell`). A game saved there can't be loaded on the emulator, so what was
  found is pressed again for real.
- No window by default. He writes down what he presses (`watching.Film`, `data/watch/<game>.film`), and `watch.py` (the w
  key, `Billy-Watch.command`) plays that on a console of its own, a little behind him, with sound (`sound.py`; M turns it
  off, `BILLY_SOUND` sets the volume, 0 = none). Pictures are handed over midway between two refreshes of the display
  (`display.py`): near a refresh, or paced by a timer, it stutters.

Session-level: `knowledge/routes.py` records every observed transition into a persisted map
(`data/routes.jsonl`; multi-level-skip clears = WORLD WARPs, e.g. 1-2 → 4-1). `strategist.py`
`RouteStrategist` DECIDES with it — plans the warp-preferring path to the furthest-known level,
names the next objective (logged on entry, fed to the LLM). Warp preference comes from a
per-game progress `rank` (SMB world/stage ordinal is the default; other games can supply
`Game.route_rank` — else it degrades to frontier exploration). The furthest level-start
checkpoint is saved to `data/checkpoints/<game>/` — `run.py --resume` continues the march there
next session. Zelda's `progress` includes monotonic per-screen COMBAT credit (kills + room-clear)
so fight demos/search bank on combat-walled screens.

## Invariants — do not break
- **Exact-replay only.** The cache replays the *exact* button sequence from the same state. Embeddings
  (Skills/KB) may **seed search candidates**, but must **never** drive a blind replay (fuzzy match →
  wrong action → death).
- **Don't cache non-progress.** A "solution" must survive *and* advance (`reach > start + MIN`); a
  plan that merely avoids death is a stall. See `_MIN_PROGRESS_PX`.
- **Rollout `settle` is a POST-candidate budget**, not a total. (The Phase-0 bug: a ~50-frame jump
  consumed a 50-frame total budget, so a death just past the landing was never simulated.) Keep the
  coast-forward loop running after every candidate.
- **"Not dead yet" in mid-air isn't survived** (`abstractions.see_it_land`). When the settle budget ends in a fall, the rollout
  watches it to the end. If it kills him, the plan is good for as far as he last STOOD after it (the fatal jump may be the
  coast's own, a hazard further on), and for nothing if he never came down. Calling every such fall a death is wrong too: he
  then learned nothing at all in 1-3 and 3-3. Try a change here in real play, not only in tests.
- **A plan is verified only UP TO a transition.** Rollouts chunk-step and stop scoring at a
  level/area advance (mid-plan death must be SEEN, not masked by flag decay through the reload);
  `_commit` stops replaying at a level_key change for the same reason. (The 1-3 x=283 loop: a
  transition-bonused exit-pipe plan replayed its unverified tail straight into the next level's
  first pit, inside one commit — no 🏁, checkpoint stuck, learn-from-death starved.)
- **Snapshot/learn/replay only ON-GROUND** spots — airborne states don't reproduce across passes.
- **Checking a plan must leave the live game untouched.** Anything that restores another state on the
  live session (`verify_demo`, rollouts) must put the live state back before play continues. (The 4-2
  x=322 loop: with no usable demo left, `_try_taught_demo` left Billy at the END of the last demo it
  checked, so an honestly verified line replayed from the wrong spot and died, every life.)
- **Blame the line that ran.** A borrowed line (reachback, or another height on the tile) isn't keyed at
  Billy's position: prove it on a clone first (`_replay_ok`) and charge failures through
  `_replay_failed`, never by position.
- **Prove a saved path by playing all of it**, never by comparing savestates: two saves of the same
  moment can differ in bytes the game never reads (4-2 past x=717), and good lessons get rejected.
- **Give a lesson several follow-ups before dropping it.** One unsolved death after it doesn't make it
  wrong (4-3 kept throwing away the right answer at x=572).
- **Every search needs a frame limit.** 1-3's lift search had none and could run for hours on one death;
  it now gets `DEEP_SEARCH_FRAMES` per death (`director._Limited`).
- **A search for any way through has to spread out** (`perfect.SPREAD`). Falls into a pit all look further on than the way
  round it, and hundreds of nearly identical ones ate up `_work_past`'s frames in 1-3. Practice, which wants the fastest way,
  doesn't spread. The search made for 1-3's lift never found a crossing and is off (`BILLY_LIFT_FRAME_SEARCH=1`).
- **Once a level is won, wait** (`Game.already_won`). Mario stands at the castle door while the time left is counted, longer the
  quicker he was; Billy took that for a dead end, gave up an attempt he had won and dropped what had got him there.
- **Testing how he learns? Leave practice on.** `BILLY_PRACTICE=0` switches `_work_past` off as well.
- **Progress isn't the only way forward.** An exit pipe swallows Mario with no progress at all (4-2
  x=2990): searches for a way out must also accept `Game.leaving` and a change of `Observation.place`.
- **Compare positions by `Observation.place`, not `level_key`.** SMB's bonus rooms and exits keep the
  level_key and restart x (4-2's exit pipe: 2990 → 2872). Lives lost, dead ends and the snapshot trail
  all mixed the two sides up. Saved solutions and tapes stay keyed by `level_key` (verified on replay).
- **`progress` isn't always a place.** Zelda's is a score, so crossing to the next screen is a finished
  demo even at +1 (`Game.remix_moved_on`). A game whose progress lives in the Game object, not in its
  state, can't learn from a demo: `takes_demos = False` (Phantasy Star II).
- **Zelda's room number (0xEB) flips back to the old room mid-scroll**; perception reads 0xEC while the
  mode is 7. Without that, one scroll looked like three screen changes and tapes looped.
- **Tests never touch `data/`**: patch `config.DATA_DIR` *and* the paths modules copied from it at import
  (`remix.REQUESTS_FILE`, `remix.CLEARED_FILE`).
- **Memories are per game.** SMB and The Lost Levels share level keys; tapes, lessons and the cache all
  carry a game id, so one can't overwrite the other's.
- **What he notes about a place belongs to a stage of the story** (`guidebook.Notes`). Without that the second
  playthrough began by running from every fight, because the first town "pays much more": it had, at the end of the
  first one.
- **Genesis RAM comes with the two bytes of every word swapped.** Read it through `psii/memory.py` only
  (`byte`, `word`, `long`).
- **"He can walk" isn't "he has landed".** Falling down a shaft of 14 floors there are moments when the game takes a
  button; a warp step waits for the pad to work where it is meant to end (`hands.END_OF_FALL`).
- **The cartridge has a bug of its own**: what Lutz says before the Neisword overwrites the sound player's memory, and
  the next wait for a jingle never ends. `Hands._mend_the_sound` pauses and goes on, which restarts it.
- **"Another tank" has to mean the same one every time** (`journal.meant`), or leaving one out makes the next goal hunt for
  something else. And the estimate of the rest of a remembered way isn't trusted: it is seen through on the copy first
  (`leaping._see_through`), or ways get longer from one playthrough to the next.
- **Whatever is pressed for real goes through `controls.Controls`**, or it is missing from the film and the window goes astray.
- **In Zelda he plans with parts of rooms** (`dungeons.Part`): water and blocks cut some rooms up, and which doors he gets to
  depends on where he came in. A block on a crossroads goes away from him, so straight on he never gets; some shutters open
  only from the other side (`stays_shut`), some tunnels lead only one way (`goes_down`).
- **What he can't do without can differ from one part of a game to the next** (`may_leave_out`): the Bracelet and the Magic Key
  are only needed in Zelda's second quest. Leaving them out there ate up all he had gained in the first.
- **A map with stairs is one-way**: distances *to* stairs exist, *from* them don't. Check plans without the ladder and with an
  empty bag as well; a full one hides the mistakes.
- **"Nobody left" isn't "beaten"**: Ganon has no hit points during the scene before the fight, and that once counted as won.
- **Try it in his head before he spends it** (`Pad.imagining`): which way to push a block, where to stand for the candle that
  burns once per screen. A block pushed the wrong way opens the door and bars the way to it.
- **What a map says of a place, test against the game's own tables** (`test_zelda_rom.py` does so for both quests): one wrong
  offset and the second quest's lake was a temple.
- **The walkthroughs aren't ours**: their notices forbid passing them on. Tests use made-up guide text.
- **Behaviour-preserving refactors** to the reflex must keep the 1-1 clear + identical compounding
  curve (the regression guard).

## Known limits (honest)
- Within-level compounding is **partial** for POSITION-KEYED cache entries: static geometry
  caches+replays; moving enemies re-search each pass (position-bucketed replay is timing-sensitive →
  replay-verify falls back to live-search). The **whole-level tape** (esp. entry-state-anchored) is the
  answer where it exists — it reproduces the whole trajectory incl. moving lifts deterministically
  (this is how 1-3 clears). Search→0 within a level needs that whole-trajectory determinism.
- Cross-game transfer: the **shared reflex** is the primary carry-forward (SMB2-Japan plays with zero
  new reflex code). The **Skill layer** adds candidate diversity that can unblock a hazard (seeded run
  reached further on Lost Levels 1-1), at the cost of more rollouts.

## Deferred (not built yet): VLM/pixel perception, hierarchical strategist, self-improvement/offline
distillation, parallel sessions, dashboards. In-memory cosine is fine — no vector DB needed at this scale.
```
End PR/commit messages with: Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>
```

## Agent skills

### Issue tracker

GitHub Issues on `jambione/billy-mitchell` via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default role labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout: root `CONTEXT.md` + `docs/adr/`. See `docs/agents/domain.md`.
