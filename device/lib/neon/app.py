"""The loop: touch -> the plus, screens, transitions, LEDs, backlight, services."""

import time

from neon import card, conf, dimmer, fx, kidlock, leds, nav, pager, roomhttp, services, theme, uplink

DEFAULTS = {
    "idle_seconds": 14400,  # 4 h with no touch: go to idle_screen, if one is set
    "idle_screen": None,  # stay put: Photos only when opened by hand (the user, 2026-11-21)
    "photo_seconds": 300,  # a new photo every 5 minutes
    "units": "imperial",
    "clock_24h": False,
    "home_sky": "night",  # Home's sky: night always, or "daylight" (2049 haze from sunrise to sunset)
    "home_align": "left",  # Home's clock, date and forecast: left (room for the sightings) or center
    "sighting_minutes": 15,  # left-aligned Home: a rare sighting this often, on average; 0: none
    "arrow_pulse": "faint",  # Home's arrows: faint, chase, blink or breathe
    "utc_offset": -5,  # standard time, hours (the forecast's own offset wins once it's fetched)
    "dst": "us",  # us, eu or none
    "temp_offset_c": 0.0,  # the sensor stick reads warm next to the board: correct it here
    "chirp": False,
    "chirp_volume": 0.005,  # 0..1 of the piezo's duty: 0.005 is a soft tick
    "dimming": False,  # off: full brightness always (the user, 2026-12-15: "it never works"); true: dimmer.py
    "bright_hours": "06:00-19:00",  # full brightness then; outside them night_backlight (dimmer.py)
    "night_backlight": 0.02,  # 0..1, locked at night or in a dark room (the user, 2026-12-11: flicker or not)
    "awake_backlight": 0.4,  # 0..1, the least while unlocked at night or in a dark room
    "dark_lux": 1,  # the room is dark at this or less for 5 minutes (dimmer.Darkness)
    "light_lux": 3,  # and lit again at this or more for 5 minutes
    "photo_feed": "https://presto.brick.nozdormu.cloud",  # the upload page; empty: /sd/gallery only
    "feed_minutes": 10,  # how often to look for new photos
    "brick_feed": "https://presto.brick.nozdormu.cloud/brick.json",  # the Brick screen's uplink; empty: none
    "ota_url": "https://presto.brick.nozdormu.cloud/device",  # updates over Wi-Fi (presto#9); empty: USB only
    "ota_minutes": 10,  # how often to look for one
    "alerts_url": "https://presto.brick.nozdormu.cloud/alerts",  # the pager (presto-alerts, presto#52); empty: off
    "alerts_minutes": 2,  # how often to ask, when nobody's touching the screen (a fetch stalls it ~3 s)
    "arm_up": "weather",
    "arm_left": "photos",
    "arm_right": "brick",
    "arm_down": "lights",
    "ha_url": "http://bricktop:8123",  # Home Assistant, plain HTTP on the LAN (hue.py); empty: no lights
    "bulbs": "sensor.hue_bulbs",  # Home Assistant's list of the Hue Bridge's bulbs (hue.py)
    "leds": "screen",  # the back LEDs: sprawl (the cluster cases' show, sprawl.py), light (leds_light) or screen
    "leds_light": "",  # the room's bulb: the Lights app opens on it, and leds: light follows it
    "leds_floor": 1.0,  # their brightness at the light's lowest: full, they face the wall
    "room_port": 8767,  # /room.json and /metrics for Home Assistant and Prometheus (presto#8); 0: off
    "kid_lock": False,  # taps do nothing until the padlock is held for 5 s (kidlock.py)
    "kid_lock_seconds": 60,  # unlocked, it locks again after this long with no touch
}


class Ctx:
    pass


