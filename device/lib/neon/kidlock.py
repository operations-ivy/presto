"""The kid lock: on the bedside table, taps do nothing until a grown-up unlocks it.

Pure logic, tested on CPython. A padlock sits in the top-right corner of every screen:
red and shut while locked, green and open while unlocked (the user, 2026-12-02). Hold a
finger on it for HOLD_MS to lock or unlock; a bar under it fills while you hold (the
user, 2026-12-03: the corner unlock was too fiddly). Locked, the screen stays on Home and
every other touch is ignored. Unlocked, it locks itself after `kid_lock_seconds` with no
touch. A new critical alert still opens ALERTS by itself.
"""

from neon.nav import ticks_diff

HOLD_MS = 5000  # a finger on the padlock this long locks or unlocks it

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
TAP_BOX = (240 - 40, 0, 40, 36)  # x, y, w, h: a fingertip's room around the padlock
BAR = (240 - 20, PADLOCK_AT[1] + len(LOCKED) + 3, 16)  # x, y, w: the hold bar, under the padlock


class KidLock:
    """locked: touches do nothing but the padlock hold. held: how far into the hold
    (0..1), for the bar. last_touch: the relock timer. Off (enabled False), it never locks."""

    def __init__(self, enabled, relock_seconds=60, now_ms=0):
        self.enabled = bool(enabled)
        self.relock_ms = max(5, int(relock_seconds)) * 1000
        self.locked = self.enabled  # a restart comes up locked
        self.held = 0.0
        self.last_touch = now_ms

    def hold(self, x0, y0, x, y, held_ms):
        """A finger down at (x0, y0), now at (x, y), for held_ms. True when this hold
        reaches HOLD_MS on the padlock: the caller toggles, once per press."""
        if not (self.hit(x0, y0) and self.hit(x, y)):
            self.held = 0.0
            return False
        self.held = min(1.0, held_ms / HOLD_MS)
        return held_ms >= HOLD_MS

    def release(self):
        """The finger lifted: the bar empties."""
        self.held = 0.0

    def lock(self):
        """Locked now, not after the timer. True when that changed it."""
        if not self.enabled or self.locked:
            return False
        self.locked = True
        return True

    def unlock(self, now_ms):
        """Unlocked; the relock timer starts now. True when that changed it."""
        if not self.locked:
            return False
        self.locked, self.last_touch = False, now_ms
        return True

    def touched(self, now_ms):
        """Any touch while unlocked: the relock timer starts again."""
        self.last_touch = now_ms

    def step(self, now_ms):
        """True when it has just locked itself (no touch for relock_ms)."""
        if self.enabled and not self.locked and ticks_diff(now_ms, self.last_touch) > self.relock_ms:
            self.locked = True
            return True
        return False

    def hit(self, x, y):
        """On the padlock (a fingertip's room around it)."""
        bx, by, bw, bh = TAP_BOX
        return self.enabled and bx <= x < bx + bw and by <= y < by + bh

    def draw(self, d, pens):
        """The padlock, always while the kid lock is on: red and shut, or green and open;
        under it, while a finger holds it, the bar filling toward the switch."""
        if not self.enabled:
            return
        d.set_pen(pens.red if self.locked else pens.phosphor)
        x0, y0 = PADLOCK_AT
        for dy, row in enumerate(LOCKED if self.locked else UNLOCKED):
            for dx, ch in enumerate(row):
                if ch == "#":
                    d.pixel(x0 + dx, y0 + dy)
        bx, by, _ = BAR
        for dx in range(self.bar()):
            d.pixel(bx + dx, by)
            d.pixel(bx + dx, by + 1)

    def bar(self):
        """The hold bar's width in px: redraw only when it changes."""
        return int(self.held * BAR[2])
