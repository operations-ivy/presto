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
    faint, amber = "faint", "amber"


def test_padlock():
    lock = kidlock.KidLock(True)
    d = FakeDisplay()
    lock.draw(d, Pens)
    assert d.pixels and {p for p, _, _ in d.pixels} == {"faint"}
    assert all(0 <= x < 240 and 0 <= y < 240 for _, x, y in d.pixels)
    lock.tap(*TL, 0)
    d.pixels.clear()
    lock.draw(d, Pens)
    assert {p for p, _, _ in d.pixels} == {"amber"}
    unlock(lock, [TL, TR, BR, BL])
    d.pixels.clear()
    lock.draw(d, Pens)
    assert d.pixels == []


def test_lock_button_locks_at_once():
    lock = kidlock.KidLock(True)
    unlock(lock, [TL, TR, BR, BL])
    assert lock.lock() and lock.locked
    assert not lock.lock()  # already locked
    assert not kidlock.KidLock(False).lock()  # off: never locks


def _home(lock):
    from neon import home

    h = home.Home.__new__(home.Home)  # no display: only the buttons' hit tests

    class Ctx:
        leds = object()

    Ctx.kidlock = lock
    h.ctx, h.dirty = Ctx, False
    return h


def test_homes_lock_button_beside_led(monkeypatch):
    from neon import home, nav

    monkeypatch.setattr(home.time, "ticks_ms", lambda: 0, raising=False)  # MicroPython's

    x, y, w, h = home.LOCK_BOX
    lx, _, lw, _ = home.LED_BOX
    assert x >= lx + lw + home.LED_SLOP  # clear of LED's own box and slop
    assert nav.zone(x + w // 2, y + h // 2) == "down"  # in the band: Home claims it
    assert not home._hit(home.LOCK_BOX, home.LED_SLOP, home.W // 2, home.H - 4)  # the down arm still opens

    lock = kidlock.KidLock(True)
    unlock(lock, [TL, TR, BR, BL])
    page = _home(lock)
    cx, cy = x + w // 2, y + h // 2
    assert page.claims(cx, cy)
    page.tap(cx, cy)
    assert lock.locked and page.dirty


def test_no_lock_button_when_the_kid_lock_is_off():
    from neon import home

    x, y, w, h = home.LOCK_BOX
    assert not _home(kidlock.KidLock(False)).claims(x + w // 2, y + h // 2)
