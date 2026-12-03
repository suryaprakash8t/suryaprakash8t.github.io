"""AI Video Studio backend (FastAPI). Runs on Kaggle behind a Cloudflare Quick Tunnel."""
import json
import logging
import mimetypes
import os
import shutil
import threading
import time
import uuid
from pathlib import Path

import psutil
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import config, imageprep, media, postprocess, render
from .auth import AuthError, auth
from .jobs import JobCancelled, JobStore, Worker, now_iso
from .models.base import ASPECTS, GenParams, ModelError
from .models.manager import ModelManager

log = logging.getLogger("studio")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="AI Video Studio", version="3.0.0", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    CORSMiddleware, allow_origins=config.ALLOWED_ORIGINS, allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"], max_age=600)

store = JobStore()
gpu_worker = Worker(store, "gpu-worker")
export_worker = Worker(store, "export-worker")
manager = ModelManager()
started_at = time.time()
_media_cache: dict[str, dict] = {}
_media_lock = threading.Lock()


# ------------------------------------------------------------------ auth plumbing
def client_id(request: Request) -> str:
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")


def bearer(authorization: str = Header(default="")) -> str:
    return authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""


def require_auth(token: str = Depends(bearer)) -> str:
    try:
        auth.check(token)
    except AuthError as exc:
        raise HTTPException(exc.status, exc.message, headers={"WWW-Authenticate": "Bearer"}) from exc
    return token


@app.exception_handler(ModelError)
async def model_error_handler(request: Request, exc: ModelError):
    status = 400 if exc.code in ("unsupported_setting", "unknown_model") else 503 if exc.code in ("no_gpu", "disk_space") else 500
    return JSONResponse({"detail": str(exc), "code": exc.code}, status_code=status)


class LoginBody(BaseModel):
    password: str = Field(max_length=200)


@app.post("/api/auth/login")
async def login(body: LoginBody, request: Request):
    import asyncio
    client = client_id(request)
    try:
        token, ttl = auth.login(body.password, client)
    except AuthError as exc:
        if exc.status == 401:
            log.warning("Failed login from %s", client)
            await asyncio.sleep(0.6)
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        raise HTTPException(exc.status, exc.message, headers=headers) from exc
    log.info("Login OK from %s", client)
    return {"token": token, "expires_in": ttl}


@app.post("/api/auth/logout")
def logout(token: str = Depends(bearer)):
    auth.logout(token)
    return {"ok": True}


@app.get("/api/auth/session")
def session(token: str = Depends(require_auth)):
    return {"ok": True, "expires_in": auth.check(token)}


# ------------------------------------------------------------------ public health
@app.get("/api/health")
def health():
    return {"status": "ok", "time": now_iso(), "version": app.version,
            "password_configured": auth.configured(), "ffmpeg": media.have_ffmpeg()}


# ------------------------------------------------------------------ system
def gpu_info() -> list[dict]:
    try:
        import torch
        if not torch.cuda.is_available():
            return []
        out = []
        for i in range(torch.cuda.device_count()):
            p = torch.cuda.get_device_properties(i)
            out.append({"name": p.name, "vram_total_gb": round(p.total_memory / 1024 ** 3, 2),
                        "vram_allocated_gb": round(torch.cuda.memory_allocated(i) / 1024 ** 3, 2),
                        "vram_reserved_gb": round(torch.cuda.memory_reserved(i) / 1024 ** 3, 2)})
        return out
    except Exception:  # noqa: BLE001 - torch missing or driver issue
        return []


@app.get("/api/system")
def system(_: str = Depends(require_auth)):
    vm = psutil.virtual_memory()
    work = shutil.disk_usage(str(config.BASE))
    cache = shutil.disk_usage(str(config.MODEL_CACHE if config.MODEL_CACHE.exists() else config.BASE))
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.1), "ram_total_gb": round(vm.total / 1024 ** 3, 2),
        "ram_used_gb": round((vm.total - vm.available) / 1024 ** 3, 2),
        "disk_total_gb": round(work.total / 1024 ** 3, 2), "disk_free_gb": round(work.free / 1024 ** 3, 2),
        "model_cache": str(config.MODEL_CACHE), "model_cache_free_gb": round(cache.free / 1024 ** 3, 2),
        "gpus": gpu_info(), "loaded_model": manager.loaded_id, "ffmpeg": media.have_ffmpeg(),
        "queued_jobs": sum(1 for j in store.list(300) if j["status"] in ("queued", "running")),
        "uptime_seconds": int(time.time() - started_at),
    }


# ------------------------------------------------------------------ models
@app.get("/api/models")
def list_models(_: str = Depends(require_auth)):
    return manager.describe()


