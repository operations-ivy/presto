"""The kid lock: on the bedside table, taps do nothing until a grown-up unlocks it.

Pure logic, tested on CPython. A padlock sits in the top-right corner of every screen:
red and shut while locked, green and open while unlocked (the user, 2026-12-02). Locked,
the screen stays on Home and every touch is ignored except the unlock: a tap in each
corner, clockwise from the top left, all four within UNLOCK_MS. A tap anywhere else, or
too slow, starts over. Unlocked, a tap on the padlock locks it at once, and it locks
itself after `kid_lock_seconds` with no touch. A new critical alert still opens ALERTS
by itself.
"""

from neon.nav import ticks_diff

CORNER = 48  # px (of 240): the square in each corner that counts
UNLOCK_MS = 3000  # all four corners within this
ORDER = ("tl", "tr", "br", "bl")  # clockwise from the top left

# The padlock, 7x9 px: the shackle on top, the body with its keyhole below.
LOCKED = (  # the shackle shut, both legs in the body
    "..###..",
    ".#...#.",
    ".#...#.",
    ".#...#.",
    "#######",
    "###.###",
    "###.###",
    "#######",
    "#######",
)
UNLOCKED = (  # the shackle open: its right leg lifted out of the body
    "..###..",
    ".#...#.",
    ".#...#.",
    ".#.....",
    "#######",
    "###.###",
    "###.###",
    "#######",
    "#######",
)
PADLOCK_AT = (240 - 12, 4)  # top-right, clear of the clock and the up arrow
TAP_BOX = (240 - 30, 0, 30, 26)  # x, y, w, h: a fingertip's room around the padlock


def corner(x, y, size=240):
    """Which corner square a tap is in: 'tl', 'tr', 'br', 'bl' or None."""
    left, right = x < CORNER, x >= size - CORNER
    top, bottom = y < CORNER, y >= size - CORNER
    if top and left:
        return "tl"
    if top and right:
        return "tr"
    if bottom and right:
        return "br"
    if bottom and left:
        return "bl"
    return None


class KidLock:
    """locked: taps go to tap() only. progress: corners hit so far, since started.
    last_touch: the relock timer. Off (enabled False), it never locks."""

    def __init__(self, enabled, relock_seconds=60, now_ms=0):
        self.enabled = bool(enabled)
        self.relock_ms = max(5, int(relock_seconds)) * 1000
        self.locked = self.enabled  # a restart comes up locked
        self.progress = 0  # corners hit so far, in ORDER
        self.started = 0  # when the first corner was hit
        self.last_touch = now_ms

    def tap(self, x, y, now_ms):
        """A tap while locked: True when it finishes the unlock."""
        if not self.locked:
            return False
        self._lapse(now_ms)
        c = corner(x, y)
        if c == ORDER[self.progress]:
            if self.progress == 0:
                self.started = now_ms
            self.progress += 1
        else:
            self.progress = 0
            if c == ORDER[0]:  # a wrong tap on the top left begins a fresh try
                self.started, self.progress = now_ms, 1
        if self.progress == len(ORDER):
            self.locked, self.progress = False, 0
            self.last_touch = now_ms
            return True
        return False

    def lock(self):
        """A tap on the padlock: locked now, not after the timer. True when that changed it."""
        if not self.enabled or self.locked:
            return False
        self.locked, self.progress = True, 0
        return True

    def touched(self, now_ms):
        """Any touch while unlocked: the relock timer starts again."""
        self.last_touch = now_ms

    def step(self, now_ms):
        """True when it has just locked itself (no touch for relock_ms)."""
        if self.enabled and not self.locked and ticks_diff(now_ms, self.last_touch) > self.relock_ms:
            self.locked, self.progress = True, 0
            return True
        self._lapse(now_ms)
        return False

    def _lapse(self, now_ms):
        """Too slow: the unlock starts over."""
        if self.progress and ticks_diff(now_ms, self.started) > UNLOCK_MS:
            self.progress = 0

    def hit(self, x, y):
        """A tap on the padlock (unlocked, it locks)."""
        bx, by, bw, bh = TAP_BOX
        return self.enabled and bx <= x < bx + bw and by <= y < by + bh

    def draw(self, d, pens):
        """The padlock, always while the kid lock is on: red and shut, or green and open."""
        if not self.enabled:
            return
        d.set_pen(pens.red if self.locked else pens.phosphor)
        x0, y0 = PADLOCK_AT
        for dy, row in enumerate(LOCKED if self.locked else UNLOCKED):
            for dx, ch in enumerate(row):
                if ch == "#":
                    d.pixel(x0 + dx, y0 + dy)
