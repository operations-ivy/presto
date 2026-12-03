"""Home: a Blade Runner night. Skyline, rain, a neon-sign clock, the forecast, and the four arms."""

import random
import time

from neon import fx, nav, pager, sightings, sprites, theme, tz, weatherfx, wx

W = H = 240  # the Presto at its native speed: 240x240, doubled to the 480 panel
SKY_BOTTOM = 165
GROUND = 226
DATE_MAX_PX = 18  # the date grows to the clock's width, up to this
ICON_GAP = 6  # between the forecast's label and the icon under it
RAINBOW_MS = 20000  # Home's LEDs: the rainbow's drift, ms per unit of hue
SMALL_PX = 10  # left-aligned Home's date and forecast: capitals 10 px, 1.25x the pixel font's 8
LEFT = 14  # home_align: left: the text's margin, clear of the left arrow (y 137+)
SUMMON_X, SUMMON_Y = 130, 150  # left layout: a tap right of this and above that summons a sighting
# The pager's sign (presto#52): a rooftop billboard reading ALERT, dark tubes while all is
# clear, lit in the worst alert's colour with the count while one fires (the user, 2026-11-22).
SIGN_W, SIGN_H = 44, 15  # its cabinet
SIGN_LEGS = 5  # px of posts up from the highest roof under it; a post over a lower roof is longer
SIGN_SLOP = 6  # px around it that still count as a tap on it
SIGN_POST_INSET = 5  # px from each side of the cabinet to its post
SIGN_ZONE = (120, 200)  # the buildings it may stand on: their middle, clear of the right tap band
DEAD_TUBE = (52, 44, 66)  # unlit neon glass
# The back LEDs' kill switch (leds.py): a small LED button in the far lower-left corner
# (the user: clear of the name signs). It's inside the bottom tap band, so Home claims
# taps on it first (claims()). Lit cyan while they're on, struck out while off.
LED_BOX = (2, H - 14, 22, 12)  # x, y, w, h
LED_SLOP = 4  # px around it that still count as a tap on it
# The kid lock's LOCK button (kidlock.py), beside it: locks now instead of after the timer.
# Shown only while the kid lock is on in settings (and unlocked: locked, taps never reach it).
LOCK_BOX = (32, H - 14, 28, 12)
ARROW_SCALE = 1
_AW, _AH = 9 * ARROW_SCALE, 5 * ARROW_SCALE  # sprites.ARROW pointing up: 9x5, quiet beside the city
ARROW_AT = {  # top-left corners; left and right sit below the forecast
    "up": ((W - _AW) // 2, 1),
    "down": ((W - _AW) // 2, H - 1 - _AH),
    "left": (1, 152 - _AW // 2),
    "right": (W - 1 - _AH, 152 - _AW // 2),
}


def _hit(box, slop, x, y):
    """A tap on (x, y, w, h) or within slop px of it."""
    bx, by, bw, bh = box
    return bx - slop <= x < bx + bw + slop and by - slop <= y < by + bh + slop


class Home:
    name = "home"
    frame_ms = 90  # ~11 fps (a full repaint costs ~10 ms at 240x240)

    def __init__(self, ctx):
        self.ctx = ctx
        p = ctx.pens
        random.seed(1982)  # the same skyline every boot (MicroPython has no random.Random)
        r = random.randint
        # The skyline: fixed buildings, windows that come and go.
        # Laid out in 480 space with the same seed as at full resolution (so the
        # skyline, and SIGNS' building numbers, stay as they were), then halved.
        self.buildings = []
        x = -10
        while x < 480:
            w = r(28, 70)
            h = r(40, 125)
            self.buildings.append([x, 452 - h, w, h])
            x += w + r(0, 6)
        self.signs = self._place_signs(ctx, p, r)
        self.buildings = [[b[0] // 2, b[1] // 2, (b[2] + 1) // 2, (b[3] + 1) // 2] for b in self.buildings]
        self.sign_boxes = [tuple(v // 2 for v in box) for box in self.sign_boxes]
        self.signs = [(sg[0], sg[1] // 2, sg[2] // 2) + tuple(sg[3:]) for sg in self.signs]
        self.alert_at = self._place_alert_sign()
        self.windows = []
        for bx, by, bw, bh in self.buildings:
            for wy in range(by + 3, GROUND - 3, 5):
                for wx_ in range(bx + 2, bx + bw - 3, 4):
                    if any(x0 - 2 <= wx_ <= x1 + 1 and y0 - 2 <= wy <= y1 + 1 for x0, y0, x1, y1 in self.sign_boxes):
                        continue  # keep the wall behind a sign dark
                    if r(0, 9) < 4:
                        self.windows.append([wx_, wy, r(0, 9) < 6, r(0, 2)])
        print("[neon] skyline", [(i, b[0], b[2], b[3]) for i, b in enumerate(self.buildings)])
        print("[neon] signs", [(s[0], s[6], s[7]) for s in self.signs])
        self.stars = [(r(0, W - 1), r(0, SKY_BOTTOM - 70), r(0, 99)) for _ in range(45)]
        random.seed(time.ticks_us())  # everything after this (rain, glitches) differs each boot
        self.rain = fx.GlyphDrops(n=60, top=-10, bottom=GROUND)
        self.sky_fx = None  # snow and lightning, made when the weather first needs them
        self.car = sprites.Sprite(sprites.SPINNER)
        self.car_x = None
        self.car_next = time.ticks_add(time.ticks_ms(), 8000)
        self.icons = {
            "sun": sprites.Sprite(sprites.SUN),
            "moon": sprites.Sprite(sprites.MOON),
            "cloud": sprites.Sprite(sprites.CLOUD),
            "rain_a": sprites.Sprite(sprites.RAIN_A),
            "rain_b": sprites.Sprite(sprites.RAIN_B),
            "snow_a": sprites.Sprite(sprites.SNOW_A),
            "snow_b": sprites.Sprite(sprites.SNOW_B),
            "bolt": sprites.Sprite(sprites.BOLT),
            "fog": sprites.Sprite(sprites.FOG),
        }
        self.arrows = {way: sprites.Sprite(sprites.turn(sprites.ARROW, way)) for way in ARROW_AT}
        night, green = theme.PALETTE["night"], theme.PALETTE["phosphor"]
        glow, light = theme.PALETTE["phosphor_dim"], theme.mix(green, (255, 255, 255), 0.6)
        self.arrow_pens = [  # 16 shades of the breath; the outline stays dark so it reads over the city
            {
                "K": p.night,
                "G": p.rgb(*theme.mix(night, green, t / 15)),
                "W": p.rgb(*theme.mix(night, light, t / 15)),
                "g": p.rgb(*theme.mix(night, glow, t / 15)),
            }
            for t in range(16)
        ]
        self.left = ctx.settings.get("home_align") == "left"
        self.box_w, self.box_bottom = None, 88  # the left layout's box (_box_w), and the date's bottom
        self.pulse = ctx.settings.get("arrow_pulse", "faint")
        if self.pulse not in nav.ARROW_PULSES:
            self.pulse = "faint"  # a typo shouldn't quietly pick another
        # rare sightings in the right half of the sky: only with the left-aligned layout
        minutes = ctx.settings.get("sighting_minutes", 15) if self.left else 0
        self.sights = sightings.Sightings(ctx, minutes)
        dust_dark, dust = theme.PALETTE["dust_dark"], theme.PALETTE["dust"]
        grey_top, grey_low = (44, 44, 52), (104, 102, 110)
        self.skies = {  # 8 bands each, top to bottom (wx.sky picks one)
            "haze": [p.rgb(*theme.mix(dust_dark, dust, i / 7)) for i in range(8)],
            # grey cloud above, the haze showing through low down
            "grey_haze": [p.rgb(*theme.mix(grey_top, dust, (i / 7) ** 1.6)) for i in range(8)],
            "overcast": [p.rgb(*theme.mix(grey_top, grey_low, i / 7)) for i in range(8)],
            "night": [p.rgb(*theme.mix(theme.PALETTE["night"], (30, 14, 52), i / 7)) for i in range(8)],
        }
        self.day = False
        self.daylight = ctx.settings.get("home_sky") == "daylight"  # the user, 2026-11-05: night only
        self.building_pen = p.rgb(10, 8, 20)
        self.building_edge = p.rgb(24, 18, 44)
        self.raceway_pen = p.rgb(20, 15, 34)  # behind a horizontal sign's letters
        self.win_pens = (p.sodium, p.amber, p.cyan)
        # the glyph rain: (glyph, its darker trail), dim far away, bright close up
        self.rain_pens = (
            (p.phosphor_dim, p.rgb(4, 32, 16)),
            (p.rgb(30, 170, 90), p.rgb(10, 80, 40)),
            (p.phosphor, p.rgb(20, 120, 64)),
        )
        self.entered_at = 0
        self.glitch_at = time.ticks_add(time.ticks_ms(), 20000)
        self.frame = 0
        self.dirty = True
        pg = getattr(ctx, "pager", None)
        x, y, _ = self.alert_at
        # the pager's sign (x, y, w, h), for taps; None: no pager, no sign
        self.alert_box = (x, y, SIGN_W, SIGN_H + SIGN_LEGS) if pg is not None and pg.url else None
        self.sign_frame, self.sign_edge, self.sign_dead = p.rgb(16, 12, 30), p.rgb(40, 32, 64), p.rgb(*DEAD_TUBE)
        self.sign_lit = {}  # severity: (tube, halo, cabinet)
        for sev, name in pager.SEVERITY_PENS.items():
            core = theme.PALETTE[name]
            self.sign_lit[sev] = (
                p.rgb(*core),
                p.rgb(*theme.mix(theme.PALETTE["night"], core, 0.35)),  # the halo
                p.rgb(*theme.mix((16, 12, 30), core, 0.14)),  # the cabinet, lit from inside
            )

    def _place_signs(self, ctx, p, r):
        """Neon signs from SIGNS in secrets.py (device only: names stay off the public repo).

        Each entry is a name (placed automatically, vertical) or a tuple
        (name, building, "v" or "h"): building is an index into the skyline,
        counted from the left (the startup log prints it). A vertical sign's
        tower grows to fit its letters; a horizontal one goes across a
        slightly shorter, wider building.
        """
        entries = []
        for e in getattr(ctx.secrets, "SIGNS", ("BRICK",))[:4]:
            if isinstance(e, str):
                entries.append((e, None, "v"))
            else:
                entries.append((e[0], e[1] if len(e) > 1 else None, e[2] if len(e) > 2 else "v"))
        tubes = (p.magenta, p.cyan, p.sodium, p.violet)
        halos = (p.rgb(90, 10, 40), p.rgb(2, 60, 70), p.rgb(80, 45, 6), p.rgb(45, 20, 70))
        n_b = len(self.buildings)
        taken = {e[1] for e in entries if e[1] is not None}
        signs, self.sign_boxes = [], []
        tallest_v = 0
        for i, (name, slot, orient) in enumerate(entries):
            name = str(name).upper()[:7]
            if slot is None:
                target = int(480 * (i + 1) / (len(entries) + 1))
                slot = min(
                    (k for k in range(1, n_b - 1) if k not in taken),
                    key=lambda k: abs(self.buildings[k][0] + self.buildings[k][2] // 2 - target),
                )
                taken.add(slot)
            slot = max(0, min(n_b - 1, slot))
            if orient == "v":
                tallest_v = max(tallest_v, len(name) * 18 + 22, self.buildings[slot][3])
            entries[i] = (name, slot, orient)
        for i, (name, slot, orient) in enumerate(entries):
            b = self.buildings[slot]
            if orient == "h":
                tw = len(name) * 12  # bitmap8 at scale 2
                if b[2] < tw + 16:  # widen it, keeping its centre
                    b[0] -= (tw + 16 - b[2]) // 2
                    b[2] = tw + 16
                b[0] = max(8, min(472 - b[2], b[0]))  # its sign on screen, clear of the edges
                h = max(70, (tallest_v or 120) - 28)  # slightly shorter than the towers
                b[3], b[1] = h, 452 - h
                sx, sy = b[0] + (b[2] - tw) // 2, b[1] + 10
                box = (sx, sy, sx + tw, sy + 16)
            else:
                need = len(name) * 18 + 22
                b[2] = max(b[2], 30)
                if b[3] < need:
                    b[3], b[1] = need, 452 - need
                sx, sy = b[0] + b[2] // 2 - 6, b[1] + 10
                box = (sx, sy, sx + 12, sy + len(name) * 18)
            self.sign_boxes.append(box)
            signs.append((name, sx, sy, tubes[i % 4], halos[i % 4], r(0, 52), slot, orient))
        return signs

    def _roof(self, x):
        """The top of the tallest building at column x (GROUND if none)."""
        return min([by for bx, by, bw, _ in self.buildings if bx <= x < bx + bw] or [GROUND])

    def _perch(self, x):
        """The pager's sign with its cabinet's left edge at x: (y, posts' x), its posts
        SIGN_LEGS long over the highest roof under them."""
        legs = (x + SIGN_POST_INSET, x + SIGN_W - SIGN_POST_INSET - 1)
        return min(self._roof(lx) for lx in legs) - SIGN_LEGS - SIGN_H, legs

    def _place_alert_sign(self):
        """Where the pager's sign stands: (x, y, posts), on the tallest roofs in SIGN_ZONE
        clear of the name signs; posts are (x, length) down to whatever roof is under them."""
        lo_x, hi_x = nav.EDGE + 2, W - nav.EDGE - 2 - SIGN_W
        best = None
        for x in range(lo_x, hi_x + 1, 2):
            if not SIGN_ZONE[0] <= x + SIGN_W // 2 <= SIGN_ZONE[1]:
                continue
            y, legs = self._perch(x)
            if any(x - 2 <= x1 and x0 <= x + SIGN_W + 2 and y - 2 <= y1 for x0, y0, x1, y1 in self.sign_boxes):
                continue  # a name sign's tower reaches up beside it
            post_length = sum(self._roof(lx) for lx in legs) - 2 * (y + SIGN_H)
            score = (y, post_length)  # the tallest perch, then the most even posts (it looks built there)
            if best is None or score < best[0]:
                best = (score, x, y, legs)
        if best is None:  # every spot clashes with a name sign: stand over the zone's middle
            x = (SIGN_ZONE[0] + SIGN_ZONE[1]) // 2 - SIGN_W // 2
            y, legs = self._perch(x)
        else:
            _, x, y, legs = best
        return (x, y, tuple((lx, self._roof(lx) - (y + SIGN_H)) for lx in legs))

    # --- lifecycle ---
    def enter(self):
        self.entered_at = time.ticks_ms()

    def exit(self):
        pass

    def _led_hit(self, x, y):
        return getattr(self.ctx, "leds", None) is not None and _hit(LED_BOX, LED_SLOP, x, y)

    def _lock_hit(self, x, y):
        lock = getattr(self.ctx, "kidlock", None)
        return lock is not None and lock.enabled and _hit(LOCK_BOX, LED_SLOP, x, y)

    def claims(self, x, y):
        """A tap Home takes before the edge bands do: the LED and LOCK buttons, in the corner."""
        return self._led_hit(x, y) or self._lock_hit(x, y)

    def tap(self, x, y):
        now = time.ticks_ms()
        if self._led_hit(x, y):  # LED first: the two buttons' slop meets between them
            self.ctx.leds.toggle()  # the loop repaints (take_changed)
            return
        if self._lock_hit(x, y):
            self.ctx.kidlock.lock()
            self.dirty = True  # the padlock shows
            return
        if self.alert_box is not None and _hit(self.alert_box, SIGN_SLOP, x, y):
            self.ctx.goto = nav.ALERTS  # the loop switches (presto#52), lit or not
            return
        if self.sights.minutes and x >= SUMMON_X and y < SUMMON_Y and self.sights.kind is None:
            self.sights.trigger(sightings.pick(self.sights.last, random.random()), now)  # summon one
        else:
            self.glitch_at = now  # tap the sky: make it glitch

    # --- leds ---
    def leds(self, presto, t):
        for i in range(7):
            # a slow rainbow drifting round them, ~20 s a turn, at full brightness: they face
            # the wall and anything less barely shows (the user, 2026-11-06)
            presto.set_led_hsv(i, (i / 7 + t / RAINBOW_MS) % 1.0, 1.0, 1.0)

    def _sky_fx(self):
        """The Weather screen's snow and lightning, made the first time Home needs them
        (most days it never does: RAM)."""
        if self.sky_fx is None:
            self.sky_fx = weatherfx.Sky(self.ctx.pens)
        return self.sky_fx

    # --- drawing ---
    def draw(self, d, now_ms):
        ctx, p = self.ctx, self.ctx.pens
        self.frame += 1
        kind = ctx.weather.kind
        minute = None
        if ctx.clock.valid:
            lt = ctx.clock.now()
            minute = lt[3] * 60 + lt[4]
        self.day = wx.daytime(ctx.weather.summary, minute)  # sunrise to sunset at the coordinates
        sky = wx.sky(kind, self.day and self.daylight)  # the forecast's sun/moon still follows the real day

        # sky: 2049 haze by day (grey when the weather is), violet at night
        bands = self.skies[sky]
        bh = SKY_BOTTOM // len(bands) + 1
        for i, pen in enumerate(bands):
            d.set_pen(pen)
            d.rectangle(0, i * bh, W, bh)
        d.set_pen(bands[-1])
        d.rectangle(0, SKY_BOTTOM, W, H - SKY_BOTTOM)

        # stars on a clear night
        if sky == "night" and kind in ("clear", "partly", "unknown"):
            for sx, sy, ph in self.stars:
                tw = (self.frame + ph) % 40
                d.set_pen(p.text if tw < 3 else p.faint)
                d.pixel(sx, sy)

        # the flying car
        self._car(d, p, now_ms)
        self.sights.back(d, now_ms)  # behind the city

        # a thunderstorm: lightning in the sky, behind the city (the user, 2026-11-22)
        if kind == "storm":
            self._sky_fx().lightning(d, now_ms, bottom=SKY_BOTTOM + 20, flash_h=SKY_BOTTOM)

        # skyline and windows
        for bx, by, bw, bh_ in self.buildings:
            d.set_pen(self.building_pen)
            d.rectangle(bx, by, bw, bh_)
            d.set_pen(self.building_edge)
            d.rectangle(bx, by, bw, 1)
        if self.frame % 6 == 0:
            for _ in range(3):
                w = random.choice(self.windows)
                w[2] = not w[2]
        for wx_, wy, on, c in self.windows:
            if on:
                d.set_pen(self.win_pens[c])
                d.rectangle(wx_, wy, 2, 2)
        self._sign(d, p, now_ms)
        self._alert_sign(d, p, now_ms)
        self.sights.front(d, now_ms)  # over the rooftops
        d.set_pen(p.night)
        d.rectangle(0, GROUND, W, H - GROUND)

        # rain, as hard as the forecast says
        self.rain.n = wx.RAIN.get(kind, 15)
        if self.rain.n:
            self.rain.step_draw(d, self.rain_pens)
        # snow drifting down over the city instead (the user, 2026-11-22)
        if kind == "snow":
            self._sky_fx().snow(d, 60, bottom=GROUND)

        self._clock(d, p, now_ms)
        self._forecast(d, p)
        self._arms(d, p, now_ms)
        self._led_button(d, p)
        self._lock_button(d, p)

    def _led_button(self, d, p):
        """The LED kill switch: LED in cyan while they're on; faint and struck out while off."""
        gate = getattr(self.ctx, "leds", None)
        if gate is None:
            return
        x, y, w, h = LED_BOX
        off = gate.off
        d.set_pen(p.line if off else p.cyan_glow)  # its frame
        d.rectangle(x, y, w, h)
        d.set_pen(p.night)
        d.rectangle(x + 1, y + 1, w - 2, h - 2)
        d.set_pen(p.faint if off else p.cyan)
        d.text("LED", x + (w - d.measure_text("LED", 1)) // 2 + 1, y + 2, w, 1)
        if off:
            d.set_pen(p.red)
            d.line(x + 2, y + h - 3, x + w - 3, y + 2)

    def _lock_button(self, d, p):
        """The kid lock's LOCK button, framed like LED's, in amber; only while it's unlocked."""
        lock = getattr(self.ctx, "kidlock", None)
        if lock is None or not lock.enabled or lock.locked:
            return
        x, y, w, h = LOCK_BOX
        d.set_pen(p.dust_dark)
        d.rectangle(x, y, w, h)
        d.set_pen(p.night)
        d.rectangle(x + 1, y + 1, w - 2, h - 2)
        d.set_pen(p.amber)
        d.text("LOCK", x + (w - d.measure_text("LOCK", 1)) // 2 + 1, y + 2, w, 1)

    def _alert_sign(self, d, p, now_ms):
        """The pager's billboard. All clear: ALERT in dark tubes. Firing: lit in the worst
        one's colour, with the count; a critical one buzzes. No answer for a while: the
        tubes stay dark and a "?" glows faintly. Nothing beeps."""
        if self.alert_box is None:
            return
        pg = self.ctx.pager
        x, y, posts = self.alert_at
        badge = pager.badge(pg.data, pg.stale(now_ms))
        lit = self.sign_lit.get(badge[1]) if badge else None
        if lit and badge[1] == "critical" and (now_ms // 110) % 9 in (0, 3):
            lit = None  # a bad tube: it drops out, twice a second or so
        # posts down to the roofs, a catwalk, the cabinet, its frame, two lamps on top
        d.set_pen(self.sign_edge)
        for lx, length in posts:
            d.rectangle(lx, y + SIGN_H, 2, length)
        d.rectangle(x + 2, y + SIGN_H + 2, SIGN_W - 4, 1)
        d.rectangle(x + 9, y - 2, 1, 2)
        d.rectangle(x + SIGN_W - 10, y - 2, 1, 2)
        d.set_pen(lit[2] if lit else self.sign_frame)
        d.rectangle(x, y, SIGN_W, SIGN_H)
        d.set_pen(self.sign_edge)
        d.rectangle(x, y, SIGN_W, 1)
        d.rectangle(x, y + SIGN_H - 1, SIGN_W, 1)
        d.rectangle(x, y, 1, SIGN_H)
        d.rectangle(x + SIGN_W - 1, y, 1, SIGN_H)
        text = "ALERT" if not badge or badge[0] == "?" else "ALERT " + badge[0]
        tx, ty = x + (SIGN_W - d.measure_text(text, 1)) // 2, y + 4
        if lit:
            core, halo, _ = lit
            d.set_pen(halo)
            for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                d.text(text, tx + ox, ty + oy, W, 1)
            d.set_pen(core)
        else:
            d.set_pen(self.sign_dead)
        d.text(text, tx, ty, W, 1)
        if badge and badge[0] == "?":
            d.set_pen(p.faint)
            d.text("?", x + SIGN_W - 6, ty, W, 1)

    def _car(self, d, p, now_ms):
        if self.car_x is None:
            if time.ticks_diff(now_ms, self.car_next) >= 0:
                self.car_x, self.car_y = -30, random.randint(15, 55)
                self.car_dx = random.choice((2, 3))
            return
        blink = {"R": "K", "P": "K"} if (self.frame // 3) % 2 else None
        self.car.draw(d, p.letters, self.car_x, self.car_y, 2, blink)
        self.car_x += self.car_dx
        if self.car_x > W + 5:
            self.car_x = None
            self.car_next = time.ticks_add(now_ms, random.randint(30000, 70000))

    def _sign(self, d, p, now_ms):
        # vertical neon tubes; each buzzes off now and then, on its own beat
        tick = now_ms // 97
        for name, sx, sy, tube, halo, phase, _slot, orient in self.signs:
            if (tick + phase) % 53 in (0, 2):
                continue
            if orient == "h":
                # the letters lit the way the towers' are, on a dark raceway bolted to the wall
                tw = d.measure_text(name, 1)
                d.set_pen(self.raceway_pen)
                d.rectangle(sx - 3, sy + 2, tw + 6, 4)
                d.set_pen(halo)
                d.text(name, sx - 1, sy - 1, W, 1)
                d.set_pen(tube)
                d.text(name, sx, sy, W, 1)
                continue
            for i, ch in enumerate(name):
                d.set_pen(halo)
                d.character(ord(ch), sx - 1, sy + i * 9 - 1, 1)
                d.set_pen(tube)
                d.character(ord(ch), sx, sy + i * 9, 1)

    def _clock(self, d, p, now_ms):
        ctx = self.ctx
        ampm = None
        if ctx.clock.valid:
            lt = ctx.clock.now()
            if ctx.settings["clock_24h"]:
                s = "%02d:%02d" % (lt[3], lt[4])
            else:
                s = "%d:%02d" % (lt[3] % 12 or 12, lt[4])
                ampm = "AM" if lt[3] < 12 else "PM"
            date = tz.date_line(lt)
        else:
            s, date = "--:--", "SYNCING TIME" if ctx.net.up else "NO SIGNAL"
        left = self.left
        # centered: 48 px tall, clear of the top arrow and the forecast; left: 40 px (it was
        # 32: the user, 2026-11-06), leaving the right half of the sky to the sightings
        scale = 5 if left else 6
        x = LEFT if left else (W - d.measure_text(s, scale) - (26 if ampm else 0)) // 2
        y = 26
        if ampm:
            d.set_pen(p.magenta)
            d.text(ampm, x + d.measure_text(s, scale) + 4, y + 8 * scale - 16, W, 2)  # on the digits' baseline
        since = time.ticks_diff(now_ms, self.entered_at)
        # a neon tube striking for the first second, then a faint hum
        if since < 1100:
            flicker = (0.0, 1.0, 0.1, 0.0, 1.0, 0.4, 1.0)[min(6, since // 160)]
        else:
            flicker = 0.7 if random.random() < 0.03 else 1.0
        if time.ticks_diff(now_ms, self.glitch_at) >= 0:
            fx.glitch_text(d, p, s, x, y, scale, random.randint(2, 4))
            if time.ticks_diff(now_ms, self.glitch_at) > 350:
                self.glitch_at = time.ticks_add(now_ms, random.randint(18000, 32000))
        else:
            fx.neon_text(d, p, s, x, y, scale, p.cyan, p.cyan_glow, flicker)
        if left:
            # one box (the user, 2026-11-06): the date spans the clock's width, the
            # forecast sits under it, its icon on the box's right edge
            box_w = self._box_w(d, scale)
            px = fx.fit_px(d, date, box_w, SMALL_PX, DATE_MAX_PX)  # grows to span the box
            d.set_pen(p.amber)
            date_y = y + 8 * scale + 5
            fx.vector_text(d, date, LEFT, date_y, px)
            self.box_bottom = date_y + px
        else:
            fx.centered(d, date, y + 8 * scale + 6, 2, p.amber)  # 80..96, above the forecast at 102

    def _forecast(self, d, p):
        ctx = self.ctx
        s = ctx.weather.summary
        kind = ctx.weather.kind
        if self.left:
            # under the date, at the box's margin, in SMALL_PX vector text (each line shrinks
            # to fit the box if it's wider); the icon on a line of its own under the label
            # (the user, 2026-11-06)
            y, label_y, wrap = self.box_bottom + 8, 14, self._box_w(d, 5)
            tx, ix, iy = LEFT, LEFT, y + label_y + SMALL_PX + ICON_GAP
        else:  # the icon, then the pixel font, the forecast at 2x
            y, label_y, wrap = 102, 19, 158
            tx, ix, iy = 82, 44, y
        if not ctx.weather.configured:
            lines = [("SET LATITUDE/", 1, p.text), ("LONGITUDE", label_y, p.text)]
        else:
            lines = [(wx.line(s, ""), 1, p.text), (wx.LABELS.get(kind, "NO DATA"), label_y, p.dim)]
        self._weather_icon(d, p, kind, ix, iy)
        for n, (text, dy, pen) in enumerate(lines):
            d.set_pen(pen)
            if self.left:
                fx.vector_text(d, text, tx, y + dy, fx.fit_px(d, text, wrap, fx.MIN_PX, SMALL_PX), W)
            else:
                d.text(text, tx, y + dy, wrap, 2 if n == 0 and ctx.weather.configured else 1)

    def _box_w(self, d, scale):
        """The left layout's box: the clock's widest width, so it doesn't change with the time."""
        if self.box_w is None:
            self.box_w = d.measure_text("12:00", scale)
            if not self.ctx.settings["clock_24h"]:
                self.box_w += 4 + d.measure_text("PM", 2)
        return self.box_w

    def edge_arrow(self, d, way, now_ms):
        """One of Home's arrows, for an app: on the edge facing Home, pointing to it."""
        x, y = ARROW_AT[way]
        level = nav.arrow_level(self.pulse, now_ms, nav.ARROW_WAYS.index(way))
        self.arrows[way].draw(d, self.arrow_pens[int(level * 15)], x, y, ARROW_SCALE)

    def _weather_icon(self, d, p, kind, ix, y):
        alt = (self.frame // 5) % 2  # animated, two frames
        if kind in ("clear", "partly"):
            self.icons["sun" if self.day else "moon"].draw(d, p.letters, ix, y, 2)
            return
        self.icons["cloud"].draw(d, p.letters, ix, y, 2)
        if kind in ("rain", "storm"):
            self.icons["rain_b" if alt else "rain_a"].draw(d, p.letters, ix, y + 17, 2)
        if kind == "storm" and alt:
            self.icons["bolt"].draw(d, p.letters, ix, y + 12, 2)
        if kind == "snow":
            self.icons["snow_b" if alt else "snow_a"].draw(d, p.letters, ix, y + 17, 2)
        if kind == "fog":
            self.icons["fog"].draw(d, p.letters, ix, y + 13, 2)

    def _arms(self, d, p, now_ms):
        # no app names (presto#11): just the four chevrons, pulsing green <-> black
        # (settings: arrow_pulse). Each sits inside its edge's tap band (nav.EDGE).
        for i, way in enumerate(nav.ARROW_WAYS):
            x, y = ARROW_AT[way]
            level = nav.arrow_level(self.pulse, now_ms, i)
            self.arrows[way].draw(d, self.arrow_pens[int(level * 15)], x, y, ARROW_SCALE)
