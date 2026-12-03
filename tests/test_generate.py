"""Generation pipeline tests using fake adapters (no GPU). They exercise validation, queueing,
verified-state rules, OOM/blank-output handling, post-processing and cancellation."""
import io
import time

import pytest
from PIL import Image

from backend import app as appmod
from backend import config
from backend.models.base import GenParams, GenResult, ModelAdapter
from backend.models.manager import ModelManager


class OutOfMemoryError(RuntimeError):  # name matches torch.cuda.OutOfMemoryError
    pass


class FakeAdapter(ModelAdapter):
    id = "fake"
    name = "Fake Model"
    hf_repo = "x/fake"
    prompt_supported = True
    requirements = {"approx_download_gb": 0}
    capabilities = {
        "prompt": True, "negative_prompt": True, "motion": None, "aspect_ratios": ["16:9", "9:16"],
        "resolution_meta": {"360p": {"label": "360p"}}, "size_table": {"360p": {"16:9": (64, 36), "9:16": (36, 64)}},
        "frames": {"min": 9, "max": 25, "step": 8, "default": 17, "rule": "8n+1 between 9 and 25"},
        "fps": {"min": 4, "max": 30, "default": 8}, "steps": {"min": 2, "max": 10, "default": 4},
        "guidance": {"min": 1.0, "max": 4.0, "default": 1.0}, "low_vram_option": False,
    }
    mode = "ok"
    loads = 0

    def load(self, cache_dir, progress):
        type(self).loads += 1
        self.pipe = object()

    def generate(self, image, params, progress):
        for i in range(params.steps):
            time.sleep(0.02)
            progress(10 + i, f"step {i}")
        if type(self).mode == "oom":
            raise OutOfMemoryError("CUDA out of memory. Tried to allocate 2 GiB")
        if type(self).mode == "blank":
            frames = [Image.new("RGB", (params.width, params.height), (0, 0, 0)) for _ in range(params.num_frames)]
        else:
            frames = [Image.new("RGB", (params.width, params.height), (i * 9 % 255, 80, 160)) for i in range(params.num_frames)]
            frames[0].paste((255, 255, 255), (0, 0, 8, 8))
        return GenResult(frames=frames, fps=params.fps)


class FakeTwo(FakeAdapter):
    id = "fake2"
    name = "Fake Two"


@pytest.fixture(autouse=True)
def fake_manager(monkeypatch):
    FakeAdapter.mode = "ok"
    FakeAdapter.loads = 0
    mgr = ModelManager([FakeAdapter(), FakeTwo()])
    mgr._verified = {}
    monkeypatch.setattr(appmod, "manager", mgr)
    return mgr


