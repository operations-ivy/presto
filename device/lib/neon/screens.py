"""The four arms: Weather (up), Photos (left), Brick (right), and the fun one (down)."""

import gc
import os
import random
import time

from neon import card, fx, hue, pager, photosync, theme, uplink, weatherfx, wx

W = H = 240


class Screen:
    name = "?"
    frame_ms = 200  # how often draw() runs; None = only when dirty
    led_hue = None  # hue for the back LEDs, or None for off

    def __init__(self, ctx):
        self.ctx = ctx
        self.dirty = True

    def enter(self):
        self.dirty = True

    def exit(self):
        pass

    def tap(self, x, y):
        pass

    def leds(self, presto, t):
        for i in range(7):
            if self.led_hue is None:
                presto.set_led_rgb(i, 0, 0, 0)
            else:
                presto.set_led_hsv(i, self.led_hue, 1.0, 1.0)  # full: they face the wall

    def draw(self, d, now_ms):
        raise NotImplementedError


# _feed_tick's answers
IDLE, PENDING, FETCHED, FAILED = "idle", "pending", "fetched", "failed"


def _feed_tick(screen, now_ms):
    """presto-feed's fetch for Brick and Weather (ctx.uplink, shared), between frames. It stalls
    ~3 s (TLS), so the screen first shows RECEIVING for a frame (PENDING) and fetches on the
    next pass (FETCHED or FAILED). IDLE: nothing due."""
    up = screen.ctx.uplink
    if not (up.due(now_ms) and screen.ctx.net.up):
        return IDLE
    if not screen.receiving:
        screen.receiving = True
        return PENDING
    try:
        return FETCHED if up.fetch(now_ms) else FAILED
    finally:
        screen.receiving = False


