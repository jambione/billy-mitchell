#!/usr/bin/env python3
"""Open a window on the game Billy is playing right now.

    python watch.py                    # whichever game is in progress
    python watch.py psii               # this one
    python watch.py psii --best        # his best playthrough so far, from the beginning

He writes down which buttons he presses, and the window plays that on a console of its own (`billy/watching.py`). It
begins a little behind him and falls back, because he doesn't have to keep to 60 frames a second. If he isn't playing it
shows the last game he played.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from billy import watching
from billy.display import Display
from billy.sound import Speaker

SCALE = 3
STRIP = 92                     # room for the text under the picture, in window units
DARK = (0.07, 0.07, 0.09, 1)   # behind the text
KEYS = "space: speed (now {}×)   ← →: goal back, goal on   n: where he is now   m: sound ({})   esc: close"


class Window:
    """The picture, what he is up to, and a few keys."""

    def __init__(self, show: watching.Show, session, still_at_it: bool = False) -> None:
        import pyglet
        pyglet.options.dpi_scaling = "stretch"           # draw in window units on a Retina display too
        self.pyglet, self.show, self.session = pyglet, show, session
        self.projector, self.speaker = watching.Projector(show, session, still_at_it), Speaker(display=Display())
        self.quiet, self.open = False, True
        self.window = None
        self.labels: list = []

    # --- the window ---------------------------------------------------------------------------------------
    def _open(self, width: int, height: int) -> None:
        self.window = self.pyglet.window.Window(width * SCALE, height * SCALE + STRIP, caption="Watching Billy",
                                                vsync=not self.speaker.display)
        self.window.switch_to()
        self.pyglet.gl.glClearColor(*DARK)
        key, film = self.pyglet.window.key, self.projector
        does = {key.SPACE: film.change_speed, key.LEFT: film.turn_back, key.RIGHT: film.turn_on, key.N: film.to_now,
                key.M: self.hush, key.ESCAPE: self.close, key.Q: self.close}

        @self.window.event
        def on_key_press(symbol, modifiers):
            does.get(symbol, lambda: None)()
            return self.pyglet.event.EVENT_HANDLED

        @self.window.event
        def on_close():
            self.close()
            return self.pyglet.event.EVENT_HANDLED

    def hush(self) -> None:
        self.quiet = not self.quiet

    def close(self) -> None:
        self.open = False

    def _text(self) -> None:
        speed = self.projector.speed
        lines = [*self.projector.about(),
                 KEYS.format(speed, "off" if self.quiet else "only at 1×" if speed > 1 else "on")]
        if [label.text for label in self.labels] != lines:
            looks = [(15, (255, 220, 60, 255)), (12, (235, 235, 235, 255)), (10, (150, 150, 150, 255))]
            self.labels = [self.pyglet.text.Label(t, x=12, y=STRIP - 22 - 28 * i, anchor_y="center", font_size=size,
                                                  color=colour, width=self.window.width - 24)
                           for i, (t, (size, colour)) in enumerate(zip(lines, looks))]
        for label in self.labels:
            label.draw()

    def draw(self) -> None:
        picture = self.session.read_state().rgb
        if picture is None:
            return
        height, width, _ = picture.shape
        if self.window is None:
            self._open(width, height)
        self.window.switch_to()
        self.window.dispatch_events()
        self.window.clear()
        image = self.pyglet.image.ImageData(width, height, "RGB", picture.tobytes(), pitch=-width * 3)
        texture = image.get_texture()
        texture.width, texture.height = width * SCALE, height * SCALE
        texture.blit(0, STRIP)
        self._text()

    def run(self, seconds: float | None = None) -> str:
        """Show the film until the window is closed. Says why it ended."""
        end = time.monotonic() + seconds if seconds else None
        looked = 0.0
        try:
            while self.open and not (end and time.monotonic() > end):
                if time.monotonic() - looked > 0.5:
                    self.show.read_on()
                    looked = time.monotonic()
                    if self.projector.frame == self.show.frames and self.show.replaced:
                        return "the next one"
                moving = self.projector.next_picture()
                self.draw()
                heard = moving and self.projector.speed == 1 and not self.quiet
                self.speaker.frame(self.session.sound() if heard else None)
                if self.window is not None:
                    self.window.flip()
        finally:
            self.speaker.close()
            if self.window is not None:
                self.window.close()
        return "closed"


def console_for(name: str):
    """One like his, with the same cartridge in it."""
    from run import GAMES
    os.environ["BILLY_HEADLESS"] = "1"
    session = GAMES[name]().system.connect()
    session.wait_until_live()
    return session


def find(game: str, best: bool, wait: float) -> tuple[watching.Show, bool] | None:
    """The film to show, and whether he is still at it."""
    until, said = time.monotonic() + wait, False
    while not best:
        if playing := watching.on_air(game):
            return playing[0], True
        if time.monotonic() > until:
            break
        if not said:
            print("Waiting for Billy to start playing…")
            said = True
        time.sleep(0.3)
    there = watching.in_the_can(game, best)
    return (there[0], False) if there else None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Open a window on the game Billy is playing.")
    p.add_argument("game", nargs="?", help="which game, if he is playing several (default: the last to give a sign of life)")
    p.add_argument("--best", action="store_true", help="show his best playthrough so far, from the beginning")
    p.add_argument("--wait", type=float, default=5.0, help="seconds to wait for him to start (default 5)")
    args = p.parse_args(argv)
    if (found := find(args.game or "*", args.best, args.wait)) is None:
        print("Billy isn't playing" + (f" {args.game}" if args.game else "") + " right now, and there is nothing to show "
              f"yet. Start him with:  python run.py --game {args.game or 'psii'}")
        return 1
    show, still_at_it = found
    game = show.path.name.split(".")[0]
    print(f"Watching {game}{'' if still_at_it else ': the best he has done' if args.best else ': the last he has played'}. "
          "Space changes the speed, the arrow keys go from goal to goal, n goes to where he is now, m turns the sound off, "
          "and esc closes the window. He keeps playing.")
    session = console_for(game)
    while Window(show, session, still_at_it).run() == "the next one" and (found := find(game, False, args.wait)):
        show, still_at_it = found[0], False                  # from its beginning: that is where this one left off
    return 0


if __name__ == "__main__":
    sys.exit(main())
