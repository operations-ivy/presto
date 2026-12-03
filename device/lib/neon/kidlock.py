"""The kid lock: on the bedside table, taps do nothing until a grown-up unlocks it.

Pure logic, tested on CPython. While locked the screen stays on Home (a small padlock in
the top-right corner) and every touch is ignored except the unlock: a tap in each corner,
clockwise from the top left, all four within UNLOCK_MS (the user, 2026-12-02). A tap
anywhere else, or too slow, starts over. Unlocked, it locks itself again after
`kid_lock_seconds` with no touch, or at once from Home's LOCK button (beside LED). A new
critical alert still opens ALERTS by itself.
"""

from neon.nav import ticks_diff

CORNER = 48  # px (of 240): the square in each corner that counts
UNLOCK_MS = 3000  # all four corners within this
ORDER = ("tl", "tr", "br", "bl")  # clockwise from the top left

# The padlock, 7x8 px: shackle on top, body below.
PADLOCK = (
    "..###..",
    ".#...#.",
    ".#...#.",
    "#######",
    "###.###",
    "###.###",
    "#######",
    "#######",
)
PADLOCK_AT = (240 - 12, 5)  # top-right, clear of the clock and the up arrow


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
        if self.progress and ticks_diff(now_ms, self.started) > UNLOCK_MS:
            self.progress = 0  # too slow: start over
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
        """Home's LOCK button: locked now, not after the timer. True when that changed it."""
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
        if self.progress and ticks_diff(now_ms, self.started) > UNLOCK_MS:
            self.progress = 0
        return False

    def draw(self, d, pens):
        """The padlock while locked: faint, amber once an unlock has begun."""
        if not self.locked:
            return
        d.set_pen(pens.amber if self.progress else pens.faint)
        x0, y0 = PADLOCK_AT
        for dy, row in enumerate(PADLOCK):
            for dx, ch in enumerate(row):
                if ch == "#":
                    d.pixel(x0 + dx, y0 + dy)
