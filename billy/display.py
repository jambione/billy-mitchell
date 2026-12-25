"""The clock of the display: when it takes the next picture.

A window hands over a picture, and the display shows whatever it was given last, sixty times a second. If that happens
around the very moment it looks, now and then one picture is there for twice as long and the next one not at all, and that
is what a jerky game looks like. So hand them over midway between two such moments. (To wait for the display is what
"vsync" is for. With OpenGL on a Mac that can't be relied on.)
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import CFUNCTYPE, POINTER, Structure, byref, c_double, c_int32, c_int64, c_uint32, c_uint64, c_void_p
from math import floor

FRAMEWORK = "/System/Library/Frameworks/CoreVideo.framework/CoreVideo"


class _Time(Structure):
    """CoreVideo's CVTimeStamp, as far as it matters."""
    _fields_ = [("version", c_uint32), ("scale", c_int32), ("video", c_int64), ("host", c_uint64), ("rate", c_double),
                ("period", c_int64)]


class _Base(Structure):
    _fields_ = [("times", c_uint32), ("over", c_uint32)]


_CALLED = CFUNCTYPE(c_int32, c_void_p, POINTER(_Time), POINTER(_Time), c_uint64, POINTER(c_uint64), c_void_p)


class Display:
    """The times are those of `time.perf_counter`. If there is no clock to go by any moment is as good as another."""

    def __init__(self) -> None:
        self.period = 0.0                                   # seconds from one picture to the next
        self.at = 0.0                                       # when it took one, or is going to
        self._link = c_void_p()
        self._called = _CALLED(self._tick)                  # has to live as long as the link
        if sys.platform == "darwin":
            self._open()

    def __bool__(self) -> bool:
        return bool(self._link)

    def _open(self) -> None:
        try:
            base = _Base()
            ctypes.CDLL(None).mach_timebase_info(byref(base))
            self._unit = base.times / base.over / 1e9
            self._video = video = ctypes.CDLL(FRAMEWORK)
            video.CVDisplayLinkSetOutputCallback.argtypes = c_void_p, _CALLED, c_void_p
            for call in video.CVDisplayLinkStart, video.CVDisplayLinkStop, video.CVDisplayLinkRelease:
                call.argtypes = c_void_p,
            if video.CVDisplayLinkCreateWithActiveCGDisplays(byref(self._link)) == 0 and self._link:
                video.CVDisplayLinkSetOutputCallback(self._link, self._called, None)
                video.CVDisplayLinkStart(self._link)
        except (OSError, AttributeError) as e:              # a Mac without it, some day
            print(f"[display] no clock: {e}")

    def _tick(self, link, now, out, flags, flags_out, context) -> int:
        time = out.contents
        self.period, self.at = time.period / time.scale if time.scale else 0.0, time.host * self._unit
        return 0

    def next(self, due: float, lasts: float) -> tuple[float, float]:
        """After a picture that was `due` then, and `lasts` so long: when the next one is due, and when to hand it over."""
        due += lasts
        if not self.period:
            return due, due
        midway = self.at + (floor((due - self.at) / self.period) + 0.5) * self.period
        whole = round(lasts / self.period) * self.period     # so long it will really be there, if that is close enough
        return midway if abs(whole - lasts) < 0.01 * lasts else due, midway

    def close(self) -> None:
        if self._link:
            self._video.CVDisplayLinkStop(self._link)
            self._video.CVDisplayLinkRelease(self._link)
            self._link = c_void_p()
