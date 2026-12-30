"""The back LEDs in step with the cluster's cases (the user, 2026-12-30).

The show is brick-neon-leds' (brick-cicd-config pironman/brick_neon_leds.py), which the
Sprawl workers' LEDs and sprawl-worker-3's strip run: every frame comes from the wall
clock alone, so whoever has the time shows the same thing at the same moment. The
theme's blue, cyan, violet and pink flow round the LEDs, a lap every 4 s, with two beats
every 2 s and a cyan sweep at the top of each minute. Change it there, change it here:
tests/test_sprawl.py holds frames made by the original.

Not here: the half-second glitch every 32 s (its moment comes from CPython's random, which
MicroPython hasn't got) and the sea's tint (sprawl-worker-3's strip leaves that out too).

Times are whole milliseconds: the Presto's floats are 32-bit, and seconds since 1970 in
one are two minutes coarse. No gamma here either: set_led_rgb applies its own.
"""

import math

EVERY_MS = 40  # a frame this often
LAP_MS = 4000
BEAT_MS = 2000
SWEEP_MS = 800
PALETTE = ((0x00, 0x8C, 0xFF), (0x00, 0xE5, 0xFF), (0x8A, 0x2B, 0xFF), (0xFF, 0x1F, 0x6E))


def mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


def gradient(pos):
    """The palette as a loop: pos 0..1 runs blue, cyan, violet, pink, blue."""
    pos = (pos % 1.0) * len(PALETTE)
    i = int(pos)
    f = pos - i
    return mix(PALETTE[i], PALETTE[(i + 1) % len(PALETTE)], f * f * (3 - 2 * f))


def pulse(unix_ms):
    """Two quick beats every 2 s, between 0.6 and 1."""
    phase = (unix_ms % BEAT_MS) / 1000
    beat = math.exp(-((phase / 0.12) ** 2)) + 0.7 * math.exp(-(((phase - 0.3) / 0.12) ** 2))
    return 0.6 + 0.4 * min(1.0, beat)


def frame(unix_ms, count):
    """count LEDs' (r, g, b), whole 0..255, at a moment in ms since 1970."""
    level = pulse(unix_ms)
    lap = (unix_ms % LAP_MS) / LAP_MS
    colours = [tuple(c * level for c in gradient(lap + i / count)) for i in range(count)]
    into = unix_ms % 60000
    if into < SWEEP_MS:
        head = into / SWEEP_MS * (count + 1) - 0.5
        colours = [mix(rgb, PALETTE[1], max(0.0, 1 - abs(i - head))) for i, rgb in enumerate(colours)]
    return [tuple(int(c + 0.5) for c in rgb) for rgb in colours]
