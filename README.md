# presto

The brick homelab's [Pimoroni Presto](https://shop.pimoroni.com/products/presto)
(RP2350, 4" 480x480 touchscreen, MicroPython): a desk display with a Home
screen in the middle of a plus and an app on each arm, in a Blade Runner /
Matrix neon style. Later, a photo pipeline and an upload page on the k3s
cluster feed its slideshow.

## The plus

```
              [ WEATHER ]
                   ^
  [ PHOTOS ] <  [ HOME ]  > [ BRICK ]
                   v
                [ LIGHTS ]
```

ALERTS (the pager) is off the plus: Home's ALERT sign opens it.

Navigation is by taps (swipes do nothing): each edge has a 64 px tap band.

**Kid lock** (`kid_lock: true`, on the bedside table: the user, 2026-12-02):
a small padlock sits top right on every screen: red and shut while locked,
green and open while unlocked. The Presto starts locked, on Home, and every
touch does nothing. Hold a finger on the padlock for 5 s to unlock it (the
user, 2026-12-03: the corner taps were too fiddly). The thumb hides the
corner, so while you hold, a card in the middle shows a big padlock and a bar
filling toward the switch, and then says UNLOCKED or LOCKED for 1.5 s (the
user, 2026-12-04). Unlocked, it works as below, and locks itself again (back to Home)
after `kid_lock_seconds` (60) with no touch, or at once with another 5 s hold
on the green padlock (from any screen). A new critical alert still opens
ALERTS while locked, and goes back to Home after the same time.

| Touch | Does |
| --- | --- |
| On Home, tap an edge (by its small green arrow) | opens that arm's app |
| In an app, tap the edge facing Home (its small arrow) | goes Home |
| On Home, tap the ALERT billboard on the rooftops (right of centre), lit or dark | opens ALERTS |
| In ALERTS, tap the bottom edge | goes Home |
| Two-finger tap | Home, from anywhere |
| On Home, tap LED (far lower-left corner) | switches the back LEDs off; tap again for on (struck out while off) |
| Hold the padlock (top right) for 5 s | unlocks or locks the kid lock (locking goes Home first; only with `kid_lock: true`) |
| Any other tap | the app's own action (Photos: right half next, left half previous; Home: glitch; ALERTS: an alert's summary, SILENCE 1H, back to the list) |
| No touch for `idle_seconds` | the photo slideshow (`idle_screen: photos`, 10 minutes: the user, 2026-12-11), locked or not; `idle_screen: null` stays put |

Sound is off by default (`chirp: false`); turned on, it's soft two-note
chimes with a bell envelope at `chirp_volume`.