def run(presto, secrets):
    from neon import home, screens

    presto = leds.Gate(presto)  # every LED write goes through the kill switch (Home's LED button)
    d = presto.display
    ctx = Ctx()
    ctx.leds = presto
    ctx.presto, ctx.display = presto, d
    ctx.secrets = secrets
    ctx.settings = s = conf.load("/settings.yaml", DEFAULTS)
    ctx.bright_hours = dimmer.parse_hours(s["bright_hours"])
    ctx.darkness = dimmer.Darkness(s["dark_lux"], s["light_lux"])
    ctx.backlight = None  # the level last set
    ctx.fahrenheit = s["units"] == "imperial"
    ctx.pens = theme.Pens(d)
    d.set_font("bitmap8")
    ctx.net = services.Net(secrets)
    ctx.net.start()
    ctx.clock = services.Clock(s["utc_offset"], None if s["dst"] == "none" else s["dst"])
    ctx.weather = services.Weather(secrets, ctx.fahrenheit)
    ctx.room = services.Room(ctx.fahrenheit, s["temp_offset_c"])
    room_server = (
        roomhttp.Server(
            ctx.room, s["room_port"], leds=presto, rssi=ctx.net.rssi, screen=lambda: (ctx.backlight, ctx.clock.valid)
        )
        if s["room_port"]
        else None
    )
    ctx.uplink = uplink.Uplink(s["brick_feed"])  # presto-feed: Brick's pages and Weather's rooms
    ctx.pager = pager.Pager(s["alerts_url"], s["alerts_minutes"] * 60)  # presto-alerts (presto#52)
    ctx.goto = None  # a screen asks for a switch (Home's badge -> ALERTS); the loop does it
    chirp = services.Chirp(s["chirp"], s["chirp_volume"])
    card.mount()
    presto.load()  # the LED switch as it was left (on the card)
    from neon import photosync

    ctx.feed = photosync.Feed(s["photo_feed"], s["feed_minutes"] * 60)
    ctx.last_touch = time.ticks_ms()
    from neon import hue, ota, sprawl

    leds_light = str(s["leds_light"] or "").strip() if s["leds"] == "light" else ""
    last_show = 0  # the sprawl show's last frame
    ctx.hue = hue.Hue(s["ha_url"], getattr(secrets, "HA_TOKEN", ""), s["bulbs"])
    ctx.lamp_rgb = None  # None: the back LEDs are the screen's own; else the lamp's colour, or the sprawl show's (True)
    leds_floor = s["leds_floor"]
    ctx.ota_shown = False

    def ota_show(frac):
        """The update's LED show (ota.leds), bright."""
        ctx.ota_shown = True
        for i, rgb in enumerate(ota.leds(frac, time.ticks_ms())):
            presto.set_led_rgb(i, *rgb)

    ctx.ota = ota.Updater(s["ota_url"], s["ota_minutes"] * 60, show=ota_show)
    services.log("running {} ({})".format(ctx.ota.version or "unknown", ctx.ota.state.get("status", "no update yet")))

    apps = {c.name: c(ctx) for c in (screens.Weather, screens.Photos, screens.Brick, screens.Fun, screens.Lights)}
    ctx.arms = {"up": s["arm_up"], "left": s["arm_left"], "right": s["arm_right"], "down": s["arm_down"]}
    screens_by_name = dict(apps)
    screens_by_name[nav.HOME] = home.Home(ctx)
    screens_by_name[nav.ALERTS] = screens.Alerts(ctx)  # off the plus: Home's badge opens it
    plus = nav.Plus(ctx.arms, extras=(nav.ALERTS,))
    lock = ctx.kidlock = kidlock.KidLock(s["kid_lock"], s["kid_lock_seconds"], time.ticks_ms())

    touch = presto.touch
    cur = screens_by_name[nav.HOME]
    cur.enter()
    last_touch = time.ticks_ms()
    down = None  # (x0, y0, t0, last_x, last_y, two, the padlock switched)
    last_frame = time.ticks_ms()  # the first frame is drawn anyway: cur starts dirty
    last_light = 0
    frames, fps_at = 0, time.ticks_ms()
    switched_at = time.ticks_ms()

    def switch(name):
        nonlocal cur, switched_at
        t0 = switched_at = time.ticks_ms()
        plus.go(name)
        cur.exit()
        cur = screens_by_name[name]
        cur.enter()
        for cover in fx.static_frames():  # the old screen dissolves into static; the new one tunes in
            if cover < 1.0:
                draw(time.ticks_ms())
            fx.draw_static(d, ctx.pens, cover)
            presto.update()
        draw(time.ticks_ms())
        presto.update()
        cur.dirty = False
        if ctx.lamp_rgb is None:
            cur.leds(presto, time.ticks_ms())
        services.log("to %s in %d ms" % (name, time.ticks_diff(time.ticks_ms(), t0)))

    def draw(now_ms):
        cur.draw(d, now_ms)
        tab = plus.home_tab()
        if tab is not None:  # in an app: Home's arrow on the edge facing Home, one tap back
            screens_by_name[nav.HOME].edge_arrow(d, tab, now_ms)
        lock.draw(d, ctx.pens, now_ms)

    from neon import watchdog

    dog = watchdog.Watchdog()
    dog.start()  # restarts the Presto if this loop stops for 45 s
    try:
        while True:
            now = time.ticks_ms()
            dog.beat()
            chirp.tick()
            touch.poll()

            # --- touch ---
            if touch.state:
                if down is None:
                    down = [touch.x, touch.y, now, touch.x, touch.y, False, False]
                else:
                    down[3], down[4] = touch.x, touch.y
                if touch.state2:
                    down[5] = True
                last_touch = ctx.last_touch = now
                if not lock.locked:
                    lock.touched(now)  # a long hold doesn't run out the relock timer
                if lock.enabled and not down[6]:  # the kid lock: hold the padlock to switch it
                    width = lock.bar()
                    if lock.hold(down[0], down[1], down[3], down[4], time.ticks_diff(now, down[2])):
                        down[6] = True  # once per press
                        lock.release()
                        if lock.unlock(now):
                            services.log("unlocked")
                            chirp.enter_app()
                        else:  # from any screen: Home, then locked
                            if plus.current != nav.HOME:
                                switch(nav.HOME)
                            lock.lock(now)
                            services.log("locked by hand")
                            chirp.go_home()
                        cur.dirty = True  # the padlock changes color; the card says which way
                    elif lock.bar() != width:
                        cur.dirty = True  # the bar grows
            elif down is not None:
                g = nav.classify(down[3] - down[0], down[4] - down[1], time.ticks_diff(now, down[2]), down[5])
                x0, y0, switched = down[0], down[1], down[6]
                down = None
                if lock.bar():
                    cur.dirty = True  # let go early: the bar empties
                lock.release()
                if switched or lock.locked or lock.hit(x0, y0):
                    continue  # locked, touches do nothing; the padlock is only for holding
                if g == "two":
                    if plus.current != nav.HOME:
                        chirp.go_home()
                        switch(nav.HOME)
                elif g == "tap":
                    before = plus.current
                    # a button inside an edge band (Home's LED switch) is the screen's, not the band's
                    claimed = hasattr(cur, "claims") and cur.claims(x0, y0)
                    target = None if claimed else plus.tap(x0, y0, now)
                    if target is None:
                        cur.tap(x0, y0)  # not a navigation band: the app's own tap
                        if ctx.goto:  # it asked for another screen (Home's badge)
                            target, ctx.goto = ctx.goto, None
                            chirp.enter_app()
                            switch(target)
                    else:
                        plus.current = before  # switch() moves it
                        chirp.go_home() if target == nav.HOME else chirp.enter_app()
                        switch(target)
                # swipes do nothing: navigation is by taps (the user, 2026-11-03)
                continue  # react to touches before drawing

            idle = s["idle_screen"]
            # --- the kid lock: locks again when idle; locked, it rests on Home ---
            if lock.step(now):
                services.log("locked")
                if plus.current != nav.HOME:
                    switch(nav.HOME)
                cur.dirty = True
            elif lock.flash_over(now):
                cur.dirty = True  # the LOCKED / UNLOCKED card's time is up
            elif (
                lock.locked
                and plus.current not in (nav.HOME, idle)
                and time.ticks_diff(now, switched_at) > lock.relock_ms
            ):
                # a critical alert opened ALERTS while locked: back after a while (the slideshow stays)
                switch(nav.HOME)

            # --- idle: back to the resting screen ---
            if (
                time.ticks_diff(now, last_touch) > s["idle_seconds"] * 1000
                and plus.current != idle
                and idle in screens_by_name
            ):
                switch(idle)
                last_touch = now

            # --- services (between frames) ---
            ctx.net.tick(now)
            ctx.clock.sync(ctx.net)
            if ctx.weather.due(ctx.net):
                ctx.weather.fetch(ctx.clock)
                cur.dirty = True
            ctx.room.read()
            if room_server is not None:
                room_server.step(ctx.net.up, now)
            ctx.feed.step(ctx.net, last_touch)
            if ctx.pager.step(ctx.net, last_touch, now):
                cur.dirty = True
                # a new critical alert opens ALERTS by itself, once; it beeps only if chirp is on
                if ctx.pager.take_critical() and plus.current != nav.ALERTS:
                    chirp.enter_app()
                    switch(nav.ALERTS)
                elif plus.current == nav.ALERTS:
                    cur.leds(presto, now)
            ctx.ota.step(ctx.net, last_touch, now)
            if ctx.ota_shown:  # a download that didn't end in a restart: the LEDs come back
                ctx.ota_shown, ctx.lamp_rgb = False, None
                cur.leds(presto, now)
            if presto.take_changed():  # the LED switch, from Home's button or the LAN
                services.log("leds " + ("off" if presto.off else "on"))
                cur.dirty = True  # Home's button shows it
                ctx.lamp_rgb = None  # back on: the screen's own, until the lamp follower repaints
                cur.leds(presto, now)
            if time.ticks_diff(now, last_light) > 1000:
                last_light = now
                _light(ctx, presto, cur, now)
            if s["leds"] == "sprawl" and time.ticks_diff(now, last_show) >= sprawl.EVERY_MS:
                last_show = now
                ctx.lamp_rgb = True  # not the screen's own
                for i, rgb in enumerate(sprawl.frame(ctx.clock.unix_ms(now), leds.COUNT)):
                    presto.set_led_rgb(i, *rgb)
            if leds_light:
                _follow_lamp(ctx, presto, cur, now, leds_light, leds_floor)

            # --- frame ---
            if hasattr(cur, "tick"):
                cur.tick(now)
            due = cur.frame_ms is not None and time.ticks_diff(now, last_frame) >= cur.frame_ms
            if due or cur.dirty:
                draw(now)
                presto.update()
                cur.dirty = False
                last_frame = now
                frames += 1
                if cur.name == "home" and ctx.lamp_rgb is None:
                    cur.leds(presto, now)
            if time.ticks_diff(now, fps_at) > 10000:
                print(f"[neon] {cur.name} {frames * 1000 / time.ticks_diff(now, fps_at):.1f} fps")
                frames, fps_at = 0, now
            time.sleep_ms(5)
    finally:
        dog.stop()  # a crash screen, a REPL or a USB deploy: no restarts behind its back


