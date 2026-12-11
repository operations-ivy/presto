"""The backlight (the user, 2026-12-02: the Presto is on the bedside table).

Full brightness during `bright_hours` (06:00-19:00) while the room is lit. Otherwise
`night_backlight` while the kid lock is shut, and at least `awake_backlight` while it's
unlocked (the user, 2026-12-11: unlocked at 1 AM it must be readable, at least 0.4;
locked again, dim). The room counts as dark once the light sensor has read
`dark_lux` or less for HOLD_MS, and as lit again once it has read `light_lux` or more
for as long, so a December evening dims before 19:00 and a lamp flicked on and off
doesn't make it pulse. Before the clock has synced the time is unknown, so it stays
dim: better a dim screen at noon for a minute than a bright one at 3 AM. Pure, tested
on CPython.
"""

# night_backlight was 0.02 (flickered), then 0.3 (2026-12-04), still too bright at
# 1 AM; 0.02 again since 2026-12-11 (the user: the flicker doesn't matter).

DAY = 1.0
HOLD_MS = 5 * 60 * 1000  # the room this dark (or this lit) for five minutes switches it

try:  # MicroPython's wrapping ticks; plain arithmetic for the laptop's tests
    from time import ticks_diff as _ticks_diff
except ImportError:

    def _ticks_diff(a, b):
        return a - b


def parse_hours(text):
    """'06:00-19:00' -> (360, 1140), minutes after midnight. A window may wrap midnight."""
    start, end = (part.strip() for part in str(text).split("-"))
    return _minutes(start), _minutes(end)


def _minutes(hhmm):
    h, m = hhmm.split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(hhmm)
    return h * 60 + m


def bright(window, minute):
    """True when minute (after midnight) is inside the window, start included, end not."""
    start, end = window
    if start <= end:
        return start <= minute < end
    return minute >= start or minute < end


class Room:
    """Whether the room is dark, from the light sensor, with hysteresis: it flips only
    after HOLD_MS of readings on the other side. No reading (None): it stays as it is."""

    def __init__(self, dark_lux=1, light_lux=3, hold_ms=HOLD_MS):
        self.dark_lux, self.light_lux, self.hold_ms = dark_lux, light_lux, hold_ms
        self.dark = False
        self._since = None  # when the readings first crossed to the other side

    def update(self, lux, now_ms):
        if lux is not None:
            crossing = lux >= self.light_lux if self.dark else lux <= self.dark_lux
            if not crossing:
                self._since = None
            elif self._since is None:
                self._since = now_ms
            elif _ticks_diff(now_ms, self._since) >= self.hold_ms:
                self.dark, self._since = not self.dark, None
        return self.dark


def backlight(window, minute, night_level, dark=False, unlocked=False, awake_level=0.4):
    """The backlight for this minute; None (the time unknown) counts as night."""
    if minute is not None and bright(window, minute) and not dark:
        return DAY
    if unlocked:
        return max(awake_level, night_level)
    return night_level
