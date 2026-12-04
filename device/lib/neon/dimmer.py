"""The backlight by the clock (the user, 2026-12-02: the Presto is on the bedside table).

Full brightness during `bright_hours` (06:00-19:00); outside them, `night_backlight`
(0.3). Before the clock has synced the time is unknown, so it stays dim: better a dim
screen at noon for a minute than a bright one at 3 AM. Pure, tested on CPython.
"""

# night_backlight was 0.02, almost black, and flickered (the user, 2026-12-03: half instead).
# Half power (0.5) then looked no dimmer than full: the eye reads brightness roughly
# logarithmically. 0.3 since 2026-12-04 (the user's pick).

DAY = 1.0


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


def backlight(window, minute, night_level):
    """The backlight for this minute; None (the time unknown): night_level."""
    if minute is not None and bright(window, minute):
        return DAY
    return night_level