@app.post("/api/models/{model_id}/load")
def load_model(model_id: str, _: str = Depends(require_auth)):
    adapter = manager.get(model_id)
    job = store.create("load", model_id=model_id, label=f"Load {adapter.name}")

    def run(progress):
        manager.ensure_loaded(model_id, progress)
        return None

    gpu_worker.submit(job["job_id"], run)
    return {"job_id": job["job_id"]}


@app.post("/api/models/{model_id}/unload")
def unload_model(model_id: str, _: str = Depends(require_auth)):
    manager.unload(model_id)
    return {"ok": True}


def _selftest_params(adapter) -> tuple[GenParams, str]:
    caps = adapter.capabilities
    rid = min(caps["size_table"], key=lambda r: min(w * h for w, h in caps["size_table"][r].values()))
    aspect = caps["aspect_ratios"][0]
    w, h = caps["size_table"][rid][aspect]
    fr = caps["frames"]
    frames = fr["min"] if fr["min"] >= 14 else min(fr["max"], fr["min"] + 16)
    steps = max(caps["steps"]["min"], min(caps["steps"]["default"], 8))
    guidance = (caps["guidance"] or {}).get("default", 1.0)
    p = GenParams(prompt="a slow gentle camera push-in, soft natural light", width=w, height=h, num_frames=frames,
                  fps=caps["fps"]["default"], steps=steps, guidance=guidance, seed=1, motion=127,
                  low_vram=bool(caps.get("low_vram_option")))
    return p, f"{rid} {aspect}"


@app.post("/api/models/{model_id}/selftest")
def selftest(model_id: str, _: str = Depends(require_auth)):
    """Run one real, small generation. Only a success marks the model Ready."""
    adapter = manager.get(model_id)
    params, desc = _selftest_params(adapter)
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (768, 512), (40, 60, 110))
    d = ImageDraw.Draw(img)
    d.rectangle((60, 300, 700, 480), fill=(200, 160, 90))
    d.ellipse((520, 60, 680, 220), fill=(250, 230, 160))
    d.polygon([(60, 300), (260, 120), (460, 300)], fill=(90, 130, 90))
    src = config.UPLOADS / f"selftest_{uuid.uuid4().hex[:8]}.png"
    img.save(src)
    out_name = f"selftest_{model_id}_{uuid.uuid4().hex[:6]}.mp4"
    job = store.create("selftest", model_id=model_id, label=f"Self-test {adapter.name} ({desc})")

    def run(progress):
        manager.generate_video(model_id, src, params, config.OUTPUTS / out_name, progress)
        return out_name

    gpu_worker.submit(job["job_id"], run)
    return {"job_id": job["job_id"], "settings": desc}