- **Home**: a rainy city at night. Skyline with flickering windows, a neon
  BRICK sign, a flying car now and then, a neon-tube clock (12- or 24-hour)
  that glitches every 20-30 s, the date and the forecast with an animated
  icon (the room's readings are on Weather). The scene follows the forecast: rain when it
  rains, stars on a clear night, 2049 dust on a hot day.
- **Weather** (up): the weather at a glance. The conditions fill the screen (rain
  streaks, drifting snow, fog banks, storms with lightning, clouds on the wind, the
  sun's turning rays by day or the moon and stars at night) under Home's sky, with
  the temperature outside, a forecast panel (high, low, chance of rain) and every
  room on a flickering hologram panel: each indoor sensor Home Assistant has online
  (presto-feed's, as on Brick's ROOMS) plus the Presto's own. An offline sensor
  isn't listed; more than four turn in pages.
- **Photos** (left): full-resolution JPEGs from `/sd/gallery`.
- **Brick** (right): a Matrix terminal. The cluster feed isn't built yet, so
  for now it shows the Presto itself. Passive only: it never beeps or takes
  over the screen.
- **Lights** (down): `root@presto`, every bulb on the Hue Bridge, the pocket
  edition of brick1982's LIGHTS. A row each, with its colour and level: tap its
  right side to switch it, its name to pick it; the level bar and the scene
  keys (BRT, RLX, HAX, NITE) act on the picked one. More than five bulbs: four
  a page and MORE. Nothing is listed in settings: the rows come from Home
  Assistant's `sensor.hue_bulbs` (`bulbs`; home-assistant
  `k8s_config/ha/lights.yaml`), so a new bulb shows up by itself. A bulb the
  Bridge can't reach was **switched off by hand**: its row says AT SWITCH, it
  takes no command, and it comes back by itself once it has power. The app
  opens on `leds_light`, the bulb of the room the Presto is in. **One light at
  a time, never in sync** (the user, 2026-11-19): every command names exactly
  one bulb, and `hue.send` refuses a list, a room, `all` or a bulb that isn't
  on the Bridge. It talks to `ha_url` (plain HTTP on the LAN: a TLS connect
  stalls the Presto ~3 s) as Home Assistant's Presto user, `HA_TOKEN` in
  `secrets.py`.
- **ALERTS** (presto#52): the homelab's pager, from Alertmanager through
  presto-alerts (below), never the phone. What's firing, worst first: a
  severity bar (red critical, amber warning, cyan info), the name and how long
  it has been firing. Tap one for its summary and SILENCE 1H, an Alertmanager
  silence of exactly that alert for an hour, made by `presto`. ALL CLEAR when
  nothing fires, STALE when the relay hasn't answered for 15 minutes. Home
  has a rooftop billboard reading ALERT: dark tubes while all is clear, lit in
  the worst one's colour with the count while something fires (a critical one
  buzzes), dark with a faint `?` when stale. A new critical alert opens ALERTS by itself,
  once. Silent unless `chirp` is on. It asks every `alerts_minutes` (2), only
  when nobody has touched the screen for 15 s: each ask is a ~3 s TLS stall.
  `alerts_url` empty turns it off.
  (The old SIGNAL LOST screen is still `fun`.)
- **Transitions**: TV static. The old screen breaks up into noise bars and
  tear lines, and the new one tunes in as the static thins out.
- **Dimming is off** (`dimming: false`, the user, 2026-12-15: "it never works"): the
  backlight stays at full. With `dimming: true`, what follows applies.
- **Backlight by the clock, the room and the lock** (`dimmer.py`, the user,
  2026-12-02 and 2026-12-11): full brightness during `bright_hours`
  (06:00-19:00) while the room is lit. Otherwise `night_backlight` (0.02; it
  may flicker) while the kid lock is shut and at least `awake_backlight` (0.4)
  while it's unlocked. The light sensor counts the room dark at `dark_lux` (1)
  or less for 5 minutes and lit at `light_lux` (3) or more for 5 minutes, so a
  winter evening dims before 19:00. Dim until the clock has synced. `/metrics` shows both: `presto_backlight_level`
  and `presto_clock_synced`.
- **Room sensor on the LAN** (presto#8): `http://presto:8767/room.json` for Home
  Assistant (`up`, `temperature_f`, `humidity`, `pressure_hpa`, `lux`; nulls and
  `up: false` once the last reading is 5 minutes old) and `/metrics` for Prometheus
  (`presto_room_*`, `presto_wifi_rssi_dbm`: the Wi-Fi signal while connected, and
  `presto_backlight_level` / `presto_clock_synced`). Served between frames without blocking; `room_port: 0` turns it off.
- **Back LEDs** (`leds`): `sprawl` runs the cluster cases' show (`sprawl.py`, from
  brick-cicd-config's `brick_neon_leds.py`; the user, 2026-12-30): the theme's
  blue, cyan, violet and pink flowing round, two beats every 2 s, a cyan sweep
  on the minute, in step with the Sprawl workers by the clock (NTP to a few ms,
  every hour). Without their half-second glitch every 32 s. `light` follows
  `leds_light` at full saturation, dark when it's off; `screen` changes with the
  screen. Full brightness, since they face the wall: the LED button switches
  them off.
- **LED kill switch** (`leds.py`): Home's LED button, or over the LAN on the room
  sensor's port: `curl -X POST http://presto:8767/leds/off` (`/leds/on`,
  `/leds/toggle`; `GET /leds` answers `{"on": ...}`; `presto_leds_on` in `/metrics`).
  Off is off for every screen, the lamp follower and the update's show, until
  it's switched on again; a restart keeps it (`/sd/leds_off` on the card).

Style: overwatch's palette (night violet, neon magenta, cyan, amber) plus
Blade Runner's sodium amber, 2049's dust orange and the Matrix's phosphor
green. Inspiration only: all art and layouts are our own (letter-grid pixel
art in `device/lib/neon/sprites.py`, like brick-status's `tools/pixel_art.py`).

## Layout

| Path | What |
| --- | --- |
| `device/main.py` | runs on boot: sets the hostname, `Presto(full_res=True)`, the app |
| `device/lib/neon/` | the app. `app.py` loop, `home.py`, `screens.py`; pure modules (`nav`, `tz`, `conf`, `wx`, `sprites`) are tested on CPython |
| `device/lib/neon/dimmer.py` | the backlight by the clock, the light sensor and the kid lock |
| `device/lib/neon/kidlock.py` | the kid lock: the padlock hold, the relock, the padlock |
| `device/lib/neon/pager.py` | the pager's fetch, its sign's state and silence (presto#52) |
| `device/lib/neon/roomhttp.py` | `/room.json` and `/metrics` on port 8767 (presto#8) |
| `device/lib/neon/weatherfx.py` | the Weather screen's animated sky (presto#23) |
| `device/settings.yaml` | settings (flat `key: value`; read by `neon/conf.py`) |
| `tools/deploy` | copy `device/` to the Presto over USB and restart it |
| `tools/render_home.py` | draw Home to a PNG on the laptop (Pimoroni's bitmap8 in `tools/bitmap8.py`): `poetry run python tools/render_home.py home.png --alerts warning --signs '["BRICK"]'` |
| `tools/presto-photos` | iPhone HEIC/JPEG to 480x480 baseline sRGB JPEGs (the pipeline's first draft) |
| `presto_photos/` | the cluster side: upload page (`web.py`), photo converter (`worker.py`), media sorter (`sorter.py`), presto-feed, presto-alerts (`alerts.py`: the pager's `GET /alerts` and `POST /silence` in front of Alertmanager, behind `presto.brick.nozdormu.cloud`, NetworkPolicy to Alertmanager only) |
| `presto_photos/media.py` | media kinds and clean names (pure) |
| `presto_photos/devices.py` | device tags and each device's sync manifest (pure) |
| `k8s_config/` | the `presto` namespace for Argo CD; `devices.yaml` is the media device tags |
| `tests/` | pytest for the pure modules and the services |

## On the device

- `secrets.py` (on the Presto only, never in git): `WIFI_SSID`,
  `WIFI_PASSWORD`, `HA_TOKEN` for the Lights app (home-assistant's
  `scripts/setup` leaves it in `~/.config/home-assistant/presto-token` on the
  laptop: `HA_TOKEN = "..."`), for the forecast `LATITUDE` / `LONGITUDE`, and `SIGNS`: up
  to four names for Home's neon tower signs (default `("BRICK",)`), kept off
  this public repo on purpose; optionally `EMBLEM`, the sky signal's emblem on
  Home (a letter grid like `sprites.EMBLEM`: `K` dark, `.` the light; up to 30
  wide, 20 tall), for a logo that isn't ours to publish. The forecast
  is [Open-Meteo](https://open-meteo.com) (no key); its UTC offset also sets
  the clock, with `utc_offset` + `dst` in settings as the fallback.
- Pimoroni's examples and menu are kept in `/examples` on the flash; move them
  back to `/` to get the menu again.
- Deploy: close Thonny (one program per port), then `tools/deploy`. Needs
  `mpremote`.

Things that have bitten (details in homelab-context `docs/hosts.md`):

- **No fake "long ago" ticks**: `time.ticks_diff(now, -10**9)` isn't a big
  positive number. Ticks wrap at 2^30 ms, so it reads as ~20 hours *ahead*,
  and the sensor stick went unread until the Presto had been up that long. Use
  `None` for "never".
- **No `[::-1]`**: MicroPython slices only with step 1 (`NotImplementedError`
  on the device, fine in the CPython tests). Use `reversed()`.
- **`/boot.py` never runs**: the firmware freezes its own `boot.py`, which
  shadows the flash's. Start-up code goes in `main.py`.
- **`Presto()` defaults to 240x240** (pixel-doubled). Full detail needs
  `full_res=True`; Pimoroni's Photo Frame shows only a 480x480 image's
  top-left quarter.
- **mpremote stops the running app**, and the screen keeps its last frame.
  Use plain `mpremote connect` (it soft-resets first): `resume` against a
  running app stalled the USB serial more than once.
- **Reset while joined, and the next boot's Wi-Fi join fails** (status -1): the
  router turns it away for a while. `tools/deploy` disconnects first; after an
  unplug the app's retry (`neon/retry.py`) has it back in ~20-30 s.
- **Speed** (full_res): a full clear is 45 ms and a full update 24 ms, so a
  full repaint runs at about 10 fps; Home measures 9-10 fps.

## UPLINK and LIBRARY (presto#25)

The upload page has two tabs. **UPLINK** adds photos and media, and under
JUST ADDED shows only the photos added in the last 24 hours (and any still
converting), so old photos don't pile up there. **LIBRARY**
(`/#library`) shows every photo, with a tick box in each one's corner: tick
some (or SELECT ALL), then DELETE N PHOTOS, which asks first. Tapping a
photo still opens its sheet (crop, hide, delete).

The tab sends `POST /api/delete-many` with `{"ids": [...]}` (up to 500,
page-only like every change): a bad id refuses the lot, ids already gone are
skipped, and the Presto's manifest is rewritten once, after them all.

## brick1982's PHOTOS (0.24.0)

brick1982's wall panel (brick-panel) shows the same photos, but whole and in
their own shape inside a neon frame, not the Presto's 240x240 crops. So each
photo also gets `out/<id>.panel.jpg`: uncropped, fitted inside 440x600, never
scaled up. The camera's date (EXIF `DateTimeOriginal`) goes in the record as
`taken`. In `/manifest.json`, the photo's entry gets `panel`, `panel_w`,
`panel_h` and `taken` (the Presto ignores them). Photos from before 0.24.0 get
theirs from their master on the converter's next pass. With the original
expired, their EXIF is gone too, so `taken` is null and the panel shows when
they were added.

## Duplicate photos (presto#19)

A photo's id is the first 16 hex digits of its SHA-256, so its record in the
store's `meta/` (on the `presto-photos` volume) is also the record of what's
been uploaded. Before it sends a photo, the upload page hashes the file in the
browser and asks `GET /api/photos/known?sha=<64 hex>`; a photo already in the
store (on the frame, hidden, or converting) isn't sent, and the queue says
ALREADY ON THE FRAME (or IN THE STORE (HIDDEN)). The page hashes one file at a
time, so a big pick doesn't fill a phone's memory.

The server checks too, while the upload arrives: a duplicate is answered
`200 {"status": "duplicate"}` and never queued (a page that can't hash, an old
tab, a script). Counted as `photos_uploads_total{result="duplicate"}`.

- A deleted photo leaves the record, so it can be uploaded again.
- A failed one can be retried: a newer converter may manage it.
- It's the exact file: the same picture re-saved or resized is a new photo.
  Audio and video aren't checked yet (presto#47).

## Media importer (presto#39)

The upload page (presto.brick.nozdormu.cloud) takes audio and video as well as
photos. Photos go through the photo converter as before. Audio and video go
to their own volume, the media inbox (`presto-media-inbox`, 20 GB for all
uploads together, 20 GB a file), in 16 MB chunks: a film is many short
requests, each well inside the proxies' timeouts, and a dropped connection
resumes where it stopped. The sorter (`presto-media-sort`) then files each
one on bricktop's /srv/extra and the page shows where it went.

### Kinds and names

| Kind | When | Where (on the drive) |
| --- | --- | --- |
| show | a video with an episode number: `S01E02`, `1x02`, `Show - 01`, `Show Ep 01`, `Episode 01` | `/srv/extra/movies/library/<series-slug>/Show - 01 - Title.ext` (`Show - S01E02 - Title.ext` with a season) |
| movie | a video with a year: `Title (1988)`, `Title.1988.1080p...` | `/srv/extra/movies/library/movies/Title (Year).ext` |
| music | audio with artist and title tags (mutagen) | `/srv/extra/music/library/<Artist>/<Album>/NN - Title.ext` (`D-NN` on multi-disc albums; `Singles` without an album; album artist first) |
| review | anything else: no episode number and no year, a number after the year (`Birdy 1996 OVA 02`), audio without tags | `/srv/extra/movies/review/` or `/srv/extra/music/review/`, under its own name |
| photo | `.heic .heif .jpg .jpeg .png` | the photo store, as before |

Names follow the anime cleanup (2026-11-14). Release noise goes: `[Group]`
and `[hash]` tags, and everything from the first release token (`1080p`,
`x264`, `BluRay`, `WEB-DL`, `AAC`...); underscores, and dots in names without
spaces, become spaces. Characters exFAT or Samba refuse go (`:` becomes ` - `),
as do leading dots (the 480p converter skips dotfiles). Nothing is ever
overwritten: a taken name gets ` (2)`, without regard to case (exFAT ignores
it), and two videos never share a name with different extensions (their 480p
copies would both be `<name>.mp4`: brick-k8s-config#112). A copy lands as a
dotted `.part` and is renamed when complete, so the 480p converter never sees
half a file. Videos in the library get their 480p copy from brick-k8s-config's
`movies-480p` CronJob as before; review doesn't.

A video's `audio` is `dub` or `sub` when its name says so (`[English Dub]`,
`[Eng Sub]`, `subbed`), else unknown (`null`).

### Device tags

`k8s_config/devices.yaml` (the `presto-media-devices` ConfigMap; the image
carries a copy) tags each device. An unknown tag stops the page from starting.

| Tag | Means |
| --- | --- |
| `handheld` | plays video on a small screen: movies and shows, as the 480p copies |
| `640x480` | a 640x480 screen: the 480p copies |
| `medium_graphics` | plays video: movies and shows, originals |
| `high_graphics` | plays video at full size: originals (unless also `handheld`) |
| `english_audio_only` | skips videos known to be subtitled-only (`audio: sub`) |
| `music` | the music library |
| `photos_240` | the Presto's 240x240 photo frames (its own `/manifest.json`) |
| `pi4` | a Raspberry Pi 4; descriptive, no rule |

A small screen gets a video once its 480p copy exists (`waiting_for_480p`
counts the rest).

### API

| Call | Answers |
| --- | --- |
| `POST /api/media/begin` `{"filename", "bytes", "type"}` | `{"upload", "chunk", "offset": 0}`; 415 for anything but audio and video, 413 over 20 GB, 507 when the inbox is full |
| `POST /api/media/chunk?upload=&offset=` (raw body) | `{"offset"}`; 202 when complete; 409 `{"offset"}` when the server has a different count (resume from it) |
| `GET /api/media/status?upload=` | `receiving` (offset), `queued`, or the sorter's record: `filed`/`review`, kind, share, path |
| `GET /api/media/recent` | the last uploads filed, the inbox's usage and cap |
| `GET /api/media/devices` | every device, its tags, the tag vocabulary |
| `GET /api/media/sync?device=<name>` | the device's manifest: each file's `kind`, `share`, `path`, `bytes`, `mtime`, `variant`; `picked` says whether the picks narrowed it |
| `GET /api/media/catalog` | every video any device can take: `path`, `kind`, `series`, `bytes` (the 480p copy's when a device takes it), `waiting` (no 480p copy yet), `picked`, `devices` (which take it) |
| `POST /api/media/picks` `{"paths": [...]}` | saves the picks for every device (library paths from the catalog); `{"reset": true}` forgets them, so each gets everything again |

POSTs need the page's guard (same Origin and `X-Presto: 1`), like the photo
calls. A manifest's paths are relative to a Samba share's root: `movies` is
`/srv/extra/movies` (`library/...` or `480p/...`), `music` is `/srv/extra/music`. A
device pulls what it lacks or what changed (size, mtime) and removes what's
no longer listed. The sorter rebuilds the index (`library.json` in the inbox)
every 5 minutes and after each filing, so files added over Samba show up too.

### Picking what the devices hold

`/media/devices` (PICKS on the upload page) is **one list for every video
device** (the user, 2026-11-23): the handhelds and brick9000. Movies and
shows as checkboxes (a show's box ticks every episode; expand it for single
ones), a filter, pick or unpick everything shown, and the picked total. Each
device holds the picked videos its tags allow, so the Retroid still skips
subtitled-only ones (their rows say "not on retroid"). With no picks saved,
each gets everything its tags allow. Picks are saved in `picks.json` in the
inbox volume (key `all`), by each video's library path; the per-device picks
of 0.14 (one device's) became the shared list on the first start of 0.15.

The handheld follows its picks when it's plugged into the laptop (with the
`movies` share mounted at `/mnt/brick/movies`):

```bash
tools/handheld_sync.py rg476h           # what would change
tools/handheld_sync.py rg476h --apply   # copy, delete, rebuild the TV playlists
```

It only touches SD `Movies/movies` and `Movies/tv` (and the playlists in
`Movies/tv-shows`), copies pictures and subtitles beside each video, deletes
before copying, and stops if the new set won't fit. On-device syncing over
Wi-Fi is still presto#44. brick9000 (tag `video_480p`: the 480p copies,
which a Pi 4 decodes in software) reads its manifest itself and plays the
files off the movies share in RetroArch (brick-cicd-config).

Metrics: `media_uploads_total{kind,result}`, `media_sync_requests_total{device}`
(page); `media_filed_total{kind,result}`, `media_library_files{kind}`,
`media_inbox_waiting`, `media_inbox_bytes` (sorter).

## Development

```bash
poetry install
poetry run pytest
pre-commit install
tools/deploy            # Thonny disconnected
```
