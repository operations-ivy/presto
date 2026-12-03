"""The kid lock (kidlock.py): the corner unlock, the relock, the padlock."""

from neon import kidlock

TL, TR, BR, BL = (5, 5), (235, 5), (235, 235), (5, 235)
MIDDLE = (120, 120)


def unlock(lock, taps, start=1000, gap=200):
    """Tap each point in turn, gap ms apart; the last tap's answer."""
    done = False
    for i, (x, y) in enumerate(taps):
        done = lock.tap(x, y, start + i * gap)
    return done


def test_corners():
    assert [kidlock.corner(*p) for p in (TL, TR, BR, BL, MIDDLE)] == ["tl", "tr", "br", "bl", None]
    assert kidlock.corner(120, 5) is None  # the top edge's middle: the up arrow, not a corner
    assert kidlock.corner(47, 47) == "tl" and kidlock.corner(48, 47) is None


def test_starts_locked_and_ignores_slaps():
    lock = kidlock.KidLock(True)
    assert lock.locked
    for i, p in enumerate([MIDDLE, TL, MIDDLE, BR, BL, TR] * 5):
        assert not lock.tap(*p, 1000 + i * 50)
    assert lock.locked


def test_clockwise_corners_unlock():
    lock = kidlock.KidLock(True)
    assert unlock(lock, [TL, TR, BR, BL])
    assert not lock.locked


def test_wrong_order_or_counterclockwise_stays_locked():
    lock = kidlock.KidLock(True)
    assert not unlock(lock, [TL, BL, BR, TR])
    assert not unlock(lock, [TR, BR, BL, TL])
    assert lock.locked


def test_a_stray_tap_starts_over():
    lock = kidlock.KidLock(True)
    assert not unlock(lock, [TL, TR, MIDDLE, BR, BL])
    assert lock.locked
    assert unlock(lock, [TL, TR, BR, BL], start=5000)


def test_top_left_mid_sequence_begins_a_fresh_try():
    lock = kidlock.KidLock(True)
    assert unlock(lock, [TL, TR, TL, TR, BR, BL])


def test_too_slow_stays_locked():
    lock = kidlock.KidLock(True)
    assert not unlock(lock, [TL, TR, BR, BL], gap=1100)  # 3.3 s in all
    assert lock.locked


def test_relocks_after_no_touch():
    lock = kidlock.KidLock(True, relock_seconds=60)
    unlock(lock, [TL, TR, BR, BL])  # last tap at 1600
    assert not lock.step(1600 + 59_000)
    lock.touched(1600 + 59_000)
    assert not lock.step(1600 + 100_000)
    assert lock.step(1600 + 120_000)
    assert lock.locked
    assert not lock.step(1600 + 130_000)  # once


def test_off_never_locks():
    lock = kidlock.KidLock(False, relock_seconds=5)
    assert not lock.locked
    assert not lock.step(10**6)
    assert not lock.tap(*MIDDLE, 0)


def test_progress_lapses():
    lock = kidlock.KidLock(True)
    lock.tap(*TL, 1000)
    assert lock.progress == 1
    lock.step(4500)
    assert lock.progress == 0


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
    lock.tap(*TL, 0)
    assert {p for p, _, _ in _drawn(lock)} == {"red"}  # mid-unlock: still locked
    unlock(lock, [TL, TR, BR, BL])
    opened = _drawn(lock)
    assert {p for p, _, _ in opened} == {"phosphor"}
    assert {(x, y) for _, x, y in opened} != {(x, y) for _, x, y in shut}  # it looks open


def test_shackle_shut_and_open():
    right_leg = 5
    assert kidlock.LOCKED[3][right_leg] == "#"  # shut: the right leg reaches the body
    assert kidlock.UNLOCKED[3][right_leg] == "."  # open: lifted out
    assert len(kidlock.LOCKED) == len(kidlock.UNLOCKED)


def test_no_padlock_when_off():
    assert _drawn(kidlock.KidLock(False)) == []


def test_lock_by_tapping_the_padlock():
    lock = kidlock.KidLock(True)
    unlock(lock, [TL, TR, BR, BL])
    x, y = kidlock.PADLOCK_AT
    assert lock.hit(x + 3, y + 4)
    assert not lock.hit(120, 5)  # the up arrow's band stays the up arrow's
    assert not lock.hit(*MIDDLE)
    assert lock.lock() and lock.locked
    assert not lock.lock()  # already locked
    assert not kidlock.KidLock(False).lock()  # off: never locks
    assert not kidlock.KidLock(False).hit(x + 3, y + 4)


def test_padlock_tap_box_inside_the_unlock_corner():
    bx, by, bw, bh = kidlock.TAP_BOX
    assert kidlock.corner(bx, by) == kidlock.corner(bx + bw - 1, by + bh - 1) == "tr"