# ------------------------------------------------------------------ generation
@app.post("/api/generate")
async def generate(
    image: UploadFile = File(...), model_id: str = Form(...), prompt: str = Form(""), negative_prompt: str = Form(""),
    resolution: str = Form("native"), aspect_ratio: str = Form("16:9"), num_frames: int = Form(...), fps: int = Form(...),
    steps: int = Form(...), guidance: float = Form(1.0), seed: int = Form(42), motion: int = Form(127),
    low_vram: bool = Form(False), post_scale: str = Form("none"), post_seconds: float = Form(0.0),
    _: str = Depends(require_auth),
):
    adapter = manager.get(model_id)
    caps = adapter.capabilities
    if len(prompt) > 1500 or len(negative_prompt) > 1500:
        raise HTTPException(400, "Prompt and negative prompt must be 1500 characters or fewer.")
    if aspect_ratio not in ASPECTS or aspect_ratio not in caps["aspect_ratios"]:
        raise HTTPException(400, f"{adapter.name} supports aspect ratios: {', '.join(caps['aspect_ratios'])}.")
    if resolution not in caps["size_table"]:
        raise HTTPException(400, f"{adapter.name} supports resolutions: {', '.join(caps['size_table'])}.")
    if post_scale not in postprocess.SCALE_PRESETS:
        raise HTTPException(400, "post_scale must be none, 360p, 480p or 720p.")
    if post_seconds and not (1.0 <= post_seconds <= 30.0):
        raise HTTPException(400, "post_seconds must be between 1 and 30.")
    if not (0 <= seed <= 2 ** 31 - 1):
        raise HTTPException(400, "seed must be between 0 and 2147483647.")
    g = caps.get("guidance")
    if g and not (g["min"] <= guidance <= g["max"]):
        raise HTTPException(400, f"guidance must be {g['min']}-{g['max']} for {adapter.name}.")
    m = caps.get("motion")
    if m and not (m["min"] <= motion <= m["max"]):
        raise HTTPException(400, f"motion must be {m['min']}-{m['max']}.")
    w, h = adapter.resolve_size(resolution, aspect_ratio)
    params = GenParams(prompt=prompt.strip(), negative_prompt=negative_prompt.strip(), width=w, height=h,
                       num_frames=num_frames, fps=fps, steps=steps, guidance=guidance if g else 1.0, seed=seed,
                       motion=motion, low_vram=low_vram and bool(caps.get("low_vram_option")))
    adapter.validate(params)

    content = bytearray()
    while chunk := await image.read(1024 * 1024):
        content += chunk
        if len(content) > config.MAX_IMAGE_BYTES:
            raise HTTPException(413, f"Image must be {config.MAX_IMAGE_BYTES // (1024 * 1024)} MB or smaller.")
    try:
        src_path, iw, ih = imageprep.validate_and_store(bytes(content))
    except imageprep.ImageError as exc:
        raise HTTPException(400, str(exc)) from exc

    native_name = f"gen_{uuid.uuid4().hex[:12]}.mp4"
    job = store.create(
        "generate", model_id=model_id, label=f"{adapter.name}", prompt_note=params.prompt[:200], width=w, height=h,
        num_frames=num_frames, fps=fps, steps=steps, seed=seed, post_scale=post_scale, post_seconds=post_seconds,
        input_size=[iw, ih], native_seconds=round(num_frames / fps, 2))

    def run(progress):
        info = manager.generate_video(model_id, src_path, params, config.OUTPUTS / native_name, progress)
        final = native_name
        if post_scale != "none" or post_seconds:
            progress(96, "Post-processing…")
            final = f"gen_{uuid.uuid4().hex[:12]}_post.mp4"
            postprocess.process(config.OUTPUTS / native_name, config.OUTPUTS / final, post_scale,
                                post_seconds or None, num_frames / fps)
        store.update(job["job_id"], native_output=native_name, generation_seconds=info["seconds"])
        return final

    gpu_worker.submit(job["job_id"], run)
    notice = None if adapter.prompt_supported else f"{adapter.name} does not read text prompts; your prompt is saved as a note only."
    return {"job_id": job["job_id"], "notice": notice, "size": [w, h], "queue_position": store.queue_position(job["job_id"])}


# ------------------------------------------------------------------ jobs
@app.get("/api/jobs")
def jobs_list(limit: int = 50, kind: str | None = None, _: str = Depends(require_auth)):
    return store.list(max(1, min(limit, 200)), kind)


@app.get("/api/jobs/{job_id}")
def job_get(job_id: str, _: str = Depends(require_auth)):
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found (jobs reset when the backend restarts).")
    job["queue_position"] = store.queue_position(job_id) if job["status"] == "queued" else 0
    return job


@app.post("/api/jobs/{job_id}/cancel")
def job_cancel(job_id: str, _: str = Depends(require_auth)):
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    if job["status"] == "queued":
        store.update(job_id, status="cancelled", message="Cancelled", finished_at=now_iso())
    elif job["status"] == "running":
        store.update(job_id, cancel_requested=True, message="Cancelling…")
    return {"ok": True}


# ------------------------------------------------------------------ files (signed URLs)
class SignBody(BaseModel):
    names: list[str] = Field(max_length=120)


@app.post("/api/media/sign")
def sign_urls(body: SignBody, _: str = Depends(require_auth)):
    urls = {}
    for name in body.names:
        try:
            media.locate(name)
        except (FileNotFoundError, media.MediaError):
            continue
        exp, sig = auth.sign(name)
        urls[name] = f"/api/files/{name}?exp={exp}&sig={sig}"
    return {"urls": urls}


@app.get("/api/files/{name}")
def get_file(name: str, exp: int = 0, sig: str = "", dl: int = 0):
    try:
        media.safe_name(name)
        path = media.locate(name)
    except (media.MediaError, FileNotFoundError):
        raise HTTPException(404, "File not found.")
    if not auth.verify_signature(name, exp, sig):
        raise HTTPException(403, "This link has expired. Reload the page to get a new one.")
    kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
    headers = {"Cache-Control": "private, max-age=600"}
    return FileResponse(path, media_type=kind, filename=name if dl else None,
                        content_disposition_type="attachment" if dl else "inline", headers=headers)


# ------------------------------------------------------------------ editor media + export
def _meta_path(name: str) -> Path:
    d = config.STATE_DIR / "media_meta"
    d.mkdir(exist_ok=True)
    return d / (name + ".json")


