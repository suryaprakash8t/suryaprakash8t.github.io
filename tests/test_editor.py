"""Editor upload, signed media URLs, and the FFmpeg timeline export (real FFmpeg, synthetic media)."""
import subprocess
import time

import pytest

from backend import app as appmod
from backend import config, media, render


def px(path, t, x, y):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf",
                        f"crop=1:1:{x}:{y},format=rgb24", "-f", "rawvideo", "-"], capture_output=True)
    return tuple(r.stdout[:3])


def run_export(c, project, timeout=60):
    r = c.post("/api/editor/export", json={"project": project})
    assert r.status_code == 200, r.text
    jid = r.json()["job_id"]
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] in ("completed", "failed"):
            return j
        time.sleep(0.2)
    raise AssertionError("export timed out")


def test_upload_describes_media_and_makes_thumbnail(upload):
    v = upload("red.mp4")
    assert v["kind"] == "video" and v["has_audio"] and (v["width"], v["height"]) == (640, 360) and abs(v["duration"] - 4) < 0.2
    assert v["thumb"] and (config.THUMBS / v["thumb"]).is_file()
    a = upload("music.mp3")
    assert a["kind"] == "audio" and a["thumb"] is None and not a["has_video"]
    i = upload("green.png")
    assert i["kind"] == "image" and i["thumb"]


def test_upload_rejects_bad_files(authed, media_dir):
    for name, code in (("notes.txt", 400), ("garbage.mp4", 400)):
        with open(media_dir / name, "rb") as fh:
            r = authed.post("/api/editor/upload", files={"file": (name, fh, "application/octet-stream")})
        assert r.status_code == code, name
    assert not [p for p in config.UPLOADS.glob("up_garbage*")]  # nothing left behind


def test_library_lists_uploads_and_delete_removes(authed, upload):
    v = upload("blue.mp4")
    ids = [m["id"] for m in authed.get("/api/editor/library").json()]
    assert v["id"] in ids
    assert authed.delete(f"/api/editor/media/{v['id']}").status_code == 200
    assert v["id"] not in [m["id"] for m in authed.get("/api/editor/library").json()]
    assert authed.delete("/api/editor/media/gen_abc.mp4").status_code == 400


def test_signed_urls_play_download_and_expire(authed, upload):
    v = upload("red.mp4")
    urls = authed.post("/api/media/sign", json={"names": [v["id"], "missing.mp4", "../etc/passwd"]}).json()["urls"]
    assert list(urls) == [v["id"]]
    ok = authed.get(urls[v["id"]])
    assert ok.status_code == 200 and ok.headers["content-type"] == "video/mp4"
    rng = authed.get(urls[v["id"]], headers={"Range": "bytes=0-99"})
    assert rng.status_code == 206 and len(rng.content) == 100
    dl = authed.get(urls[v["id"]] + "&dl=1")
    assert "attachment" in dl.headers["content-disposition"]
    exp, sig = appmod.auth.sign(v["id"], ttl=-5)
    assert authed.get(f"/api/files/{v['id']}?exp={exp}&sig={sig}").status_code == 403
    assert authed.get(f"/api/files/{v['id']}?exp=9999999999&sig=bad").status_code == 403
    exp, sig = appmod.auth.sign(v["id"])
    other = upload("blue.mp4")["id"]
    assert authed.get(f"/api/files/{other}?exp={exp}&sig={sig}").status_code == 403  # signature is per file


@pytest.mark.parametrize("name", ["../x.mp4", "..%2fx.mp4", "a/b.mp4", ".hidden.mp4", "x.exe", "a" * 150 + ".mp4"])
def test_path_traversal_and_bad_names_never_serve(client, name):
    r = client.get(f"/api/files/{name}?exp=9999999999&sig=x")
    assert r.status_code in (404, 403, 405, 422)


def clip(**kw):
    base = dict(id="c", type="video", track="V1", start=0, duration=2)
    base.update(kw)
    return base


