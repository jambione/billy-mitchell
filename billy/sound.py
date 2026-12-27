"""The console's own sound, and its speed, for whoever watches or plays in a window.

Every frame comes with its own few hundred samples. `Speaker.frame` passes them on to the speakers through a short
queue and comes back when it is time to show the frame. The picture sets the pace, because the eye sees every hitch.
The sound follows: it is played so little faster or slower that nobody can hear it, but the queue never runs dry or
fills up.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
import time
from collections import deque
from typing import NamedTuple

import numpy as np

FPS = 60
LAG = 0.06                     # seconds of sound in the queue: rides out a late frame, too short to notice
BEHIND = 0.25                  # with this much waiting the sound is behind the picture: leave some out
LEAN = 0.02                    # how much faster or slower than normal it may be played to keep the queue at LAG


def loudness() -> float:
    """BILLY_SOUND: 0 for no sound at all, up to 1 for loud."""
    try:
        return min(1.0, max(0.0, float(os.environ.get("BILLY_SOUND", "0.6"))))
    except ValueError:
        return 0.6


class Sound(NamedTuple):
    """What one frame sounds like."""
    samples: np.ndarray        # one row for each: left, right
    rate: float                # how many of them make a second


class OpenAL:
    """The sound device. OpenAL comes with macOS, and is one package away elsewhere. Loaded without pyglet, which
    would turn a player without a window into an app with an icon in the Dock."""

    PITCH, GAIN, STATE, STOPPED, PLAYING = 0x1003, 0x100A, 0x1010, 0x1014, 0x1012
    PROCESSED, SEC_OFFSET, STEREO16 = 0x1016, 0x1024, 0x1103

    def __init__(self) -> None:
        self._al = al = self._load()
        self._device = al.alcOpenDevice(None)
        if not self._device:
            raise OSError("no sound device")
        self._context = al.alcCreateContext(self._device, None)
        al.alcMakeContextCurrent(self._context)
        self._source = ctypes.c_uint()
        al.alGenSources(1, ctypes.byref(self._source))
        al.alSourcef(self._source, self.GAIN, loudness())
        self._queued: deque[float] = deque()                # how long each buffer in the queue lasts
        self._spare: list[int] = []
        self._buffers: list[int] = []

    @staticmethod
    def _load() -> ctypes.CDLL:
        name = ("/System/Library/Frameworks/OpenAL.framework/OpenAL" if sys.platform == "darwin"
                else ctypes.util.find_library("openal") or ctypes.util.find_library("OpenAL32"))
        if not name:
            raise OSError("OpenAL isn't installed")
        al = ctypes.CDLL(name)
        for call in ("alcOpenDevice", "alcCreateContext"):
            getattr(al, call).restype = ctypes.c_void_p
        for call, takes in {
                "alcOpenDevice": [ctypes.c_char_p], "alcCreateContext": [ctypes.c_void_p, ctypes.c_void_p],
                "alcMakeContextCurrent": [ctypes.c_void_p], "alcDestroyContext": [ctypes.c_void_p],
                "alcCloseDevice": [ctypes.c_void_p],
                "alSourcef": [ctypes.c_uint, ctypes.c_int, ctypes.c_float],
                "alGetSourcef": [ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_float)],
                "alGetSourcei": [ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_int)],
                "alBufferData": [ctypes.c_uint, ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]}.items():
            getattr(al, call).argtypes = takes
        return al

    def _get(self, what: int) -> int:
        value = ctypes.c_int()
        self._al.alGetSourcei(self._source, what, ctypes.byref(value))
        return value.value

    def _take_back(self) -> None:
        """The buffers that have been heard can be used again."""
        for _ in range(self._get(self.PROCESSED)):
            name = ctypes.c_uint()
            self._al.alSourceUnqueueBuffers(self._source, 1, ctypes.byref(name))
            self._spare.append(name.value)
            self._queued.popleft()

    def queue(self, samples: np.ndarray, rate: float) -> None:
        self._take_back()
        if self._get(self.STATE) == self.STOPPED:           # it ran dry: from the start again, or whatever is
            self._al.alSourceRewind(self._source)           # queued now would count as heard already
        name = ctypes.c_uint(self._spare.pop() if self._spare else 0)
        if not name.value:
            self._al.alGenBuffers(1, ctypes.byref(name))
            self._buffers.append(name.value)
        data = np.ascontiguousarray(samples, np.int16).tobytes()
        self._al.alBufferData(name, self.STEREO16, data, len(data), round(rate))
        self._al.alSourceQueueBuffers(self._source, 1, ctypes.byref(name))
        self._queued.append(len(samples) / rate)

    def waiting(self) -> float:
        """Seconds of sound still to be heard."""
        self._take_back()
        heard = ctypes.c_float()
        self._al.alGetSourcef(self._source, self.SEC_OFFSET, ctypes.byref(heard))
        return max(0.0, sum(self._queued) - heard.value)

    def lean(self, speed: float) -> None:
        self._al.alSourcef(self._source, self.PITCH, speed)

    def playing(self) -> bool:
        return self._get(self.STATE) == self.PLAYING

    def start(self) -> None:
        self._al.alSourcePlay(self._source)

    def close(self) -> None:
        self._al.alSourceStop(self._source)
        self._al.alDeleteSources(1, ctypes.byref(self._source))
        for name in self._buffers:
            self._al.alDeleteBuffers(1, ctypes.byref(ctypes.c_uint(name)))
        self._al.alcMakeContextCurrent(None)
        self._al.alcDestroyContext(self._context)
        self._al.alcCloseDevice(self._device)


class Speaker:
    """Lets one frame after the other be heard, at the speed they were made for. Without a sound device, or with
    the sound off, it still keeps the time. For an even picture draw the frame first, call this, and then show it."""

    def __init__(self, device=None, display=None) -> None:
        self.on = loudness() > 0
        self.display = display                              # a `display.Display` to keep in step with
        self._open, self._device = device or OpenAL, None
        self._due = 0.0
        self._level = LAG                                   # how much is waiting, on average

    def toggle(self) -> None:
        self.on = not self.on

    def frame(self, sound: Sound | None = None) -> None:
        """Let this frame be heard, and come back when it is time to show it."""
        if self.on and sound is not None and self._play(sound):
            self._level += 0.05 * (self._device.waiting() - self._level)
            self._device.lean(1 + LEAN * min(1.0, max(-1.0, self._level / LAG - 1)))
        lasts = 1 / FPS
        due = max(self._due, time.perf_counter() - 2 * lasts)                # late is late: don't rush to catch up
        self._due, then = self.display.next(due, lasts) if self.display else (due + lasts,) * 2
        while (left := then - time.perf_counter()) > 0:
            time.sleep(left / 2 if left > 0.001 else 0)      # one long sleep would end milliseconds late

    def _play(self, sound: Sound) -> bool:
        try:
            if self._device is None:
                self._device = self._open()
            if self._device.waiting() <= BEHIND:
                self._device.queue(*sound)
            if not self._device.playing() and self._device.waiting() >= LAG:
                self._device.start()                         # at the beginning, and after a gap
                self._level = self._device.waiting()
            return self._device.playing()
        except Exception as e:                               # the game matters more than its sound
            print(f"[sound] off: {type(e).__name__}: {e}")
            self.on = False
            return False

    def close(self) -> None:
        if self._device is not None:
            self._device.close()
            self._device = None
        if self.display is not None:
            self.display.close()
