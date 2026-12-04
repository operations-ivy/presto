"""presto-photos: the pipeline, the store, and the web server over real HTTP."""

import hashlib
import io
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("pillow_heif")
pytest.importorskip("brick_observe")

from presto_photos import pipeline, web, worker  # noqa: E402
from presto_photos.store import ORIGINAL_DAYS, Store, photo_id  # noqa: E402

ADOBE = Path("/usr/share/color/icc/colord/AdobeRGB1998.icc")


def sideways(fmt="JPEG", size=(1200, 900)):
    """A landscape image stored sideways (EXIF orientation 6), left edge green:
    upright, the green edge is on top."""
    im = Image.new("RGB", size, (100, 150, 200))
    im.paste((0, 200, 0), (0, 0, size[0] // 10, size[1]))
    ex = Image.Exif()
    ex[0x0112] = 6
    b = io.BytesIO()
    im.save(b, fmt, exif=ex.tobytes(), quality=92)
    return b.getvalue()


def jpeg(size=(800, 600), colour=(120, 120, 120), icc=None):
    b = io.BytesIO()
    kw = {"icc_profile": icc} if icc else {}
    Image.new("RGB", size, colour).save(b, "JPEG", quality=95, **kw)
    return b.getvalue()


# --- pipeline ------------------------------------------------------------
@pytest.mark.parametrize("fmt", ["JPEG", "HEIF"])
def test_rotation_applied_once(fmt):
    lin, src = pipeline.decode(sideways(fmt))
    assert (src.width, src.height) == (900, 1200)  # portrait now
    top = pipeline.linear_to_srgb(lin[10, 450])
    assert top[1] > 0.6 and top[0] < 0.2  # green along the top, not the side


@pytest.mark.skipif(not ADOBE.exists(), reason="no AdobeRGB profile on this machine")
def test_icc_converted_to_srgb():
    lin, src = pipeline.decode(jpeg(colour=(100, 150, 200), icc=ADOBE.read_bytes()))
    assert "Adobe" in src.colour
    got = pipeline.linear_to_srgb(lin[300, 400]) * 255
    assert np.allclose(got, (66, 151, 203), atol=3)  # ImageMagick/LCMS reference


def test_p3_matrix_keeps_white_white():
    assert np.allclose(np.ones(3) @ pipeline.P3_TO_SRGB.T, 1.0, atol=1e-4)


def test_render_outputs():
    lin, _ = pipeline.decode(jpeg((1600, 1200)))
    r = pipeline.render(lin)
    n = pipeline.SIZE
    assert n == 240 and r.size == n and len(r.rgb565) == n * n * 2
    j = Image.open(io.BytesIO(r.jpeg))
    assert j.size == (n, n) and not j.info.get("progressive") and not j.info.get("progression")
    pv = np.asarray(Image.open(io.BytesIO(r.preview_png)))
    frame = np.frombuffer(r.rgb565, dtype=">u2").reshape(n, n)
    assert (pv == pipeline.rgb565_to_rgb8(frame)).all()  # the preview is exactly the frame


def test_dither_keeps_brightness():
    img = np.full((64, 64, 3), 0.5, dtype=np.float32)
    rgb = pipeline.rgb565_to_rgb8(pipeline.dither_rgb565(img)).astype(float) / 255
    assert abs(rgb.mean() - 0.5) < 0.01  # error diffusion: right on average, not banded


def test_auto_crop_follows_detail():
    rng = np.random.default_rng(1)
    lin = np.full((300, 900, 3), 0.2, dtype=np.float32)
    lin[:, 650:900] = rng.random((300, 250, 3))  # all the detail on the right
    cx, cy, size = pipeline.auto_crop(lin)
    assert cx > 0.6 and cy == 0.5 and size == 1.0


@pytest.mark.parametrize("crop", [(0.0, 0.0, 1.0), (1.0, 1.0, 0.3), (0.5, 0.5, 2.0)])
def test_crop_box_stays_inside(crop):
    left, top, right, bottom = pipeline.crop_box(900, 600, crop)
    assert 0 <= left < right <= 900 and 0 <= top < bottom <= 600
    assert abs((right - left) - (bottom - top)) < 1e-6


def test_garbage_rejected():
    with pytest.raises(pipeline.Rejected):
        pipeline.decode(b"not an image at all")


# --- store + worker ------------------------------------------------------
def queue(store, data, **info):
    up = store.begin_upload()
    store.upload_part(up).write_bytes(data)
    store.finish_upload(up, {"filename": "x.jpg", "bytes": len(data), **info})
    return up


def test_convert_dedupe_delete(tmp_path):
    s = Store(tmp_path)
    data = jpeg((1000, 700))
    queue(s, data)
    assert worker.tick(s) == 1
    pid = photo_id(data)
    m = s.meta(pid)
    assert m["status"] == "ready" and m["source"]["format"] == "JPEG"
    for f in (("out", pid + ".rgb565"), ("out", pid + ".jpg"), ("previews", pid + ".png"), ("masters", pid + ".jpg")):
        assert s.p(*f).exists()
    assert [p["id"] for p in json.loads(s.p("manifest.json").read_text())["photos"]] == [pid]
    queue(s, data)  # the same photo again: stored once
    worker.tick(s)
    assert len(s.photos()) == 1 and not s.pending_uploads()
    assert s.delete(pid) and not s.photos()
    assert json.loads(s.p("manifest.json").read_text())["photos"] == []


def test_rejected_upload_recorded(tmp_path):
    s = Store(tmp_path)
    queue(s, b"garbage")
    worker.tick(s)
    (m,) = s.photos()
    assert m["status"] == "failed" and "not an image" in m["error"]


def test_recrop_and_expiry(tmp_path):
    s = Store(tmp_path)
    data = jpeg((1200, 600))
    queue(s, data)
    worker.tick(s)
    pid = photo_id(data)
    m = s.meta(pid)
    m.update(crop=[0.2, 0.5, 0.6], status="recrop")
    s.save_meta(m)
    worker.tick(s)
    m = s.meta(pid)
    assert m["status"] == "ready" and m["crop_auto"] is False
    s.expire_originals(now=time.time() + ORIGINAL_DAYS * 86400 + 60)
    m = s.meta(pid)
    assert m["original"] is None and not list(s.p("originals").iterdir())
    m.update(status="recrop")  # without the original, the master is used
    s.save_meta(m)
    worker.tick(s)
    assert s.meta(pid)["status"] == "ready" and "recrop_error" not in s.meta(pid)


# --- web -----------------------------------------------------------------
@pytest.fixture
def site(tmp_path):
    s = Store(tmp_path, limit_bytes=50 << 20)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(s))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    host = "127.0.0.1:%d" % httpd.server_address[1]
    yield s, host
    httpd.shutdown()


def req(host, path, data=None, headers=None, method=None):
    r = urllib.request.Request("http://" + host + path, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def page_headers(host, **extra):
    return {"X-Presto": "1", "Origin": "http://" + host, **extra}


def test_page_and_health(site):
    _, host = site
    code, body, _ = req(host, "/")
    assert code == 200 and b"PRESTO" in body
    assert req(host, "/health")[0] == 200 and req(host, "/ready")[0] == 200
    assert b"http_server_requests_total" in req(host, "/metrics")[1]


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-Presto": "1"}, {"Origin": "http://evil.example", "X-Presto": "1"}, {"Origin": "same"}],
)
def test_changes_only_from_the_page(site, headers):
    _, host = site
    if headers.get("Origin") == "same":
        headers = {"Origin": "http://" + host}  # right origin, but no X-Presto (a cross-site form can't add it)
    code, _, _ = req(host, "/api/upload", data=jpeg(), headers=headers)
    assert code == 403


def test_upload_to_presto_files(site):
    s, host = site
    data = jpeg((900, 900), (200, 40, 90))
    code, body, _ = req(host, "/api/upload", data=data,
                        headers=page_headers(host, **{"X-Filename": "IMG_0001.JPG", "Content-Type": "image/jpeg",
                                                      "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0)"}))
    assert code == 202
    worker.tick(s)
    pid = photo_id(data)
    lib = json.loads(req(host, "/api/photos")[1])
    (p,) = lib["photos"]
    assert p["id"] == pid and p["upload"]["device"] == "iPhone" and p["downgraded"] is True
    man = json.loads(req(host, "/manifest.json")[1])
    assert man["photos"][0]["rgb565"].startswith(f"/photo/{pid}.rgb565?v=")
    code, frame, h = req(host, f"/photo/{pid}.rgb565")
    assert code == 200 and len(frame) == 240 * 240 * 2 and "immutable" in h["Cache-Control"]
    assert req(host, f"/preview?id={pid}")[2]["Content-Type"] == "image/png"
    assert req(host, f"/photo/{'0' * 16}.jpg")[0] == 404
    code, panel, h = req(host, man["photos"][0]["panel"])  # brick1982's copy
    assert code == 200 and h["Content-Type"] == "image/jpeg" and "immutable" in h["Cache-Control"]
    assert Image.open(io.BytesIO(panel)).size == (440, 440)
    assert req(host, "/preview?id=../../etc/passwd")[0] == 400


def test_crop_hide_delete(site):
    s, host = site
    data = jpeg((1000, 600))
    req(host, "/api/upload", data=data, headers=page_headers(host))
    worker.tick(s)
    pid = photo_id(data)
    post = lambda path, obj: req(host, path, data=json.dumps(obj).encode(), headers=page_headers(host))  # noqa: E731
    assert post(f"/api/crop?id={pid}", {"crop": [0.5, 0.5, 7]})[0] == 400
    assert post(f"/api/crop?id={pid}", {"crop": [0.3, 0.5, 0.8]})[0] == 202
    worker.tick(s)
    assert s.meta(pid)["crop_auto"] is False
    assert post(f"/api/hide?id={pid}", {"hidden": True})[0] == 200
    assert json.loads(req(host, "/manifest.json")[1])["photos"] == []
    assert post(f"/api/delete?id={pid}", {})[0] == 200
    assert s.meta(pid) is None


def converted(s, host, n):
    """n photos uploaded through the page and converted; their ids."""
    datas = [jpeg((700, 700), (40 * i, 90, 200)) for i in range(n)]
    for data in datas:
        req(host, "/api/upload", data=data, headers=page_headers(host))
    worker.tick(s)
    return [photo_id(d) for d in datas]


def test_delete_many_writes_the_manifest_once(tmp_path, monkeypatch):
    s = Store(tmp_path)
    datas = [jpeg((700, 700), (60 * i, 90, 200)) for i in range(3)]
    for data in datas:
        queue(s, data)
    worker.tick(s)
    a, b, c = (photo_id(d) for d in datas)
    writes = []
    real = s.write_manifest
    monkeypatch.setattr(s, "write_manifest", lambda: writes.append(1) or real())
    assert s.delete_many([a, c, a, "0" * 16]) == [a, c]  # repeats and strangers skipped
    assert writes == [1]
    assert [p["id"] for p in s.photos()] == [b]
    assert [p["id"] for p in json.loads(s.p("manifest.json").read_text())["photos"]] == [b]
    assert not s.p("previews", a + ".png").exists() and not s.p("masters", c + ".jpg").exists()
    assert s.delete_many(["0" * 16]) == [] and writes == [1]  # nothing gone: no rewrite


def test_library_delete_many(site):
    s, host = site
    a, b, c = converted(s, host, 3)
    body = json.dumps({"ids": [a, b]}).encode()
    assert req(host, "/api/delete-many", data=body, headers={"X-Presto": "1"})[0] == 403  # not from the page
    code, out, _ = req(host, "/api/delete-many", data=body, headers=page_headers(host))
    assert code == 200 and json.loads(out) == {"deleted": [a, b]}
    assert [p["id"] for p in s.photos()] == [c]
    code, _, _ = req(host, "/api/delete-many", data=json.dumps([c]).encode(), headers=page_headers(host))
    assert code == 400 and s.meta(c)  # a JSON list, not an object: refused, not a crash


@pytest.mark.parametrize("ids", [
    pytest.param([], id="none"),
    pytest.param("abc", id="not-a-list"),
    pytest.param(["../../etc/passwd"], id="bad-id"),
    pytest.param(["a" * 16, 7], id="not-a-string"),
    pytest.param(["a" * 16] * (web.MAX_DELETE + 1), id="too-many"),
])
def test_library_delete_many_refuses(site, ids):
    s, host = site
    (keep,) = converted(s, host, 1)
    if isinstance(ids, list) and ids:
        ids = [*ids, keep]  # a good id beside the bad ones
    code, _, _ = req(host, "/api/delete-many", data=json.dumps({"ids": ids}).encode(), headers=page_headers(host))
    assert code == 400 and s.meta(keep)  # all or nothing: the good id is kept too


def test_limits(site, monkeypatch):
    s, host = site
    monkeypatch.setattr(web, "MAX_UPLOAD", 1000)
    assert req(host, "/api/upload", data=b"x" * 2000, headers=page_headers(host))[0] == 413
    monkeypatch.setattr(web, "MAX_UPLOAD", 60 << 20)
    s.limit = 10
    assert req(host, "/api/upload", data=b"x" * 2000, headers=page_headers(host))[0] == 507


@pytest.mark.parametrize(
    "fmt,info,want",
    [
        ("MPO", {"device": "iPhone", "filename": "IMG_1189.jpeg"}, True),  # what Safari really sent
        ("JPEG", {"device": "unknown", "filename": "IMG_0001.jpeg"}, True),
        ("JPEG", {"device": "Mac", "filename": "IMG_0001.JPG"}, False),  # a camera JPEG
        ("HEIF", {"device": "iPhone", "filename": "IMG_0001.HEIC"}, False),
    ],
)
def test_transcoded(fmt, info, want):
    assert worker.transcoded(fmt, info) is want


# --- memory --------------------------------------------------------------
def test_linear_lut_matches_the_curve():
    codes = np.arange(256, dtype=np.float32) / np.float32(255.0)
    assert (pipeline._LINEAR_LUT == pipeline.srgb_to_linear(codes)).all()


@pytest.mark.parametrize("crop", [(0.5, 0.5, 1.0), (0.3, 0.4, 0.5), (0.0, 1.0, 0.2), (1.0, 0.0, 0.07)])
def test_resize_reads_only_the_crop(crop):
    """Resizing a copy of just the crop's region gives the same pixels as the whole image."""
    lin = np.random.default_rng(2).random((900, 1400, 3), dtype=np.float32)
    box = pipeline.crop_box(1400, 900, crop)
    whole = []
    for c in range(3):
        f = Image.fromarray(np.ascontiguousarray(lin[..., c]), "F")
        whole.append(np.asarray(f.resize((480, 480), Image.LANCZOS, box=box, reducing_gap=3.0)))
    assert np.abs(np.clip(np.stack(whole, -1), 0, 1) - pipeline.resize_linear(lin, box, 480)).max() < 1e-3


def test_upload_that_kills_the_converter_is_given_up(tmp_path):
    s = Store(tmp_path)
    data = jpeg((800, 600))
    up = queue(s, data)
    for _ in range(worker.MAX_ATTEMPTS):  # each attempt died mid-conversion (OOM): counted, not finished
        s.note_attempt(up)
    worker.tick(s)
    (m,) = s.photos()
    assert m["status"] == "failed" and "gave up" in m["error"] and not s.pending_uploads()


# --- the Presto's sync ---------------------------------------------------
def test_manifest_rev_changes_on_recrop(tmp_path):
    s = Store(tmp_path)
    data = jpeg((1200, 600))
    queue(s, data)
    worker.tick(s)
    (p,) = s.write_manifest()["photos"]
    assert p["rgb565"] == f"/photo/{p['id']}.rgb565?v={p['rev']}"
    m = s.meta(p["id"])
    m.update(crop=[0.2, 0.5, 0.6], status="recrop", converted=p["rev"] - 5)
    s.save_meta(m)
    time.sleep(1.1)  # revs are whole seconds
    worker.tick(s)
    (q,) = s.write_manifest()["photos"]
    assert q["rev"] > p["rev"] and q["rgb565"] != p["rgb565"]


def test_old_480_photos_redone_at_240(tmp_path):
    s = Store(tmp_path)
    data = jpeg((1200, 600))
    queue(s, data)
    worker.tick(s)
    (p,) = s.write_manifest()["photos"]
    assert p["size"] == 240
    m = s.meta(p["id"])  # make it look like a photo from before 240: no size, older
    del m["size"]
    auto_crop = m["crop"]
    s.save_meta(m)
    assert s.write_manifest()["photos"][0]["size"] == 480
    s.expire_originals(now=time.time() + ORIGINAL_DAYS * 86400 + 60)  # from the master, then
    time.sleep(1.1)  # revs are whole seconds
    assert worker.tick(s) == 1
    m = s.meta(p["id"])
    assert m["size"] == 240 and m["crop"] == auto_crop and m["crop_auto"] is True  # still the automatic crop
    assert len(s.p("out", p["id"] + ".rgb565").read_bytes()) == 240 * 240 * 2
    (q,) = json.loads(s.p("manifest.json").read_text())["photos"]
    assert q["size"] == 240 and q["rev"] > p["rev"]  # a new rev: the Presto fetches it again
    assert worker.tick(s) == 0  # done once


def test_presto_reports_what_it_shows(site):
    s, host = site
    data = jpeg((700, 700))
    req(host, "/api/upload", data=data, headers=page_headers(host))
    worker.tick(s)
    pid = photo_id(data)
    assert json.loads(req(host, "/api/photos")[1])["showing"] is None
    assert req(host, f"/api/showing?id={pid}", data=b"{}")[0] == 403  # only with the page's headers
    assert req(host, f"/api/showing?id={pid}", data=b"{}", headers=page_headers(host))[0] == 200
    assert json.loads(req(host, "/api/photos")[1])["showing"] == pid
    assert req(host, f"/api/showing?id={'0' * 16}", data=b"{}", headers=page_headers(host))[0] == 404
    m = json.loads(req(host, "/manifest.json")[1])["photos"][0]
    code, frame, _ = req(host, m["rgb565"])  # the ?v= URL serves the frame
    assert code == 200 and len(frame) == 240 * 240 * 2


def test_serves_the_device_manifest_and_bundle(tmp_path):
    from presto_photos import device

    (tmp_path / "dev" / "lib").mkdir(parents=True)
    (tmp_path / "dev" / "lib" / "a.py").write_text("x = 1\n")
    (tmp_path / "dev" / "main.py").write_text("boot\n")
    rel = device.load(tmp_path / "dev")
    handler = web.make_handler(Store(tmp_path / "s", limit_bytes=1 << 20), rel)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        host = "127.0.0.1:%d" % httpd.server_address[1]
        try:
            code, body, _ = req(host, "/device/manifest.json")
            assert code == 200
            assert json.loads(body) == rel.manifest()
            assert [f["path"] for f in rel.manifest()["files"]] == ["lib/a.py"]  # main.py is never served
            code, body, h = req(host, "/device/bundle")
            assert code == 200
            assert body == rel.bundle()
            assert h["Content-Type"] == "application/octet-stream"
        finally:
            httpd.shutdown()


def test_no_device_code_is_a_404(site):
    s, host = site
    assert req(host, "/device/manifest.json")[0] == 404


# --- dupe check (presto#19) -----------------------------------------------
def test_known_asks_before_an_upload(site):
    s, host = site
    data = jpeg((700, 700), (10, 200, 60))
    sha = hashlib.sha256(data).hexdigest()

    def known():
        return json.loads(req(host, f"/api/photos/known?sha={sha}")[1])

    assert known() == {"known": False}
    req(host, "/api/upload", data=data, headers=page_headers(host))
    worker.tick(s)
    assert known() == {"known": True, "id": sha[:16], "status": "ready", "hidden": False}
    s.delete(sha[:16])
    assert known() == {"known": False}  # deleted: it can come back
    metrics = req(host, "/metrics")[1].decode()
    assert 'route="/api/photos/known"' in metrics  # its own route in the metrics, not "other"


@pytest.mark.parametrize("sha", ["", "abc", "g" * 64, "A" * 64, "0" * 63])
def test_known_needs_a_whole_sha(site, sha):
    _, host = site
    assert req(host, f"/api/photos/known?sha={sha}")[0] == 400


def test_duplicate_upload_is_not_queued(site):
    s, host = site
    data = jpeg((640, 480))
    assert req(host, "/api/upload", data=data, headers=page_headers(host))[0] == 202
    worker.tick(s)
    code, body, _ = req(host, "/api/upload", data=data, headers=page_headers(host))
    assert code == 200
    assert json.loads(body) == {"id": photo_id(data), "status": "duplicate", "hidden": False}
    assert not s.pending_uploads() and not list(s.p("inbox").iterdir())


def test_a_failed_photo_is_not_known(tmp_path):
    s = Store(tmp_path)
    s.save_meta({"id": "0" * 16, "status": "failed"})
    s.save_meta({"id": "1" * 16, "status": "converting"})
    assert s.known("0" * 16) is None and s.known("1" * 16)["status"] == "converting"


# --- brick1982's PHOTOS: the whole photo, its own shape -------------------
def dated(size, when="2019:07:04 18:30:00", fmt="JPEG"):
    """A photo the camera dated (EXIF DateTimeOriginal)."""
    ex = Image.Exif()
    ex.get_ifd(pipeline.EXIF_IFD)[pipeline.DATE_TIME_ORIGINAL] = when
    b = io.BytesIO()
    Image.new("RGB", size, (90, 120, 160)).save(b, fmt, exif=ex.tobytes(), quality=92)
    return b.getvalue()


@pytest.mark.parametrize(("size", "want"), [
    ((4032, 3024), (440, 330)),  # landscape: as wide as the frame
    ((3024, 4032), (440, 587)),  # portrait: as wide as the frame, under its height
    ((1000, 3000), (200, 600)),  # a tall panorama: as tall as the frame
    ((300, 200), (300, 200)),  # small: never scaled up
])
def test_the_panel_copy_keeps_the_shape(size, want):
    lin, _ = pipeline.decode(jpeg(size))
    p = pipeline.panel(lin)
    assert (p.width, p.height) == want
    assert Image.open(io.BytesIO(p.jpeg)).size == want  # the record says the file's size


@pytest.mark.parametrize("fmt", ["JPEG", "HEIF"])
def test_taken_from_exif(fmt):
    assert pipeline.decode(dated((400, 300), fmt=fmt))[1].taken == "2019-07-04"


@pytest.mark.parametrize("when", ["0000:00:00 00:00:00", "2019:13:45 10:00:00", "yesterday"])
def test_no_date_unless_a_real_one(when):
    assert pipeline.decode(dated((400, 300), when))[1].taken is None  # unset in the camera, impossible, junk


def test_no_exif_no_date():
    assert pipeline.decode(jpeg())[1].taken is None


def test_a_new_photo_gets_its_panel_copy(tmp_path):
    s = Store(tmp_path)
    data = dated((1600, 900))
    queue(s, data)
    worker.tick(s)
    pid = photo_id(data)
    (p,) = s.write_manifest()["photos"]
    assert p["panel"] == f"/photo/{pid}.panel.jpg?v={p['rev']}"
    assert (p["panel_w"], p["panel_h"], p["taken"]) == (440, 248, "2019-07-04")
    assert s.delete(pid) and not s.p("out", pid + ".panel.jpg").exists()


def test_older_photos_get_theirs_from_the_master(tmp_path):
    s = Store(tmp_path)
    data = dated((900, 1600))
    queue(s, data)
    worker.tick(s)
    pid = photo_id(data)
    m = s.meta(pid)  # a photo from before the copies, its original expired
    del m["panel"], m["taken"]
    s.save_meta(m)
    s.p("out", pid + ".panel.jpg").unlink()
    s.expire_originals(now=time.time() + ORIGINAL_DAYS * 86400 + 60)
    assert "panel" not in s.write_manifest()["photos"][0]  # the Presto's part as before
    assert worker.tick(s) == 1
    (p,) = json.loads(s.p("manifest.json").read_text())["photos"]
    assert (p["panel_w"], p["panel_h"]) == (338, 600)
    assert p["taken"] is None  # the master has no EXIF: the page shows `added`
    assert worker.tick(s) == 0  # made once
