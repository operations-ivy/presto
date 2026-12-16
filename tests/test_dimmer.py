"""The backlight by the clock (dimmer.py)."""

from pathlib import Path

import pytest
from neon import conf, dimmer

WINDOW = dimmer.parse_hours("06:00-19:00")


def test_parse():
    assert WINDOW == (360, 1140)
    assert dimmer.parse_hours(" 22:30 - 07:15 ") == (1350, 435)
    with pytest.raises(ValueError):
        dimmer.parse_hours("25:00-07:00")


def test_settings_line_reads_as_a_window():
    assert dimmer.parse_hours(conf.parse("bright_hours: 06:00-19:00  # x")["bright_hours"]) == WINDOW


@pytest.mark.parametrize(
    ("hh", "mm", "level"),
    [(5, 59, 0.02), (6, 0, 1.0), (12, 0, 1.0), (18, 59, 1.0), (19, 0, 0.02), (23, 0, 0.02), (0, 0, 0.02)],
)
def test_day_and_night(hh, mm, level):
    assert dimmer.backlight(WINDOW, hh * 60 + mm, 0.02) == level


def test_unknown_time_is_dim():
    assert dimmer.backlight(WINDOW, None, 0.02) == 0.02


@pytest.mark.parametrize(
    ("hh", "mm", "bright"),
    [(19, 59, False), (20, 0, True), (23, 0, True), (1, 0, True), (1, 59, True), (2, 0, False), (12, 0, False)],
)
def test_window_across_midnight(hh, mm, bright):
    assert dimmer.bright(dimmer.parse_hours("20:00-02:00"), hh * 60 + mm) is bright


# The room and the kid lock (the user, 2026-12-11).

MIN = 60 * 1000


@pytest.mark.parametrize(
    ("dark", "unlocked", "hh", "level"),
    [
        (False, False, 12, 1.0),  # a lit room by day: full
        (True, False, 17, 0.02),  # a December evening, dark before 19:00, locked: dim
        (True, True, 17, 0.4),  # the same, unlocked: readable
        (False, False, 1, 0.02),  # 1 AM, locked: dim, whatever the sensor says
        (False, True, 1, 0.4),  # 1 AM, unlocked: at least 0.4
        (True, True, 1, 0.4),
    ],
)
def test_room_and_lock(dark, unlocked, hh, level):
    level_now = dimmer.backlight(WINDOW, hh * 60, 0.02, dark=dark, unlocked=unlocked, awake_level=0.4)
    assert level_now == level


def test_unlocked_never_dimmer_than_night():
    assert dimmer.backlight(WINDOW, 60, 0.5, unlocked=True, awake_level=0.4) == 0.5


def test_unknown_time_unlocked_is_readable():
    assert dimmer.backlight(WINDOW, None, 0.02, unlocked=True) == 0.4


def test_room_goes_dark_after_five_minutes():
    room = dimmer.Darkness(dark_lux=1, light_lux=3)
    assert room.update(0, 0) is False
    assert room.update(0, 4 * MIN) is False
    assert room.update(0, 5 * MIN) is True


def test_room_lights_up_after_five_minutes():
    room = dimmer.Darkness(dark_lux=1, light_lux=3)
    room.update(0, 0)
    room.update(0, 5 * MIN)
    assert room.update(5, 6 * MIN) is True
    assert room.update(5, 11 * MIN) is False


def test_a_blip_restarts_the_wait():
    room = dimmer.Darkness(dark_lux=1, light_lux=3)
    room.update(0, 0)
    room.update(4, 3 * MIN)  # a lamp on for a moment
    assert room.update(0, 5 * MIN) is False  # the five minutes start again at 5
    assert room.update(0, 10 * MIN) is True


def test_between_the_thresholds_nothing_changes():
    room = dimmer.Darkness(dark_lux=1, light_lux=3)
    for t in range(20):
        assert room.update(2, t * MIN) is False
    room.update(0, 30 * MIN)
    room.update(0, 35 * MIN)
    for t in range(20):
        assert room.update(2, (40 + t) * MIN) is True


def test_no_reading_keeps_the_state():
    room = dimmer.Darkness(dark_lux=1, light_lux=3)
    room.update(0, 0)
    room.update(0, 5 * MIN)
    assert room.update(None, 60 * MIN) is True


def test_settings_have_the_new_keys():
    s = conf.parse((Path(__file__).resolve().parent.parent / "device" / "settings.yaml").read_text())
    assert s["night_backlight"] < s["awake_backlight"] <= 1
    assert s["dark_lux"] < s["light_lux"]


def test_dimming_is_off_as_shipped():
    """The user, 2026-12-15: the backlight stays at full; dimming: true brings dimmer.py back."""
    settings = conf.parse((Path(__file__).resolve().parents[1] / "device" / "settings.yaml").read_text())
    assert settings["dimming"] is False
