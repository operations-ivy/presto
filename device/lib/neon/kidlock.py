"""The kid lock: on the bedside table, taps do nothing until a grown-up unlocks it.

Pure logic, tested on CPython. A padlock sits in the top-right corner of every screen:
red and shut while locked, green and open while unlocked (the user, 2026-12-02). Hold a
finger on it for HOLD_MS to lock or unlock (the user, 2026-12-03: the corner unlock was
too fiddly). The thumb on the padlock hides the corner, so while it holds, a card
in the middle shows a big padlock and a bar filling toward the switch; when it
switches, the card says LOCKED or UNLOCKED for FLASH_MS (the user, 2026-12-04).
Locked, the screen stays on Home (or the idle slideshow) and
every other touch is ignored. Unlocked, it locks itself after `kid_lock_seconds` with no
touch. A new critical alert still opens ALERTS by itself.
"""

from neon.fx import text_w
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
CARD = (20, 56, 200, 140)  # x, y, w, h: the middle card, clear of the thumb in the corner
FRAME = ((20, 56, 200, 2), (20, 194, 200, 2), (20, 56, 2, 140), (218, 56, 2, 140))  # CARD's edges
BIG = 5  # the card's padlock: each of its pixels this many px square
BIG_AT = (CARD[0] + (CARD[2] - len(LOCKED[0]) * BIG) // 2, CARD[1] + 14)  # centred, near the top
WORDS_Y = BIG_AT[1] + len(LOCKED) * BIG + 10  # the card's words, under its padlock
BAR = (40, 172, 160, 8)  # x, y, w, h: the hold bar, along the card's foot
BAR_STEPS = 20  # the bar grows in 20 steps (a redraw each), not a pixel at a time
FLASH_MS = 1500  # LOCKED / UNLOCKED stays up this long after the switch


class KidLock:
    """locked: touches do nothing but the padlock hold. held: how far into the hold
    (0..1), for the bar. last_touch: the relock timer. Off (enabled False), it never locks."""

    def __init__(self, enabled, relock_seconds=60, now_ms=0):
        self.enabled = bool(enabled)
        self.relock_ms = max(5, int(relock_seconds)) * 1000
        self.locked = self.enabled  # a restart comes up locked
        self.held = 0.0
        self.last_touch = now_ms
        self.flash_at = None  # when it last switched by hand: the card says so for FLASH_MS

    @property
    def awake(self):
        """Unlocked by hand (a lock that's off never counts): the backlight stays readable."""
        return self.enabled and not self.locked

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

    def lock(self, now_ms=None):
        """Locked now, not after the timer (by hand: the card says LOCKED from now_ms).
        True when that changed it."""
        if not self.enabled or self.locked:
            return False
        self.locked, self.flash_at = True, now_ms
        return True

    def unlock(self, now_ms):
        """Unlocked; the relock timer starts now. True when that changed it."""
        if not self.locked:
            return False
        self.locked, self.last_touch, self.flash_at = False, now_ms, now_ms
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

    def flashing(self, now_ms):
        """The LOCKED / UNLOCKED card is up."""
        return self.flash_at is not None and ticks_diff(now_ms, self.flash_at) < FLASH_MS

    def flash_over(self, now_ms):
        """True once, when the card's time is up: the screen redraws without it."""
        if self.flash_at is None or self.flashing(now_ms):
            return False
        self.flash_at = None
        return True

    def hit(self, x, y):
        """On the padlock (a fingertip's room around it)."""
        bx, by, bw, bh = TAP_BOX
        return self.enabled and bx <= x < bx + bw and by <= y < by + bh

    def draw(self, d, pens, now_ms=0):
        """The padlock, always while the kid lock is on: red and shut, or green and open.
        In the middle, while a finger holds it, the card with a big padlock and the bar;
        after a switch by hand, the card saying which way it went."""
        if not self.enabled:
            return
        d.set_pen(pens.red if self.locked else pens.phosphor)
        _padlock(d, PADLOCK_AT, self.locked, 1)
        if self.held:
            self._card(d, pens, "HOLD TO " + ("UNLOCK" if self.locked else "LOCK"), 2)
            bx, by, bw, bh = BAR
            d.set_pen(pens.line)
            d.rectangle(bx, by, bw, bh)
            d.set_pen(pens.phosphor if self.locked else pens.red)  # the colour it's heading to
            d.rectangle(bx, by, bw * self.bar() // BAR_STEPS, bh)
        elif self.flashing(now_ms):
            self._card(d, pens, "LOCKED" if self.locked else "UNLOCKED", 3)

    def _card(self, d, pens, words, scale):
        x, _, w, _ = CARD
        d.set_pen(pens.night)
        d.rectangle(*CARD)
        d.set_pen(pens.red if self.locked else pens.phosphor)  # the frame, padlock and words
        for edge in FRAME:
            d.rectangle(*edge)
        _padlock(d, BIG_AT, self.locked, BIG)
        d.text(words, x + (w - text_w(d, words, scale)) // 2, WORDS_Y, 240, scale)

    def bar(self):
        """How far the hold bar has grown, in BAR_STEPS: redraw only when it changes."""
        return int(self.held * BAR_STEPS)


def _padlock(d, at, locked, px):
    """The padlock at `at` in the pen that's set, each of its pixels px square (1: the
    corner one, drawn with pixel(), the cheaper call)."""
    x0, y0 = at
    for dy, row in enumerate(LOCKED if locked else UNLOCKED):
        for dx, ch in enumerate(row):
            if ch == "#":
                if px == 1:
                    d.pixel(x0 + dx, y0 + dy)
                else:
                    d.rectangle(x0 + dx * px, y0 + dy * px, px, px)
