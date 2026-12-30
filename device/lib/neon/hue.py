"""The Hue lights, through Home Assistant: their state, and the light app's commands.

The Presto calls Home Assistant itself, as its Presto user (HA_TOKEN in secrets.py,
from home-assistant's scripts/setup). Plain HTTP on the LAN to bricktop:8123, where
Home Assistant listens on the host's network: a ~50 ms request, not the ~3 s TLS
connect of the cluster's front door.

Which lights: every bulb on the Hue Bridge, from Home Assistant's sensor.hue_bulbs
(home-assistant's k8s_config/ha/lights.yaml), one request for all of them. Nothing is
listed here. A bulb the Bridge can't reach while it answers is "by hand": switched off
at the wall. It counts as off, and takes no command.

One light at a time, always (the user, 2026-11-19: the bulbs are set one by one and
NEVER in sync from the Presto): every command names exactly one of the Bridge's bulbs,
never a list, a room or "all" (the sensor lists no rooms), and send() refuses anything
else.

The Presto's back LEDs follow one of them (settings: leds_light): its colour, bright,
since they face away from the user; off with it. The pure parts (parse_bulbs,
led_colour, the scenes) are tested on the laptop; Hue does the I/O.
"""

import json
import time

POLL_MS = 3000
TIMEOUT_S = 12.0  # a service call waits for the Bridge
SETTLE_MS = 400  # after a command, before asking: Home Assistant hears the bulb's new state from the Bridge
LOST_AFTER = 3  # failed requests in a row before what's shown is forgotten
POLL_TIMEOUT_S = 2.0  # a state read is Home Assistant's memory (stepped: it doesn't hold up the screen)

# The app's scene keys: light.turn_on data, like brick-status's lamp.yaml, and each
# key's colour on the screen.
SCENES = (
    ("BRT", {"brightness_pct": 100, "color_temp_kelvin": 4000}, (255, 228, 190)),
    ("RLX", {"brightness_pct": 55, "color_temp_kelvin": 2700}, (255, 150, 60)),
    ("HAX", {"brightness_pct": 70, "rgb_color": [0, 255, 65]}, (0, 255, 65)),
    ("NITE", {"brightness_pct": 5, "color_temp_kelvin": 2000}, (255, 80, 0)),
)


def scene_on(light, data):
    """Whether the light is in the scene now: on, at its level (within 3 points; Home
    Assistant reports 0..255), and its colour temperature (within 150 K) or colour
    (each channel within 40: the bulb's xy comes back as a nearby rgb)."""
    if not light or not light["on"]:
        return False
    if abs(light["bri"] * 100 - data.get("brightness_pct", 100)) > 3:
        return False
    if "color_temp_kelvin" in data:
        return light["kelvin"] is not None and abs(light["kelvin"] - data["color_temp_kelvin"]) <= 150
    if "rgb_color" in data:
        return light["rgb"] is not None and all(abs(a - b) <= 40 for a, b in zip(light["rgb"], data["rgb_color"]))
    return True


# Keys in a command's data that would aim it somewhere else than its one light.
TARGET_KEYS = ("entity_id", "area_id", "device_id", "floor_id", "label_id")


def _bulb(entry):
    """One of the sensor's bulbs, as the app uses it (parse_bulbs)."""
    state, rgb = entry["state"], entry.get("rgb")
    return {
        "entity": entry["id"],
        "name": entry.get("name") or entry["id"].split(".", 1)[-1],
        "on": state == "on",
        "by_hand": state == "by_hand",
        "reach": state in ("on", "off"),
        "bri": (entry.get("level") or 0) / 100,
        "rgb": tuple(int(c) for c in rgb) if rgb and len(rgb) == 3 else None,
        "kelvin": entry.get("kelvin"),
    }


def parse_bulbs(js):
    """sensor.hue_bulbs' /api/states answer -> (whether the Bridge answers, [bulb, ...]):
    {entity, name, on, by_hand, reach (takes commands), bri 0..1, rgb, kelvin}. None
    without the sensor's attributes (Home Assistant is starting)."""
    attrs = (js or {}).get("attributes") or {}
    if "bulbs" not in attrs:
        return None
    return bool(attrs.get("bridge")), [_bulb(entry) for entry in attrs["bulbs"] or ()]


