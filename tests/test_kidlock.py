"""The kid lock (kidlock.py): the padlock hold, the relock, the padlock."""

from neon import kidlock

PAD = (kidlock.PADLOCK_AT[0] + 3, kidlock.PADLOCK_AT[1] + 4)  # on the padlock
MIDDLE = (120, 120)


def held(lock, ms, start=PAD, now=PAD):
    return lock.hold(*start, *now, ms)


def test_starts_locked():
    assert kidlock.KidLock(True).locked
    assert not kidlock.KidLock(False).locked


def test_five_second_hold_on_the_padlock():
    lock = kidlock.KidLock(True)
    assert not held(lock, 0)
    assert not held(lock, 2500)
    assert lock.held == 0.5
    assert not held(lock, kidlock.HOLD_MS - 1)
    assert held(lock, kidlock.HOLD_MS)
    assert lock.held == 1.0


def test_hold_elsewhere_does_nothing():
    lock = kidlock.KidLock(True)
    assert not held(lock, 10_000, start=MIDDLE, now=MIDDLE)
    assert lock.held == 0.0
    assert not held(lock, 10_000, start=(5, 5), now=(5, 5))  # the old corner unlock: gone


def test_sliding_off_the_padlock_cancels():
    lock = kidlock.KidLock(True)
    held(lock, 3000)
    assert not held(lock, 6000, now=MIDDLE)
    assert lock.held == 0.0
    assert not held(lock, 6000, start=MIDDLE)  # a slide onto it doesn't count either


def test_release_empties_the_bar():
    lock = kidlock.KidLock(True)
    held(lock, 4000)
    assert lock.bar() > 0
    lock.release()
    assert lock.held == 0.0 and lock.bar() == 0


def test_unlock_and_lock():
    lock = kidlock.KidLock(True)
    assert lock.unlock(1000) and not lock.locked
    assert lock.last_touch == 1000
    assert not lock.unlock(2000)  # already unlocked
    assert lock.lock() and lock.locked
    assert not lock.lock()  # already locked
    assert not kidlock.KidLock(False).lock()  # off: never locks


def test_relocks_after_no_touch():
    lock = kidlock.KidLock(True, relock_seconds=60)
    lock.unlock(1600)
    assert not lock.step(1600 + 59_000)
    lock.touched(1600 + 59_000)
    assert not lock.step(1600 + 100_000)
    assert lock.step(1600 + 120_000)
    assert lock.locked
    assert not lock.step(1600 + 130_000)  # once


def test_off_never_locks_and_has_no_padlock():
    lock = kidlock.KidLock(False, relock_seconds=5)
    assert not lock.step(10**6)
    assert not lock.hit(*PAD)
    assert not held(lock, 10_000)


def test_tap_box():
    lock = kidlock.KidLock(True)
    assert lock.hit(*PAD)
    assert not lock.hit(120, 5)  # the up arrow's band stays the up arrow's
    assert not lock.hit(*MIDDLE)
    bx, by, bw, bh = kidlock.TAP_BOX
    assert bx + bw <= 240 and by + bh <= 240


class FakeDisplay:
    """Records what's drawn: (pen, x, y, w, h); a pixel is 1x1, text a box 6*scale px a letter."""

    def __init__(self):
        self.pen, self.drawn, self.words = None, [], []

    def set_pen(self, pen):
        self.pen = pen

    def pixel(self, x, y):
        self.drawn.append((self.pen, x, y, 1, 1))

    def rectangle(self, x, y, w, h):
        self.drawn.append((self.pen, x, y, w, h))

    def measure_text(self, s, scale):
        return 6 * scale * len(s)

    def text(self, s, x, y, wrap, scale):
        self.words.append((self.pen, s))
        self.drawn.append((self.pen, x, y, self.measure_text(s, scale), 8 * scale))


class Pens:
    red, phosphor, night, line = "red", "phosphor", "night", "line"


def _drawn(lock, now_ms=0):
    d = FakeDisplay()
    lock.draw(d, Pens, now_ms)
    return d


def _on_screen(d):
    return all(0 <= x and x + w <= 240 and 0 <= y and y + h <= 240 for _, x, y, w, h in d.drawn)


def _under_the_thumb(d):
    """Anything drawn in the padlock's corner (the tap box), but the padlock itself."""
    bx, by, bw, bh = kidlock.TAP_BOX
    under = []
    for pen, x, y, w, h in d.drawn:
        padlock_pixel = w == h == 1
        overlaps = x < bx + bw and bx < x + w and y < by + bh and by < y + h
        if overlaps and not padlock_pixel:
            under.append((pen, x, y, w, h))
    return under


def test_padlock_red_and_shut_then_green_and_open():
    lock = kidlock.KidLock(True)
    shut = _drawn(lock).drawn
    assert {r[0] for r in shut} == {"red"}
    lock.unlock(0)
    opened = _drawn(lock, now_ms=10_000).drawn  # the card's time is up: only the padlock
    assert {r[0] for r in opened} == {"phosphor"}
    assert {r[1:3] for r in opened} != {r[1:3] for r in shut}  # it looks open


def test_holding_shows_the_card_in_the_middle_and_the_bar_grows():
    lock = kidlock.KidLock(True)
    held(lock, 2500)
    half = _drawn(lock)
    assert ("red", "HOLD TO UNLOCK") in half.words
    assert _on_screen(half) and not _under_the_thumb(half)
    bx, by, bw, bh = kidlock.BAR
    assert ("phosphor", bx, by, bw // 2, bh) in half.drawn  # half full, in the colour it's heading to
    held(lock, 5000)
    assert ("phosphor", bx, by, bw, bh) in _drawn(lock).drawn


def test_the_card_says_which_way_it_went_then_goes():
    lock = kidlock.KidLock(True)
    assert lock.unlock(1000)
    lock.release()
    up = _drawn(lock, now_ms=1000 + kidlock.FLASH_MS - 1)
    assert ("phosphor", "UNLOCKED") in up.words
    assert _on_screen(up) and not _under_the_thumb(up)
    assert not lock.flash_over(1000 + kidlock.FLASH_MS - 1)
    assert lock.flash_over(1000 + kidlock.FLASH_MS)  # once: the screen redraws without it
    assert not lock.flash_over(1000 + kidlock.FLASH_MS + 1)
    assert not _drawn(lock, now_ms=1000 + kidlock.FLASH_MS).words
    assert lock.lock(5000)
    assert ("red", "LOCKED") in _drawn(lock, now_ms=5000).words


def test_locking_itself_says_nothing():
    lock = kidlock.KidLock(True, relock_seconds=60)
    lock.unlock(0)
    lock.flash_over(kidlock.FLASH_MS)
    assert lock.step(61_000)  # nobody's there to see it
    assert not _drawn(lock, now_ms=61_000).words


def test_shackle_shut_and_open():
    right_leg = 5
    assert kidlock.LOCKED[3][right_leg] == "#"  # shut: the right leg reaches the body
    assert kidlock.UNLOCKED[3][right_leg] == "."  # open: lifted out
    assert len(kidlock.LOCKED) == len(kidlock.UNLOCKED)


def test_awake_only_when_unlocked_by_hand():
    lock = kidlock.KidLock(True)
    assert lock.awake is False
    lock.locked = False
    assert lock.awake is True
    assert kidlock.KidLock(False).awake is False  # off: never locked, never "awake"