def test_export_crossfade_text_pip_and_audio(authed, upload):
    red, blue, green, music = (upload(n)["id"] for n in ("red.mp4", "blue.mp4", "green.png", "music.mp3"))
    project = {"width": 1280, "height": 720, "fps": 30, "clips": [
        clip(id="a", src=red, duration=3, fade_out=1),
        clip(id="b", src=blue, start=2, duration=3, fade_in=1),
        clip(id="p", type="image", track="V2", src=green, start=1, duration=2, scale=0.3, x=0.35, y=-0.3),
        clip(id="t", type="text", track="T1", start=0.5, duration=3, text="Hi: 100% 'x'", bg_color="#000000"),
        clip(id="m", type="audio", track="A1", src=music, start=1, duration=3, volume=0.5, fade_out=1)]}
    job = run_export(authed, project)
    assert job["status"] == "completed", job
    out = config.OUTPUTS / job["output"]
    meta = media.probe(out)
    assert (meta["width"], meta["height"]) == (1280, 720) and abs(meta["duration"] - 5) < 0.15 and meta["has_audio"]
    assert px(out, 0.2, 640, 360)[0] > 240 and px(out, 0.2, 640, 360)[2] < 10  # red
    mid = px(out, 2.5, 640, 100)
    assert mid[0] > 30 and mid[2] > 60  # crossfade: red + blue mixed
    assert px(out, 4.5, 640, 360)[2] > 240  # blue
    assert px(out, 1.5, 1100, 100)[1] > 100 and px(out, 1.5, 1100, 100)[0] < 20  # green PiP
    assert px(out, 3.8, 1100, 100)[2] > 240  # PiP gone after it ends


def test_export_crop_cover_speed_and_audio_from_video(authed, upload):
    red = upload("red.mp4")["id"]
    project = {"width": 640, "height": 640, "fps": 25, "clips": [
        clip(src=red, duration=1, speed=2, in_point=0.5, fit="cover", crop={"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}, volume=0.8)]}
    job = run_export(authed, project)
    assert job["status"] == "completed", job
    meta = media.probe(config.OUTPUTS / job["output"])
    assert (meta["width"], meta["height"]) == (640, 640) and meta["has_audio"] and abs(meta["duration"] - 1) < 0.15


def test_export_always_has_an_audio_track(authed, upload):
    blue = upload("blue.mp4")["id"]  # silent source
    job = run_export(authed, {"width": 640, "height": 360, "fps": 24, "clips": [clip(src=blue, duration=1)]})
    assert job["status"] == "completed" and media.probe(config.OUTPUTS / job["output"])["has_audio"]


@pytest.mark.parametrize("mutate,fragment", [
    (lambda p: p.update(clips=[]), "empty"),
    (lambda p: p["clips"][0].update(track="A1"), "cannot be placed"),
    (lambda p: p["clips"][0].update(duration=0), "duration"),
    (lambda p: p["clips"][0].update(start=-1), "start"),
    (lambda p: p["clips"][0].update(speed=9), "speed"),
    (lambda p: p["clips"][0].update(crop={"x": 0.8, "y": 0, "w": 0.5, "h": 1}), "crop"),
    (lambda p: p.update(width=3840, height=2160), "width"),
    (lambda p: p.update(width=1281), "even"),
    (lambda p: p["clips"].append(clip(id="t", type="text", track="T1", text="x", color="red")), "colours"),
    (lambda p: p["clips"].append(clip(id="t", type="text", track="T1", text="  ")), "text"),
    (lambda p: p["clips"].append(clip(id="z", src=None)), "source"),
])
def test_export_validation_errors_are_clear(authed, upload, mutate, fragment):
    project = {"width": 640, "height": 360, "fps": 30, "clips": [clip(src=upload("blue.mp4")["id"])]}
    mutate(project)
    r = authed.post("/api/editor/export", json={"project": project})
    assert r.status_code == 400 and fragment in r.json()["detail"].lower(), r.text


def test_export_fails_cleanly_for_missing_or_short_sources(authed, upload):
    r = run_export(authed, {"width": 640, "height": 360, "fps": 30, "clips": [clip(src="up_doesnotexist.mp4")]})
    assert r["status"] == "failed" and "not found" in r["error"].lower()
    blue = upload("blue.mp4")["id"]
    r = run_export(authed, {"width": 640, "height": 360, "fps": 30, "clips": [clip(src=blue, in_point=3, duration=5)]})
    assert r["status"] == "failed" and "footage" in r["error"].lower()
    music = upload("music.mp3")["id"]
    r = run_export(authed, {"width": 640, "height": 360, "fps": 30, "clips": [clip(src=music)]})
    assert r["status"] == "failed" and "no picture" in r["error"].lower()
    assert not list(config.OUTPUTS.glob("export_*.part"))


def test_export_cannot_reference_arbitrary_paths(authed):
    for bad in ("/etc/passwd", "../../etc/passwd", "up_x/../../etc/passwd.mp4"):
        r = run_export(authed, {"width": 640, "height": 360, "fps": 30, "clips": [clip(src=bad)]})
        assert r["status"] == "failed" and "not found" in r["error"].lower()