def led_colour(light, floor=0.6):
    """The lamp's colour for the Presto's LEDs, bright: they face away from the user, so
    the colour is pushed to full and its brightness runs floor..1 (a 5 % night light still
    shows). Off or unknown: dark."""
    if not light or not light["on"]:
        return (0, 0, 0)
    r, g, b = light["rgb"] or (255, 180, 107)  # no colour reported: warm white
    peak = max(r, g, b) or 1
    k = (floor + (1 - floor) * max(0.0, min(1.0, light["bri"]))) * 255 / peak
    return (min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)))


def parse_url(url):
    """'http://host:port' -> (host, port)."""
    rest = url.split("://", 1)[-1].rstrip("/")
    host, _, port = rest.partition(":")
    return host, int(port or 80)


# errno values that mean "not yet" on a non-blocking socket: EAGAIN, EINPROGRESS,
# EALREADY, ENOTCONN (lwIP's and MicroPython's numbers)
WAIT = (11, 114, 115, 107, 128)
MAX_BODY = 16384


try:  # MicroPython's wrapping ticks; plain arithmetic for the laptop's tests
    _ticks_since, _ticks_add = time.ticks_diff, time.ticks_add
except AttributeError:

    def _ticks_since(a, b):
        return a - b

    def _ticks_add(a, b):
        return a + b


def _errno(e):
    return e.args[0] if e.args else None


class Exchange:
    """One HTTP/1.0 request on a non-blocking socket, a step at a time, so the screen
    and the touch keep going while Home Assistant answers (the user, 2026-11-06: the
    blocking calls made the Lights app fiddly). step() does at most one send or recv."""

    def __init__(self, sock, addr, payload, now_ms, timeout_ms):
        self.sock = sock
        self.out = payload
        self.buf = bytearray()
        self.started = now_ms
        self.timeout_ms = timeout_ms
        sock.setblocking(False)
        try:
            sock.connect(addr)
        except OSError as e:
            if _errno(e) not in WAIT:
                raise

    def step(self, now_ms):
        """(ok, status, body) once it's done, else None. Never raises."""
        if _ticks_since(now_ms, self.started) > self.timeout_ms:
            return False, "TIMEOUT", b""
        try:
            if self.out:
                n = self.sock.send(self.out)
                if n:
                    self.out = self.out[n:]
                return None
            chunk = self.sock.recv(1024)
        except OSError as e:
            if _errno(e) in WAIT:
                return None
            return False, "NO ROUTE", b""
        if chunk is None:  # MicroPython: nothing yet
            return None
        if chunk:
            self.buf.extend(chunk)
            if len(self.buf) < MAX_BODY:
                return None
            # over the cap: answer with what's here (~200 bytes a bulb)
        top, _, rest = bytes(self.buf).partition(b"\r\n\r\n")
        status = top.split(b"\r\n", 1)[0].decode().split(" ", 1)[-1] or "NO ANSWER"  # without HTTP/1.x
        return status.split(" ", 1)[0] == "200", status, rest