class Weather(Screen):
    """The weather at a glance (presto#23): the conditions across the screen (weatherfx), the
    temperature outside, a forecast panel (high, low, chance of rain) and every room online as
    holograms. The sky follows Home's rules: 2049 haze or grey by day (home_sky: daylight),
    violet at night."""

    name = "weather"
    frame_ms = 100  # ~10 fps: the rain and snow move
    led_hue = 0.88
    ROOMS_Y, ROOMS_H, PITCH = 138, 88, 17  # the rooms panel; 4 rows, then pages

    def __init__(self, ctx):
        super().__init__(ctx)
        self.sky = weatherfx.Sky(ctx.pens)
        self.receiving = False
        p, night = ctx.pens, theme.PALETTE["night"]
        dust_dark, dust = theme.PALETTE["dust_dark"], theme.PALETTE["dust"]
        grey_top, grey_low = (44, 44, 52), (104, 102, 110)
        self.skies = {  # 10 bands each, top to bottom: Home's skies (home.py), on the whole screen
            "haze": [p.rgb(*theme.mix(dust_dark, dust, i / 9)) for i in range(10)],
            "grey_haze": [p.rgb(*theme.mix(grey_top, dust, (i / 9) ** 1.6)) for i in range(10)],
            "overcast": [p.rgb(*theme.mix(grey_top, grey_low, i / 9)) for i in range(10)],
            "night": [p.rgb(*theme.mix(night, (30, 14, 52), i / 9)) for i in range(10)],
        }
        self.daylight = ctx.settings.get("home_sky") == "daylight"
        self.panel_pen = p.rgb(8, 14, 30)
        self.scan_pen = p.rgb(20, 40, 70)

    def enter(self):
        super().enter()
        self.ctx.uplink.entered(time.ticks_ms())

    def tick(self, now_ms):
        _feed_tick(self, now_ms)

    def leds(self, presto, t):
        for i in range(7):  # hologram shimmer: pink and blue chasing
            presto.set_led_hsv(i, 0.6 + 0.3 * (((t // 120) + i) % 2), 0.8, 1.0)

    def draw(self, d, now_ms):
        ctx, p = self.ctx, self.ctx.pens
        s = ctx.weather.summary
        kind = ctx.weather.kind
        minute = None
        if ctx.clock.valid:
            lt = ctx.clock.now()
            minute = lt[3] * 60 + lt[4]
        day = wx.daytime(s, minute)
        bands = self.skies[wx.sky(kind, day and self.daylight)]
        for i, pen in enumerate(bands):
            d.set_pen(pen)
            d.rectangle(0, i * 24, W, 24)
        self.sky.draw(d, kind, day, bands[1], now_ms)  # the sun and moon follow the real day, as on Home
        self._outside(d, p, s, kind)
        self._forecast(d, p, s)
        self._rooms(d, p, now_ms)

    def _outside(self, d, p, s, kind):
        fx.centered(d, "OUTSIDE", 8, 1, p.dim)
        if s and s.get("now") is not None:
            warm = s["now"] >= (68 if self.ctx.fahrenheit else 20)
            t = "%d" % round(s["now"])
            x = (W - d.measure_text(t, 6)) // 2
            fx.neon_text(d, p, t, x, 20, 6, p.text, p.rgb(120, 50, 20) if warm else p.rgb(10, 60, 80))
            d.set_pen(p.dim)
            d.text("F" if self.ctx.fahrenheit else "C", x + d.measure_text(t, 6) + 3, 22, 20, 2)
            fx.centered(d, wx.LABELS.get(kind, ""), 74, 2, p.text)
        else:
            fx.centered(d, "NO FORECAST" if self.ctx.weather.configured else "SET LATITUDE/LONGITUDE", 40, 2, p.dim)
            fx.centered(d, "in secrets.py on the Presto", 60, 1, p.faint)

    def _panel(self, d, p, x0, y0, w, h, edge):
        d.set_pen(self.panel_pen)
        d.rectangle(x0, y0, w, h)
        d.set_pen(edge)
        for a, b, c, e in ((x0, y0, w, 1), (x0, y0 + h - 1, w, 1), (x0, y0, 1, h), (x0 + w - 1, y0, 1, h)):
            d.rectangle(a, b, c, e)

    def _forecast(self, d, p, s):
        """Today like a forecast panel: HIGH, LOW and RAIN in three cells."""
        x0, y0, w, h = 12, 96, 216, 36
        self._panel(d, p, x0, y0, w, h, p.line)

        def num(key, fmt="%d"):
            v = s.get(key) if s else None
            return "--" if v is None else fmt % round(v)

        cells = (("HIGH", num("hi"), p.sodium), ("LOW", num("lo"), p.cyan), ("RAIN", num("rain_pct", "%d%%"), p.text))
        cw = w // 3
        for i, (label, value, pen) in enumerate(cells):
            cx = x0 + i * cw
            if i:
                d.set_pen(p.line)
                d.rectangle(cx, y0 + 5, 1, h - 10)
            d.set_pen(p.faint)
            d.text(label, cx + (cw - d.measure_text(label, 1)) // 2, y0 + 4, cw, 1)
            d.set_pen(pen)
            d.text(value, cx + (cw - d.measure_text(value, 2)) // 2, y0 + 16, cw, 2)

    def _rooms(self, d, p, now_ms):
        """Every indoor sensor online (presto-feed's, as on Brick's ROOMS) plus the Presto's own;
        an offline one isn't listed. More than fit: pages of four, turning every 6 s."""
        ctx, room = self.ctx, self.ctx.room
        x0, y0, w, h = 12, self.ROOMS_Y, 216, self.ROOMS_H
        flick = random.random() < 0.06
        self._panel(d, p, x0, y0, w, h, p.magenta if flick else p.cyan)
        d.set_pen(self.scan_pen)
        off = (now_ms // 60) % 3
        for yy in range(y0 + 2 + off, y0 + h - 1, 3):  # drifting hologram scanlines
            d.line(x0 + 1, yy, x0 + w - 2, yy)
        rows = uplink.indoor(ctx.uplink.data, ctx.fahrenheit, room.temp)
        per = (h - 18) // self.PITCH
        shown, n, pages = weatherfx.page(rows, per, now_ms)
        d.set_pen(p.magenta)
        d.text("ROOMS", x0 + 7, y0 + 5, 100, 1)
        right = None
        if self.receiving:
            right, pen = "RECEIVING", p.amber
        elif pages > 1:
            right, pen = "%d/%d" % (n + 1, pages), p.dim
        elif room.humidity is not None:
            right, pen = "RH %d%%" % round(room.humidity), p.dim  # the Presto's own, as before
        if right:
            d.set_pen(pen)
            d.text(right, x0 + w - 7 - d.measure_text(right, 1), y0 + 5, 100, 1)
        if not shown:
            d.set_pen(p.dim)
            d.text("SENSORS OFFLINE", x0 + 7, y0 + 24, 200, 2)
            return
        unit = "F" if ctx.fahrenheit else "C"
        for i, (name, temp) in enumerate(shown):
            yy = y0 + 18 + i * self.PITCH
            d.set_pen(p.dim)
            d.text(name[:16], x0 + 7, yy + 4, 130, 1)
            v = f"{temp:.1f}{unit}"
            d.set_pen(p.cyan if flick else p.text)
            d.text(v, x0 + w - 7 - d.measure_text(v, 2), yy, 100, 2)


class Photos(Screen):
    """The upload page's photos (240x240 RGB565 frames synced to /sd/feed), else the
    JPEGs in /sd/gallery, in a random order: every photo once a round, then a new
    shuffle. Tap right half: next; left half: previous.

    The photo on screen is held in RAM: every redraw (the switch's static, the HOME
    button) is a 7 ms copy, and the card is read only when the photo changes
    (a raw frame ~0.25 s; a JPEG decode ~2 s, once)."""

    name = "photos"
    frame_ms = None
    led_hue = None
    REPORT_AFTER_MS = 20000  # tell the page once a photo has stayed up this long
    FRAME = W * H * 2

    def __init__(self, ctx):
        super().__init__(ctx)
        import jpegdec

        self.jpeg = jpegdec.JPEG(ctx.display)
        self.files = []  # (kind, path, name)
        self.i = 0
        self.shown_at = 0
        self.seen = -1  # the feed's version this list was made from
        self.reported = None
        self.frame = bytearray(self.FRAME)
        self.held = None  # the path whose picture is in self.frame
        self.error = None
        self.rescan()
        self._hold()  # at boot, so the first visit is instant

    def rescan(self):
        feed = self.ctx.feed
        cur = self.files[self.i][2] if self.files else None
        self.seen = feed.version
        if feed.order:
            self.files = [("raw", feed.path(n), n) for n in feed.order]
        else:
            try:
                names = sorted(f for f in os.listdir("/sd/gallery") if f.lower().endswith((".jpg", ".jpeg")))
            except OSError:
                names = []
            self.files = [("jpeg", "/sd/gallery/" + n, n) for n in names]
        # A random order, the photo on screen first if it's still there. A changed
        # list (a sync added or removed a photo) starts a new round.
        self._reorder(photosync.shuffled([f[2] for f in self.files], first=cur))

    def _reorder(self, names):
        """self.files in the order of names (each a file's name), from the top."""
        by_name = {f[2]: f for f in self.files}
        self.files = [by_name[n] for n in names]
        self.i = 0

    def _hold(self):
        """Load the current photo into self.frame (the slow part, once per photo)."""
        if not self.files:
            self.held = None
            return
        kind, path, name = self.files[self.i]
        if self.held == path:
            return
        d = self.ctx.display
        t0 = time.ticks_ms()
        try:
            if kind == "raw":
                with open(path, "rb") as f:
                    if f.readinto(self.frame) != self.FRAME:
                        raise OSError("short frame")
            else:  # decode into the screen buffer once, then keep a copy
                d.set_pen(self.ctx.pens.night)
                d.clear()
                import jpegdec

                self.jpeg.open_file(path)
                w = self.jpeg.get_width()
                scale = jpegdec.JPEG_SCALE_HALF if w > W else jpegdec.JPEG_SCALE_FULL
                sw = w // 2 if w > W else w
                sh = self.jpeg.get_height() // 2 if w > W else self.jpeg.get_height()
                self.jpeg.decode(max(0, (W - sw) // 2), max(0, (H - sh) // 2), scale, dither=True)
                self.frame[:] = memoryview(d)
            self.held, self.error = path, None
        except Exception as e:
            self.held, self.error = None, repr(e)[:40]
            card.failed(e)  # an I/O error: remount the card; the next frame tries again
        print("[neon] photo %s in %d ms" % (name, time.ticks_diff(time.ticks_ms(), t0)))

    def tap(self, x, y):
        if self.files:
            self.i = (self.i + (1 if x > W // 2 else -1)) % len(self.files)
            self.shown_at = time.ticks_ms()
            self._hold()
            self.dirty = True

    def tick(self, now_ms):
        feed = self.ctx.feed
        if feed.version != self.seen:
            before = self.files[self.i][1] if self.files else None
            self.rescan()
            if (self.files[self.i][1] if self.files else None) != before:
                self._hold()
                self.dirty = True
        if self.files and time.ticks_diff(now_ms, self.shown_at) > self.ctx.settings["photo_seconds"] * 1000:
            self.shown_at = now_ms
            if len(self.files) > 1:
                self.i += 1
                if self.i >= len(self.files):  # the round's over: a new shuffle
                    self._reorder(photosync.new_round([f[2] for f in self.files], self.files[-1][2]))
                self._hold()
                self.dirty = True
        if (
            self.files
            and self.files[self.i][0] == "raw"
            and self.reported != self.files[self.i][2]
            and time.ticks_diff(now_ms, self.shown_at) > self.REPORT_AFTER_MS
            and time.ticks_diff(now_ms, self.ctx.last_touch) > self.REPORT_AFTER_MS
            and self.ctx.net.up
        ):
            self.reported = self.files[self.i][2]
            feed.report(self.reported)

    def enter(self):
        super().enter()
        self.shown_at = time.ticks_ms()

    def draw(self, d, now_ms):
        p = self.ctx.pens
        if not self.files:
            d.set_pen(p.night)
            d.clear()
            fx.centered(d, "NO PHOTOS", 100, 2, p.dim)
            fx.centered(d, "add some on the upload page", 125, 1, p.faint)
            return
        if self.held is None:
            self._hold()
        if self.held is None:
            d.set_pen(p.night)
            d.clear()
            fx.centered(d, "CAN'T SHOW " + self.files[self.i][2][:20], 100, 1, p.red)
            fx.centered(d, self.error or "", 115, 1, p.faint)
            return
        memoryview(d)[:] = self.frame
        if self.files[self.i][0] == "raw" and self.ctx.feed.stale:
            d.set_pen(p.night)
            d.rectangle(W - 64, H - 11, 64, 11)
            d.set_pen(p.faint)
            d.text("FEED STALE", W - 61, H - 9, 100, 1)


class Brick(Screen):
    """Matrix terminal: the cluster's uplink (presto-feed, presto#5) on two tabs, CLUSTER and
    ROOMS; tap the screen to switch. A rain column per check stutters red while that check
    is unhappy. Passive only: never beeps, flashes or takes over."""

    name = "brick"
    frame_ms = 90
    led_hue = 0.38
    X0, Y0, PW, PH = 20, 22, 200, 204  # the panel; the rain shows either side
    PITCH = 11  # px per line

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rain = fx.GlyphRain(cols=16, scale=1, top=0, bottom=H, length=(5, 10))
        self.uplink = ctx.uplink  # shared with Weather's rooms
        self.tab = 0
        self.typed = 0
        self.receiving = False
        self.info, self.info_at = None, 0

    def enter(self):
        super().enter()
        self.typed = 0
        self.uplink.entered(time.ticks_ms())

    def tap(self, x, y):
        self.tab = (self.tab + 1) % len(uplink.TABS)
        self.typed = 0  # the new page decodes into place

    def tick(self, now_ms):
        """The fetch and gc.collect() + statvfs (~200 ms) run here, in the main loop between
        frames, never in draw(). A fetch first shows RECEIVING for a frame: it stalls ~3 s."""
        state = _feed_tick(self, now_ms)
        if state == PENDING:
            return  # RECEIVING is drawn first; the fetch runs on the next pass
        if state == FETCHED:
            flags = uplink.health(self.uplink.data)
            for i in range(len(self.rain.cols)):
                self.rain.set_health(i, flags[i % len(flags)] if flags else True)
        if self.info is not None and time.ticks_diff(now_ms, self.info_at) <= 3000:
            return
        gc.collect()
        try:
            st = os.statvfs("/sd")
            sd = "%d MB FREE" % (st[0] * st[3] // 1048576)
        except OSError:
            sd = "NOT MOUNTED"
        self.info, self.info_at = (self.ctx.net.info(), gc.mem_free() // 1024, sd), now_ms

    def _this_node(self):
        if self.info is None:  # the first visit, before tick() has run
            net, ram, sd = {"host": "...", "ip": "...", "rssi": None}, 0, "..."
        else:
            net, ram, sd = self.info
        return [
            ("> THIS NODE", uplink.H),
            ("  HOST  %s" % net["host"], uplink.OK),
            ("  IP    %s" % (net["ip"] or "NO SIGNAL"), uplink.OK),
            ("  RSSI  %s" % ("%d dBm" % net["rssi"] if net["rssi"] is not None else "--"), uplink.OK),
            ("  RAM   %d KB FREE   SD %s" % (ram, sd), uplink.OK),
            ("  UP    %d MIN" % (time.ticks_ms() // 60000), uplink.OK),
            ("  CODE  {} {}".format(self.ctx.ota.version or "--", self.ctx.ota.state.get("status", "")), uplink.OK),
        ]

    def draw(self, d, now_ms):
        ctx, p = self.ctx, self.ctx.pens
        d.set_pen(p.night)
        d.clear()
        self.rain.step_draw(d, p)
        x0, y0, w, h = self.X0, self.Y0, self.PW, self.PH
        d.set_pen(p.rgb(2, 10, 6))
        d.rectangle(x0, y0, w, h)
        d.set_pen(p.phosphor)
        d.rectangle(x0, y0, w, 1)
        d.rectangle(x0, y0 + h - 1, w, 1)
        # the tabs, above the panel: the current one lit
        tx = x0
        for i, t in enumerate(uplink.TABS):
            d.set_pen(p.phosphor if i == self.tab else p.phosphor_dim)
            d.text(("[%s]" if i == self.tab else " %s ") % t, tx, 8, W, 1)
            tx += (len(t) + 3) * 6
        data, age = self.uplink.data, self.uplink.age_s(now_ms)
        if self.receiving:
            d.set_pen(p.amber)
            d.text("RECEIVING", x0 + w - 54, 8, W, 1)
        elif uplink.stale(data, age):
            d.set_pen(p.red)
            d.text("STALE", x0 + w - 30, 8, W, 1)
        if self.tab == 0:
            lines = uplink.cluster(data)
        else:
            temp = ctx.room.temp
            lines = uplink.rooms(data, ctx.fahrenheit, temp) + [("", uplink.OK)] + self._this_node()
        lines = lines[: (h - 10) // self.PITCH]
        pens = {uplink.BAD: p.red, uplink.H: p.phosphor}
        self.typed = min(sum(len(t) for t, _ in lines), self.typed + 18)  # text decodes into place
        left = self.typed
        for i, (line, kind) in enumerate(lines):
            shown = line[: max(0, left)]
            left -= len(line)
            if left < 0 and len(shown) < len(line) and shown:
                shown = shown[:-1] + random.choice(fx.GLYPHS)
            d.set_pen(pens.get(kind, p.text))
            d.text(shown, x0 + 6, y0 + 6 + i * self.PITCH, w - 8, 1)
        if (now_ms // 500) % 2:
            d.set_pen(p.phosphor)
            d.rectangle(x0 + 6, y0 + h - 10, 5, 7)


class Fun(Screen):
    """Signal lost: the fun one isn't decided yet."""

    name = "fun"
    frame_ms = 120
    led_hue = 0.78

    def draw(self, d, now_ms):
        p = self.ctx.pens
        d.set_pen(p.night)
        d.clear()
        for _ in range(26):  # static: random bars of noise
            y = random.randint(0, H - 2)
            d.set_pen(random.choice((p.line, p.faint, p.panel, p.violet)))
            d.rectangle(random.randint(-25, W - 20), y, random.randint(20, 130), random.randint(1, 2))
        jitter = random.randint(-2, 2) if random.random() < 0.3 else 0
        if random.random() < 0.15:
            fx.glitch_text(d, p, "SIGNAL LOST", (W - d.measure_text("SIGNAL LOST", 3)) // 2 + jitter, 100, 3, 2)
        else:
            fx.centered(d, "SIGNAL LOST", 100, 3, p.violet)
        fx.centered(d, "the fun one: ideas wanted", 130, 1, p.dim)


class Lights(Screen):
    """root@presto: the Hue lights through Home Assistant (hue.py), as a hacker's
    terminal. The big power key toggles, the bar sets the level, and the four scene keys
    (a 2x2 grid at the bottom) load a scene: a key lights up while its command is on the
    wire, and stays filled while the lamp is in its scene; then its left and right
    thirds step the level down and up. Several lights (settings: lights, each with
    its name): the readout's top line is the light the keys act on and its place
    (OFFICE 1/3); tap the readout for the next. Every key acts on that one light only,
    never on several at once (hue.py), and the app opens on the first light each
    time. (Taps on the top band never get here: it's the way Home.)"""

    name = "lights"
    frame_ms = 90
    POWER = (12, 36, 96, 70)  # x, y, w, h
    INFO_X, INFO_Y = 118, 38
    BAR = (12, 114, 216, 18)
    CELLS = 20
    GRID_X, GRID_Y, KEY_W, KEY_H, GAP = 12, 142, 104, 44, 8  # the scene keys, 2x2
    PRESS_MS = 300  # a tapped key stays lit at least this long
    STEP_PCT = 10  # a lit scene key's left/right third: the level down/up by this
    PROMPT = "root@presto:~# ./hue -i"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.rain = fx.GlyphRain(cols=10, scale=1, top=0, bottom=H, length=(3, 7))
        self.target = 0
        self.typed = 0
        self.prompt = 0  # characters of the prompt typed so far
        self.pressed, self.pressed_at = None, 0  # the tapped key: "PWR", a scene name, or None
        self.scene = None  # the scene last loaded here: lit, at any level, until the lamp's off
        self.seq = 0  # the Hue call results already shown
        self.status = None  # (text, ok) of the last command, for the readout
        self.banner, self.banner_at = None, 0  # ("ACCESS GRANTED", ok)
        self.seen = None  # the light as last drawn, to re-decrypt on a change

    # --- state ---
    def _entity(self):
        ents = self.ctx.hue.entities
        return ents[self.target % len(ents)] if ents else None

    def _light(self):
        e = self._entity()
        return self.ctx.hue.lights.get(e) if e else None

    def _queue(self, service, data, label, key, now_ms):
        if self._entity():
            self.ctx.hue.send(service, self._entity(), data, label)
            self.pressed, self.pressed_at = key, now_ms

    def _lit(self, name, data, light):
        """A scene key is lit while the lamp is in its scene, and the scene last loaded
        here from its tap until the lamp goes off (at any level: its sides step it)."""
        return name == self.scene or hue.scene_on(light, data)

    def _side(self, x, i):
        """-1, 0 or 1: the left third, the middle or the right third of scene key i."""
        rel = x - (self.GRID_X + (i % 2) * (self.KEY_W + self.GAP))
        return -1 if rel < self.KEY_W // 3 else (1 if rel >= self.KEY_W * 2 // 3 else 0)

    def _key_at(self, x, y):
        """The scene key under (x, y), as its SCENES index, or None."""
        cx = (x - self.GRID_X) // (self.KEY_W + self.GAP)
        cy = (y - self.GRID_Y) // (self.KEY_H + self.GAP)
        if 0 <= cx < 2 and 0 <= cy < 2:
            return cy * 2 + cx
        return None

    # --- input ---
    def enter(self):
        super().enter()
        self.typed = self.prompt = 0
        self.target = 0  # the first light (office) on the way in, not the one left last
        self.ctx.hue.next_at = None  # fresh state on the way in

    def tap(self, x, y):
        now = time.ticks_ms()
        px, py, pw, ph = self.POWER
        bx, by, bw, bh = self.BAR
        key = self._key_at(x, y) if y >= self.GRID_Y else None
        if px <= x < px + pw and py <= y < py + ph:
            self._queue("toggle", None, "light.toggle", "PWR", now)
        elif by - 4 <= y < by + bh + 4:
            cell = max(1, min(self.CELLS, (x - bx) * self.CELLS // bw + 1))
            pct = cell * 100 // self.CELLS
            self._queue("turn_on", {"brightness_pct": pct}, "light.turn_on lvl=%d" % pct, None, now)
        elif key is not None:
            name, data, _ = hue.SCENES[key]
            side = self._side(x, key) if self._lit(name, data, self._light()) else 0
            if side:  # a lit key's sides step the level (the user, 2026-11-06)
                step = side * self.STEP_PCT
                self._queue("turn_on", {"brightness_step_pct": step}, "light.turn_on step=%+d" % step, name, now)
            else:
                self._queue("turn_on", data, "scene." + name.lower(), name, now)
                self.scene = name  # lit at once, not after the next poll
        elif x >= self.INFO_X and py <= y < py + ph and len(self.ctx.hue.entities) > 1:
            self.target += 1  # the readout: the next light
            self.typed = 0
        elif self._light() is None:
            self.ctx.hue.next_at = None  # tap anywhere: retry now

    def tick(self, now_ms):
        """Home Assistant's answers, stepped between frames (hue.Exchange)."""
        lights = self.ctx.hue
        lights.step(self.ctx.net, now_ms)
        if lights.seq != self.seq:
            self.seq = lights.seq
            ok, status, ms, _, label = lights.last
            self.status = ("%s %dMS" % (status, ms), ok)
            if not ok:
                self.banner = ("ACCESS DENIED", False)
                self.scene = None  # it didn't take: only what the lamp reports stays lit
            elif label == "scene.hax":
                self.banner = ("ACCESS GRANTED", True)
            else:
                self.banner = None
            self.banner_at = now_ms
        if self.pressed is not None and time.ticks_diff(now_ms, self.pressed_at) > self.PRESS_MS and not lights.busy:
            self.pressed = None
        light = self._light()
        if self.scene is not None and light is not None and not light["on"] and not lights.busy:
            self.scene = None  # the lamp went off: no scene is lit
        key = None if light is None else (light["on"], round(light["bri"], 2), light["rgb"])
        if key != self.seen:
            self.seen, self.typed = key, 0  # the readout decrypts again

    # --- drawing ---
    def _pen(self, rgb, k=1.0):
        """A pen for rgb scaled by k, in 4-bit steps (few pens)."""
        r, g, b = rgb
        return self.ctx.pens.rgb(int(r * k) & 0xF0, int(g * k) & 0xF0, int(b * k) & 0xF0)

    def _lamp_pen(self, light):
        rgb = hue.led_colour(light, 0.6)
        return self.ctx.pens.faint if rgb == (0, 0, 0) else self._pen(rgb)

    def _heading(self):
        """The readout's top line: the light the keys act on, and which of how many."""
        e = self._entity()
        if e is None:
            return "> --"
        n = len(self.ctx.hue.entities)
        place = " %d/%d" % (self.target % n + 1, n) if n > 1 else ""
        return "> " + self.ctx.hue.name(e).upper()[: 15 - len(place)] + place

    def _info(self, light):
        if light is None:
            return [(self._heading(), "h"), ("STATE UNREACHABLE", "bad"), ("tap to retry", "dim")]
        if light["rgb"] and light["mode"] in ("xy", "hs", "rgb"):
            colour = "#%02X%02X%02X" % light["rgb"]
        elif light["kelvin"]:
            colour = "%dK" % light["kelvin"]
        else:
            colour = "--"
        lines = [
            (self._heading(), "h"),
            ("PWR  " + ("ON" if light["on"] else "OFF"), "ok" if light["on"] else "dim"),
            ("LVL  %d%%" % round(light["bri"] * 100), "ok"),
            ("CLR  " + colour, "ok"),
        ]
        if self.status is not None:
            text, ok = self.status
            lines.append(("< " + text[:15], "ok" if ok else "bad"))
        return lines

    def _box(self, d, x, y, w, h, border, fill=None):
        if fill is not None:
            d.set_pen(fill)
            d.rectangle(x, y, w, h)
        d.set_pen(border)
        d.rectangle(x, y, w, 1)
        d.rectangle(x, y + h - 1, w, 1)
        d.rectangle(x, y, 1, h)
        d.rectangle(x + w - 1, y, 1, h)

    def draw(self, d, now_ms):
        p = self.ctx.pens
        pens = {"h": p.phosphor, "ok": p.text, "dim": p.phosphor_dim, "bad": p.red}
        d.set_pen(p.night)
        d.clear()
        self.rain.step_draw(d, p)
        # the prompt, typed once per visit, under Home's arrow
        self.prompt = min(len(self.PROMPT), self.prompt + 2)
        d.set_pen(p.phosphor)
        d.text(self.PROMPT[: self.prompt], 6, 12, W, 1)
        if self.ctx.hue.busy:
            d.set_pen(p.amber)
            d.text("TX..", W - 30, 12, W, 1)
        if not self.ctx.hue.configured:
            fx.centered(d, "NO HA_TOKEN", 100, 2, p.red)
            fx.centered(d, "put HA_TOKEN in secrets.py", 124, 1, p.dim)
            fx.centered(d, "(home-assistant scripts/setup)", 136, 1, p.faint)
            return
        light = self._light()
        lamp = self._lamp_pen(light)
        on = bool(light and light["on"])
        busy = self.ctx.hue.busy
        # the power key: the lamp's own colour, breathing while on; lit while pressed
        px, py, pw, ph = self.POWER
        pressed = self.pressed == "PWR"
        self._box(d, px, py, pw, ph, lamp if on else p.line, p.phosphor_dim if pressed else p.rgb(2, 10, 6))
        if on and (now_ms // 600) % 2:
            self._box(d, px - 1, py - 1, pw + 2, ph + 2, lamp)
        word = "..." if pressed and busy else ("??" if light is None else ("ON" if on else "OFF"))
        tw = d.measure_text(word, 4)
        flicker = 0.1 if on and random.random() < 0.04 else 1.0
        fx.neon_text(d, p, word, px + (pw - tw) // 2, py + 22, 4, lamp if on else p.faint, p.line, flicker)
        d.set_pen(p.phosphor_dim)
        d.text("PWR", px + 4, py + ph - 10, W, 1)
        # the readout: decrypts into place after any change
        lines = self._info(light)
        self.typed = min(sum(len(t) for t, _ in lines), self.typed + 14)
        left = self.typed
        for i, (line, kind) in enumerate(lines):
            shown = line[: max(0, left)]
            left -= len(line)
            if left < 0 and shown and len(shown) < len(line):
                shown = shown[:-1] + random.choice(fx.GLYPHS)
            d.set_pen(pens[kind])
            d.text(shown, self.INFO_X, self.INFO_Y + i * 13, W, 1)
        # the level bar: cells in the lamp's colour
        bx, by, bw, bh = self.BAR
        d.set_pen(p.rgb(2, 10, 6))
        d.rectangle(bx, by, bw, bh)
        lit = int(round((light["bri"] if light else 0) * self.CELLS))
        cw = bw // self.CELLS
        for c in range(self.CELLS):
            d.set_pen(lamp if c < lit else p.line)
            d.rectangle(bx + c * cw + 1, by + 3, cw - 2, bh - 6)
        # the scene keys, 2x2: outlined in their colour; filled while the lamp is in the
        # scene; bright while pressed
        for i, (name, data, rgb) in enumerate(hue.SCENES):
            kx = self.GRID_X + (i % 2) * (self.KEY_W + self.GAP)
            ky = self.GRID_Y + (i // 2) * (self.KEY_H + self.GAP)
            active = self._lit(name, data, light)
            if self.pressed == name:
                fill, text = self._pen(rgb), p.night
            elif active:
                fill, text = self._pen(rgb, 0.45), p.text
            else:
                fill, text = p.panel, self._pen(rgb)
            self._box(d, kx, ky, self.KEY_W, self.KEY_H, self._pen(rgb), fill)
            label = "..." if self.pressed == name and busy else name
            d.set_pen(text)
            d.text(label, kx + (self.KEY_W - d.measure_text(label, 3)) // 2, ky + (self.KEY_H - 24) // 2, W, 3)
            if active:  # its sides step the level
                d.set_pen(text)
                d.text("-", kx + 5, ky + (self.KEY_H - 16) // 2, W, 2)
                d.text("+", kx + self.KEY_W - 15, ky + (self.KEY_H - 16) // 2, W, 2)
        # ACCESS GRANTED / DENIED, for a moment
        if self.banner is not None:
            age = time.ticks_diff(now_ms, self.banner_at)
            if age > 1600:
                self.banner = None
            else:
                text, ok = self.banner
                d.set_pen(p.night)
                d.rectangle(0, 92, W, 40)
                x = (W - d.measure_text(text, 2)) // 2
                if age < 400 or random.random() < 0.25:
                    fx.glitch_text(d, p, text, x, 104, 2, 2)
                else:
                    fx.neon_text(d, p, text, x, 104, 2, p.phosphor if ok else p.red, p.phosphor_dim if ok else p.line)


class Alerts(Screen):
    """The pager (presto#52): what's firing in Alertmanager, worst first, from presto-alerts.
    Opened from Home's badge (or by a new critical alert, once); off the plus, its way Home
    is the bottom edge. Tap an alert for its summary and SILENCE (1 hour); tap anywhere
    else on the summary to go back to the list. ALL CLEAR when nothing fires."""

    name = "alerts"  # nav.ALERTS
    frame_ms = 250  # the cursor blinks; nothing else moves
    ROW_Y, ROW_H, ROWS = 30, 21, 8
    BUTTON = (60, 172, 120, 26)  # SILENCE 1H: above the bottom band (the way Home)
    COLS = 31  # characters per line at scale 1 in the panel

    def __init__(self, ctx):
        super().__init__(ctx)
        self.pager = ctx.pager
        self.pick = None  # the alert shown in full, by id
        self.pending = None  # an id to silence on the next tick (it stalls ~3 s)
        self.note, self.note_ok, self.note_at = "", False, 0
        # draw() sets it once SILENCING is on screen; tick() then starts the ~3 s stall
        self.dirty_drawn = False

    def enter(self):
        super().enter()
        self.pick = None

    def _alerts(self):
        return (self.pager.data or {}).get("alerts", [])

    def _picked(self):
        return next((a for a in self._alerts() if a.get("id") == self.pick), None)

    def tap(self, x, y):
        self.dirty = True
        alert = self._picked()
        if alert is not None:
            bx, by, bw, bh = self.BUTTON
            if bx <= x < bx + bw and by <= y < by + bh and self.pending is None:
                self.pending = alert["id"]
            else:
                self.pick = None
            return
        i = (y - self.ROW_Y) // self.ROW_H
        rows = self._alerts()[: self.ROWS]
        if y >= self.ROW_Y and 0 <= i < len(rows):
            self.pick = rows[i]["id"]

    def tick(self, now_ms):
        if self.pending is None or not self.dirty_drawn:
            return
        done = self.pager.silence(self.pending)
        self.note, self.note_ok, self.note_at = ("SILENCED 1H" if done else "SILENCE FAILED"), done, now_ms
        self.pending, self.dirty = None, True
        if done:
            self.pick = None

    def leds(self, presto, t):
        data = self.pager.data or {}
        hue_ = pager.SEVERITY_HUES.get(data.get("worst")) if data.get("n") else None
        for i in range(7):
            if hue_ is None:
                presto.set_led_rgb(i, 0, 40, 10)  # all clear: a faint green
            else:
                presto.set_led_hsv(i, hue_, 1.0, 1.0)

    def _pen(self, p, sev):
        return getattr(p, pager.SEVERITY_PENS.get(sev, "cyan"))

    def draw(self, d, now_ms):
        p = self.ctx.pens
        d.set_pen(p.night)
        d.clear()
        d.set_pen(p.magenta)
        d.text("ALERTS", 12, 8, W, 2)
        data = self.pager.data
        age = self.pager.age_s(now_ms)
        if self.pending is not None:
            d.set_pen(p.amber)
            d.text("SILENCING", 170, 12, W, 1)
            self.dirty_drawn = True
        elif self.note and time.ticks_diff(now_ms, self.note_at) < 5000:
            d.set_pen(p.phosphor if self.note_ok else p.red)
            d.text(self.note, 240 - 6 * len(self.note) - 8, 12, W, 1)
        elif self.pager.stale(now_ms):
            d.set_pen(p.red)
            d.text("STALE", 196, 12, W, 1)
        elif data:
            d.set_pen(p.faint)
            d.text("%d FIRING" % data.get("n", 0), 170, 12, W, 1)
        d.set_pen(p.line)
        d.rectangle(12, 26, 216, 1)
        if self.pending is None:
            self.dirty_drawn = False
        if data is None:
            d.set_pen(p.faint)
            d.text("NO UPLINK YET" if self.pager.url else "PAGER OFF (alerts_url)", 12, 100, 216, 2)
            return
        since = age or 0
        alert = self._picked()
        if alert is not None:
            self._detail(d, p, alert, since)
            return
        rows = data.get("alerts", [])
        if not rows:
            d.set_pen(p.phosphor)
            d.text("ALL CLEAR", 120 - d.measure_text("ALL CLEAR", 3) // 2, 96, W, 3)
            if (now_ms // 500) % 2:
                d.rectangle(120 + d.measure_text("ALL CLEAR", 3) // 2 + 4, 96, 8, 21)
            return
        shown = rows[: self.ROWS]
        for i, a in enumerate(shown):
            y = self.ROW_Y + i * self.ROW_H
            d.set_pen(self._pen(p, a.get("sev")))
            d.rectangle(12, y + 3, 4, self.ROW_H - 6)
            d.set_pen(p.text)
            d.text(uplink._short(a.get("name", "?"), 26), 22, y + 7, 190, 1)
            d.set_pen(p.dim)
            when = pager.ago(a.get("for", 0) + since)
            d.text(when, 228 - 6 * len(when), y + 7, W, 1)
        more = data.get("n", 0) - len(shown)
        if more > 0:
            d.set_pen(p.faint)
            d.text("+%d MORE" % more, 22, self.ROW_Y + self.ROWS * self.ROW_H, W, 1)

    def _detail(self, d, p, a, since):
        sev = a.get("sev", "info")
        d.set_pen(self._pen(p, sev))
        d.rectangle(12, 34, 4, 40)
        d.text(uplink._short(a.get("name", "?"), 17), 22, 34, 206, 2)
        d.set_pen(p.dim)
        d.text("{}  FOR {}".format(sev.upper(), pager.ago(a.get("for", 0) + since)), 22, 56, W, 1)
        d.set_pen(p.text)
        for i, line in enumerate(pager.wrap(a.get("sum") or "(no summary)", self.COLS)[:8]):
            d.text(line, 22, 80 + i * 11, 206, 1)
        bx, by, bw, bh = self.BUTTON
        d.set_pen(p.magenta)
        d.rectangle(bx, by, bw, bh)
        d.set_pen(p.night)
        d.rectangle(bx + 2, by + 2, bw - 4, bh - 4)
        d.set_pen(p.magenta)
        label = "SILENCE 1H"
        d.text(label, bx + (bw - d.measure_text(label, 2)) // 2, by + 6, W, 2)
