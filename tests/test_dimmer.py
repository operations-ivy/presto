"""The backlight by the clock (dimmer.py)."""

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