def png_bytes(w=320, h=240, color=(10, 120, 200)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


FORM = dict(model_id="fake", prompt="slow push in", negative_prompt="blur", resolution="360p", aspect_ratio="16:9",
            num_frames="17", fps="8", steps="3", guidance="1.0", seed="1")


def submit(c, data=None, image=None, name="a.png"):
    return c.post("/api/generate", data={**FORM, **(data or {})}, files={"image": (name, png_bytes() if image is None else image, "image/png")})


def wait(c, job_id, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("completed", "failed", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_models_listing_marks_untested_and_lists_planned(authed):
    models = authed.get("/api/models").json()
    real = {m["id"]: m for m in models if m["implemented"]}
    assert real["fake"]["status"] == "untested" and real["fake"]["verified"] is None
    planned = [m for m in models if not m["implemented"]]
    assert {p["id"] for p in planned} >= {"wan22_ti2v5b", "ltx25", "kling3", "minimax_hailuo"}


def test_real_adapters_are_registered_with_honest_capabilities():
    mgr = ModelManager()
    ids = list(mgr.adapters)
    assert ids == ["svd_xt", "ltx_video_2b_distilled", "cogvideox_5b_i2v"]
    assert all(mgr.status(i) == "untested" for i in ids)
    ltx = mgr.adapters["ltx_video_2b_distilled"].capabilities
    assert ltx["frames"]["step"] == 8 and all(w % 32 == 0 and h % 32 == 0 for r in ltx["size_table"].values() for w, h in r.values())
    cog = mgr.adapters["cogvideox_5b_i2v"].capabilities
    assert list(cog["size_table"]["native"].values()) == [(720, 480)]  # only supported size
    assert mgr.adapters["svd_xt"].prompt_supported is False


def test_generate_success_marks_ready_and_produces_playable_video(authed):
    r = submit(authed)
    assert r.status_code == 200, r.text
    job = wait(authed, r.json()["job_id"])
    assert job["status"] == "completed", job
    assert job["output"].endswith(".mp4") and job["progress"] == 100
    models = {m["id"]: m for m in authed.get("/api/models").json()}
    assert models["fake"]["status"] == "ready" and models["fake"]["verified"]["ok"] is True
    exp, sig = appmod.auth.sign(job["output"])
    f = authed.get(f"/api/files/{job['output']}?exp={exp}&sig={sig}")
    assert f.status_code == 200 and f.headers["content-type"] == "video/mp4" and len(f.content) > 500
    meta = appmod.media.probe(config.OUTPUTS / job["output"])
    assert (meta["width"], meta["height"]) == (64, 36) and abs(meta["duration"] - 17 / 8) < 0.2


@pytest.mark.parametrize("override,fragment", [
    ({"num_frames": "16"}, "frames must be"), ({"fps": "99"}, "FPS"), ({"steps": "50"}, "steps"),
    ({"aspect_ratio": "1:1"}, "aspect ratios"), ({"resolution": "4k"}, "resolutions"),
    ({"model_id": "nope"}, "not available"), ({"guidance": "9"}, "guidance"), ({"seed": "-1"}, "seed"),
    ({"post_scale": "8k"}, "post_scale"), ({"post_seconds": "500"}, "post_seconds"),
])
def test_unsupported_settings_are_rejected_clearly(authed, override, fragment):
    r = submit(authed, override)
    assert r.status_code == 400, r.text
    assert fragment.lower() in r.json()["detail"].lower()


@pytest.mark.parametrize("payload,fragment", [
    (b"not an image at all", "not a readable image"), (b"", "empty"),
])
def test_bad_images_rejected(authed, payload, fragment):
    r = submit(authed, image=payload)
    assert r.status_code == 400 and fragment in r.json()["detail"].lower()


def test_tiny_and_oversized_images_rejected(authed):
    assert "too small" in submit(authed, image=png_bytes(32, 32)).json()["detail"]
    r = authed.post("/api/generate", data=FORM, files={"image": ("big.png", b"0" * (config.MAX_IMAGE_BYTES + 10), "image/png")})
    assert r.status_code == 413


def test_oom_is_reported_clearly_and_never_marks_ready(authed):
    FakeAdapter.mode = "oom"
    job = wait(authed, submit(authed).json()["job_id"])
    assert job["status"] == "failed" and job["error_code"] == "out_of_memory"
    assert "out of gpu memory" in job["error"].lower()
    models = {m["id"]: m for m in authed.get("/api/models").json()}
    assert models["fake"]["status"] == "failed"
    FakeAdapter.mode = "ok"  # a later success flips it to ready
    assert wait(authed, submit(authed).json()["job_id"])["status"] == "completed"
    assert {m["id"]: m for m in authed.get("/api/models").json()}["fake"]["status"] == "ready"


def test_blank_output_is_not_accepted_as_success(authed):
    FakeAdapter.mode = "blank"
    job = wait(authed, submit(authed).json()["job_id"])
    assert job["status"] == "failed" and job["error_code"] == "blank_output"
    assert {m["id"]: m for m in authed.get("/api/models").json()}["fake"]["status"] == "failed"


def test_selftest_runs_real_generation_and_sets_ready(authed):
    r = authed.post("/api/models/fake/selftest")
    assert r.status_code == 200
    job = wait(authed, r.json()["job_id"])
    assert job["status"] == "completed" and job["kind"] == "selftest"
    assert {m["id"]: m for m in authed.get("/api/models").json()}["fake"]["status"] == "ready"


def test_only_one_model_stays_loaded(authed, fake_manager):
    wait(authed, submit(authed).json()["job_id"])
    assert fake_manager.loaded_id == "fake"
    wait(authed, submit(authed, {"model_id": "fake2"}).json()["job_id"])
    assert fake_manager.loaded_id == "fake2" and not fake_manager.adapters["fake"].is_loaded()
    assert authed.post("/api/models/fake2/unload").status_code == 200 and fake_manager.loaded_id is None


def test_post_processing_scale_and_retime(authed):
    job = wait(authed, submit(authed, {"post_scale": "720p", "post_seconds": "4"}).json()["job_id"])
    assert job["status"] == "completed" and job["output"].endswith("_post.mp4")
    meta = appmod.media.probe(config.OUTPUTS / job["output"])
    assert meta["height"] == 720 and abs(meta["duration"] - 4) < 0.3


def test_queue_runs_one_at_a_time_and_queued_job_can_be_cancelled(authed):
    FakeAdapter.capabilities = {**FakeAdapter.capabilities, "steps": {"min": 2, "max": 200, "default": 4}}
    first = submit(authed, {"steps": "60"}).json()["job_id"]
    second = submit(authed).json()
    assert second["queue_position"] >= 1
    authed.post(f"/api/jobs/{second['job_id']}/cancel")
    assert wait(authed, second["job_id"])["status"] == "cancelled"
    authed.post(f"/api/jobs/{first}/cancel")
    assert wait(authed, first)["status"] in ("cancelled", "completed")


def test_prompt_note_for_models_without_prompt_support(authed, fake_manager):
    fake_manager.adapters["fake2"].prompt_supported = False
    r = submit(authed, {"model_id": "fake2"})
    assert "does not read text prompts" in r.json()["notice"]
    wait(authed, r.json()["job_id"])
