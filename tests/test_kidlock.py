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
    def __init__(self):
        self.pen, self.pixels = None, []

    def set_pen(self, pen):
        self.pen = pen

    def pixel(self, x, y):
        self.pixels.append((self.pen, x, y))


class Pens:
    red, phosphor = "red", "phosphor"


def _drawn(lock):
    d = FakeDisplay()
    lock.draw(d, Pens)
    return d.pixels


def test_padlock_red_and_shut_then_green_and_open():
    lock = kidlock.KidLock(True)
    shut = _drawn(lock)
    assert {p for p, _, _ in shut} == {"red"}
    assert all(0 <= x < 240 and 0 <= y < 240 for _, x, y in shut)
    lock.unlock(0)
    opened = _drawn(lock)
    assert {p for p, _, _ in opened} == {"phosphor"}
    assert {(x, y) for _, x, y in opened} != {(x, y) for _, x, y in shut}  # it looks open


def test_bar_grows_under_the_padlock():
    lock = kidlock.KidLock(True)
    bare = len(_drawn(lock))
    held(lock, 2500)
    half = _drawn(lock)
    assert len(half) == bare + 2 * (kidlock.BAR[2] // 2)
    assert all(0 <= x < 240 and 0 <= y < 240 for _, x, y in half)
    held(lock, 5000)
    assert len(_drawn(lock)) == bare + 2 * kidlock.BAR[2]


def test_shackle_shut_and_open():
    right_leg = 5
    assert kidlock.LOCKED[3][right_leg] == "#"  # shut: the right leg reaches the body
    assert kidlock.UNLOCKED[3][right_leg] == "."  # open: lifted out
    assert len(kidlock.LOCKED) == len(kidlock.UNLOCKED)