class Hue:
    """The lights' state (polled while something wants it) and commands to them, one
    request at a time, each stepped between frames (Exchange); commands go first."""

    def __init__(self, url, token, sensor="sensor.hue_bulbs", sockets=None):
        self.url = url or ""
        self.token = token or ""
        self.sensor = sensor or ""  # Home Assistant's list of the Bridge's bulbs
        self.bulbs = []  # parse_bulbs()' list, in its order
        self.lights = {}  # the same bulbs, by entity
        self.bridge = None  # whether the Bridge answers; None: not known
        self.next_at = None  # poll at the first step
        self.addr = None  # resolved once: the router's DNS is slow
        self.fails = 0
        self.calls = []  # (service, entity, body, label) waiting their turn
        self.call_job = None  # the command on the wire: (service, entity, body, label, started)
        self.exchange = None  # it, or a poll
        if sockets is None:
            import socket as sockets
        self.sockets = sockets  # getaddrinfo() and socket(): the module, or the tests' fakes
        self.last = None  # (ok, status, ms, body sent, label) of the last call
        self.seq = 0  # bumped as each call finishes

    @property
    def configured(self):
        return bool(self.url and self.token and self.sensor)

    @property
    def busy(self):
        """A command waiting or on the wire."""
        return bool(self.calls) or self.call_job is not None

    def led_rgb(self, entity, floor=0.6):
        """led_colour() of entity (dark when it's off by hand), or None while its state
        isn't known."""
        light = self.lights.get(entity)
        if light is None or not (light["reach"] or light["by_hand"]):
            return None
        return led_colour(light, floor)

    def refusal(self, entity):
        """Why entity can't take a command, or None: it must be one of the Bridge's bulbs,
        alone (module docstring), and in reach."""
        if not isinstance(entity, str) or entity not in self.lights:
            return "ONE LIGHT ONLY"
        light = self.lights[entity]
        if light["by_hand"]:
            return "OFF AT SWITCH"
        return None if light["reach"] else "BRIDGE DOWN"

    def send(self, service, entity, data=None, label=None):
        """Queue light.<service> on entity, and only on it; its result lands in last (seq
        goes up). Refused (False, nothing sent) for anything but one bulb in reach."""
        label = label or "light." + service
        why = self.refusal(entity)
        if why is not None:
            self.last = (False, why, 0, b"", label)
            self.seq += 1
            print("[neon] hue: refused %s on %r: %s" % (label, entity, why))
            return False
        payload = {k: v for k, v in (data or {}).items() if k not in TARGET_KEYS}
        payload["entity_id"] = entity
        self.calls.append((service, entity, json.dumps(payload).encode(), label))
        return True

    def step(self, net, now_ms):
        """Call every pass while the app or the LEDs want the state: one small step."""
        if not self.configured or not net.up:
            return
        if self.exchange is not None:
            result = self.exchange.step(now_ms)
            if result is None:
                return
            self._finish(result, now_ms)
        if self.calls:
            service, entity, body, label = self.calls.pop(0)
            self.call_job = (service, entity, body, label, now_ms)
            self._start("POST", "/api/services/light/" + service, body, now_ms, TIMEOUT_S)
        elif self.next_at is None or _ticks_since(now_ms, self.next_at) >= 0:
            self.next_at = _ticks_add(now_ms, POLL_MS * (1 if self.fails < LOST_AFTER else 10))
            self._start("GET", "/api/states/" + self.sensor, b"", now_ms, POLL_TIMEOUT_S)

    def _start(self, method, path, body, now_ms, timeout_s):
        host, port = parse_url(self.url)
        head = "{} {} HTTP/1.0\r\nHost: {}\r\nAuthorization: Bearer {}\r\n".format(method, path, host, self.token)
        if body:
            head += "Content-Type: application/json\r\nContent-Length: %d\r\n" % len(body)
        try:
            if self.addr is None:
                self.addr = self.sockets.getaddrinfo(host, port)[0][-1]
            payload = head.encode() + b"\r\n" + body
            self.exchange = Exchange(self.sockets.socket(), self.addr, payload, now_ms, int(timeout_s * 1000))
        except Exception as e:  # deliberately wide: OSError, gaierror, a bad port's ValueError...
            self.exchange = None
            self._finish((False, "NO ROUTE", b""), now_ms, e)

    def _finish(self, result, now_ms, error=None):
        ok, status, body = result
        if self.exchange is not None:
            try:
                self.exchange.sock.close()
            except OSError:
                pass
            self.exchange = None
        self.fails = 0 if ok else self.fails + 1
        if self.fails >= LOST_AFTER:
            self.addr = None  # it may have moved
        if self.fails == LOST_AFTER:
            print("[neon] hue: {}{}".format(status, " " + repr(error) if error else ""))
        if self.call_job is None:
            self._listed(body if ok else None)
            return
        service, entity, sent, label, started = self.call_job
        self.call_job = None
        ms = _ticks_since(now_ms, started)
        self.last = (ok, status, ms, sent, label)
        self.seq += 1
        print("[neon] hue: %s %s -> %s, %d ms" % (label, entity, status, ms))
        self.next_at = _ticks_add(now_ms, SETTLE_MS)  # see what it did

    def _listed(self, body):
        """A poll's answer; None: it failed. A failed one keeps what's known until
        LOST_AFTER; an answer without a list forgets it at once (Home Assistant is starting)."""
        try:
            listed = parse_bulbs(json.loads(body)) if body is not None else None
        except (ValueError, KeyError, TypeError) as e:
            listed = None
            if self.bridge is not None:  # once, not every poll
                print("[neon] hue: bad %s answer: %r" % (self.sensor, e))
        if listed is not None:
            self.bridge, self.bulbs = listed
        elif body is not None or self.fails >= LOST_AFTER:
            self.bridge, self.bulbs = None, []
        self.lights = {bulb["entity"]: bulb for bulb in self.bulbs}