def _light(ctx, presto, cur, now):
    minute = None
    if ctx.clock.valid:
        lt = ctx.clock.now()
        minute = lt[3] * 60 + lt[4]
    lux = ctx.room.lux if roomhttp.fresh(ctx.room, now) else None
    dark = ctx.darkness.update(lux, now)
    s = ctx.settings
    if s["dimming"]:
        level = dimmer.backlight(
            ctx.bright_hours,
            minute,
            s["night_backlight"],
            dark=dark,
            unlocked=ctx.kidlock.awake,
            awake_level=s["awake_backlight"],
        )
    else:
        level = 1.0
    if level != ctx.backlight:
        presto.set_backlight(level)
        ctx.backlight = level
        services.log("backlight %.2f" % level)
    if ctx.lamp_rgb is None and cur.name != "home":
        cur.leds(presto, now)  # the LEDs stay on in a dark room, where they show best


def _follow_lamp(ctx, presto, cur, now, light, floor):
    """The back LEDs: the lamp's colour (dark with it) whenever its state is known.
    Unknown: the screen's own."""
    ctx.hue.step(ctx.net, now)
    rgb = ctx.hue.led_rgb(light, floor)
    if rgb == ctx.lamp_rgb:
        return
    ctx.lamp_rgb = rgb
    if rgb is not None:
        _fill(presto, rgb)
    else:
        cur.leds(presto, now)


def _fill(presto, rgb):
    for i in range(7):
        presto.set_led_rgb(i, *rgb)
