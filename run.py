#!/usr/bin/env python3
"""Billy Mitchell learns to play games.

The emulator now runs in-process via stable-retro (one-time setup: ./emulator/setup_retro.sh).
    python run.py --attempts 20
    python run.py --attempts 5 --no-llm           # pure reflex run (no Billy/Coach)
    python run.py --game smb_lost --seed-skills    # SMB2-Japan, seeded with SMB transfer skills
    BILLY_HEADLESS=1 python run.py ...             # no window (fast benchmarks)
    python run.py --game psii                      # by the guide, no window; press w for one (or --watch)
    python run.py --game metroid                   # the same way
    python run.py --game zelda                     # the same way, both quests
    python run.py --skills                         # what he can do, and in which games
"""
from __future__ import annotations

import argparse
import sys

from billy import config, llm
from billy.abstractions import BootError, Game
from billy.director import Director
from billy.games.metroid import MetroidGame
from billy.games.smb import SmbGame
from billy.games.smb_lost import SmbLostGame
from billy.games.pixel import PixelPlatformerGame
from billy.games.psii import PsiiGame
from billy.games.shmup import ShmupGame
from billy.games.smw import SmwGame
from billy.games.zelda import ZeldaGame
from billy.knowledge import KnowledgeBase, SkillLibrary

GAMES = {"smb": SmbGame, "smb_lost": SmbLostGame, "zelda": ZeldaGame, "smw": SmwGame,
         "pixel": PixelPlatformerGame, "shmup": ShmupGame, "psii": PsiiGame, "metroid": MetroidGame}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Billy Mitchell plays games.")
    p.add_argument("--attempts", type=int, default=10, help="number of attempts to play")
    p.add_argument("--game", choices=sorted(GAMES), default="smb", help="which title to play")
    p.add_argument("--no-llm", action="store_true",
                   help="pure reflex run (no Billy/Coach LLM calls)")
    p.add_argument("--seed-skills", action="store_true",
                   help="seed the SkillLibrary with SMB's transferable tactics (cross-game carry-forward)")
    p.add_argument("--no-guide", action="store_true",
                   help="skip walkthrough ingestion/usage (walkthrough/<SYSTEM>/<game>)")
    p.add_argument("--fresh", action="store_true",
                   help="wipe learned lessons, solution cache AND skills before starting")
    p.add_argument("--from-start", action="store_true",
                   help="zelda, psii, metroid: from the beginning of the game, with everything he has learned")
    p.add_argument("--resume", action="store_true",
                   help="start at the furthest level-start checkpoint saved by a previous "
                        "session (the march toward game completion continues instead of "
                        "replaying every solved level from 1-1)")
    p.add_argument("--rl", metavar="MODEL", default="",
                   help="use a trained PPO policy (a .zip from train_rl.py) as the reflex tier; "
                        "the hand-crafted reflex remains the fallback at hazards")
    p.add_argument("--rl-sections", action="store_true",
                   help="enable hazard-scoped RL sub-policies (e.g. 1-3's platform/lift chain): "
                        "they SEED micro-search with a learned crossing candidate, which search "
                        "still verifies and the cache banks — the reflex/cache/search loop is unchanged")
    p.add_argument("--skills", action="store_true", help="list what Billy can do and in which games, and stop")
    p.add_argument("--minutes", type=float, default=None,
                   help="games played by their guide (psii, metroid, zelda): stop after about this long (default: play on until "
                        "he's done, needs help, or q)")
    p.add_argument("--watch", action="store_true",
                   help="games played by their guide: open a window right away (it can be closed and reopened)")
    p.add_argument("--by-search", action="store_true",
                   help="psii, zelda: explore by search and reflex, the way the other games are played, not by the guide")
    args = p.parse_args(argv)

    config.ensure_dirs()
    if args.skills:
        from billy import skills
        print(skills.report({name: g().skilled_players() for name, g in GAMES.items()}))
        library = SkillLibrary().skills
        print(f"\nBesides these he has {len(library)} tactics that seed his searches in the platform games "
              f"(data/{config.SKILLS_FILE.name}).")
        return 0
    if args.by_search and not GAMES[args.game].by_search:
        p.error(f"he plays {GAMES[args.game].name} only by its guide")
    if not args.by_search and GAMES[args.game].by_the_guide is not Game.by_the_guide:
        from billy import guided
        if args.fresh:
            guided.forget(args.game)
        return guided.run(GAMES[args.game](), args.game, args.attempts, args.minutes, args.watch, args.from_start)
    use_llm = not args.no_llm
    if use_llm and not llm.health():
        print(f"[warn] LM Studio unreachable at {config.LMSTUDIO_BASE_URL} — "
              f"Billy will improvise with fallbacks (load a model to fix).")
    if args.fresh:
        for f in (config.LESSONS_FILE, config.SOLUTIONS_FILE, config.SKILLS_FILE,
                  config.TAPES_FILE, config.LESSON_PATHS_FILE):
            if f.exists():
                f.unlink()
        print("[run] wiped prior lessons + solution cache + skills; Billy starts from scratch.")

    skills = SkillLibrary()
    if args.seed_skills:
        skills.seed_starter()
        print(f"[run] seeded {len(skills)} transferable skills.")

    game = GAMES[args.game]()
    game.cli_name = args.game   # for self-describing outputs (e.g. demo-request teleop commands)
    # Walkthrough learning: a text FAQ at walkthrough/<SYSTEM>/<game> is ingested once
    # (LLM read when available, heuristic otherwise) and then seeds search + LLM prompts.
    from billy.knowledge.guide import load_guide_for
    guide = None if args.no_guide else load_guide_for(game, args.game)
    sections = None
    if args.rl_sections:
        # Lazy import (torch/SB3 only needed with RL). Sub-policies seed micro-search at their
        # registered hazards; the cache/search/reflex loop is otherwise untouched.
        from billy.rl.section_policy import SectionController, sections_for_game
        sections = SectionController(sections_for_game(args.game), game_id=args.game)
    director = Director(game, KnowledgeBase(), use_llm=use_llm, skills=skills,
                        sections=sections, guide=guide)
    if args.rl:
        # Lazy import so torch/SB3 are only needed when actually using RL. The learned policy
        # becomes the reflex tier; its fallback is the game's hand-crafted reflex, so cache +
        # micro-search + learn-from-death + LLM still own the lethal hazards.
        from billy.rl.learned_reflex import LearnedReflex
        director.reflex = LearnedReflex(args.rl, fallback=director.reflex)
    print(f"[run] {game.name} on {game.system.name} (in-process stable-retro).")
    if not args.resume:
        _, meta = director._checkpoint_paths()
        if meta.exists():
            print("[run] a frontier checkpoint exists — add --resume to continue the march "
                  "toward game completion from there.")
    try:
        director.run_session(args.attempts, resume=args.resume)
    except BootError as e:
        print("[error]", e)
        return 1
    except TimeoutError as e:
        print("[error]", e)
        return 1
    except KeyboardInterrupt:
        print("\n[run] interrupted — Billy demands a rematch.")
        return 130
    finally:
        if len(director.routes):
            print(f"[routes] discovered map ({len(director.routes)} edges):\n"
                  f"{director.routes.describe()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