def describe_media(name: str, source: str, original: str | None = None) -> dict:
    with _media_lock:
        if name in _media_cache:
            return _media_cache[name]
    mp = _meta_path(name)
    if mp.is_file():
        try:
            data = json.loads(mp.read_text())
            with _media_lock:
                _media_cache[name] = data
            return data
        except (OSError, json.JSONDecodeError):
            pass
    path = media.locate(name)
    data = media.describe(path, original, source)
    mp.write_text(json.dumps(data))
    with _media_lock:
        _media_cache[name] = data
    return data


@app.post("/api/editor/upload")
async def editor_upload(file: UploadFile = File(...), _: str = Depends(require_auth)):
    original = os.path.basename(file.filename or "clip")
    ext = Path(original).suffix.lower()
    kind = media.kind_for_ext(ext)
    if not kind:
        raise HTTPException(400, "Unsupported file type. Use MP4/MOV/MKV/WebM, MP3/WAV/M4A/AAC/OGG/FLAC, or PNG/JPG/WebP.")
    limit = {"video": config.MAX_VIDEO_BYTES, "audio": config.MAX_AUDIO_BYTES, "image": config.MAX_EDIT_IMAGE_BYTES}[kind]
    name = f"up_{uuid.uuid4().hex[:12]}{ext}"
    dest = config.UPLOADS / name
    size = 0
    try:
        with open(dest, "wb") as fh:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"{kind.title()} files must be {limit // (1024 * 1024)} MB or smaller.")
                fh.write(chunk)
        try:
            return describe_media(name, "upload", original)
        except media.MediaError as exc:
            raise HTTPException(400, str(exc)) from exc
    except BaseException:
        dest.unlink(missing_ok=True)
        _meta_path(name).unlink(missing_ok=True)
        raise


@app.get("/api/editor/library")
def editor_library(_: str = Depends(require_auth)):
    items = []
    for folder, source in ((config.UPLOADS, "upload"), (config.OUTPUTS, "generated")):
        for p in sorted(folder.iterdir(), key=lambda q: q.stat().st_mtime, reverse=True)[:120]:
            if not p.is_file() or p.suffix.lower() not in media.ALLOWED_EXT:
                continue
            if source == "upload" and not p.name.startswith("up_"):
                continue  # internal files (generation inputs, selftests) are not library items
            if p.name.startswith("selftest_"):
                continue
            try:
                items.append(describe_media(p.name, "export" if p.name.startswith("export_") else source))
            except (media.MediaError, FileNotFoundError):
                continue
    return items


@app.delete("/api/editor/media/{name}")
def editor_delete(name: str, _: str = Depends(require_auth)):
    if not name.startswith("up_"):
        raise HTTPException(400, "Only uploaded files can be removed here.")
    try:
        path = media.locate(name)
    except (media.MediaError, FileNotFoundError):
        raise HTTPException(404, "File not found.")
    path.unlink(missing_ok=True)
    (config.THUMBS / f"{path.stem}.jpg").unlink(missing_ok=True)
    _meta_path(name).unlink(missing_ok=True)
    with _media_lock:
        _media_cache.pop(name, None)
    return {"ok": True}


class ExportBody(BaseModel):
    project: dict


@app.post("/api/editor/export")
def editor_export(body: ExportBody, _: str = Depends(require_auth)):
    try:  # validate immediately so the user gets a clear error instead of a failed job
        project = render.Project.model_validate(body.project)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, render._friendly(exc)) from exc
    job = store.create("export", label="Export timeline", duration=round(project.total_duration(), 2),
                       width=project.width, height=project.height)

    def run(progress):
        return render.export(body.project, progress)

    export_worker.submit(job["job_id"], run)
    return {"job_id": job["job_id"]}


# ------------------------------------------------------------------ housekeeping
def cleanup_old_files():
    now = time.time()
    rules = [(config.UPLOADS, config.RETENTION_HOURS_UPLOADS), (config.THUMBS, config.RETENTION_HOURS_UPLOADS),
             (config.OUTPUTS, config.RETENTION_HOURS_OUTPUTS)]
    for folder, hours in rules:
        for p in folder.iterdir():
            try:
                if p.is_file() and now - p.stat().st_mtime > hours * 3600:
                    p.unlink()
                    _meta_path(p.name).unlink(missing_ok=True)
                    with _media_lock:
                        _media_cache.pop(p.name, None)
            except OSError:
                pass


def _cleanup_loop():
    while True:
        try:
            cleanup_old_files()
        except Exception:  # noqa: BLE001
            log.exception("cleanup failed")
        time.sleep(3600)


threading.Thread(target=_cleanup_loop, name="cleanup", daemon=True).start()
