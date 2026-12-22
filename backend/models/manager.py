"""Model registry, lazy loading (one model on the GPU at a time), real-test verification and OOM handling."""
import json
import shutil
import threading
import time
from pathlib import Path

from .. import config, imageprep, media
from ..jobs import now_iso
from .base import GenParams, ModelAdapter, ModelError, free_gpu_memory
from .cogvideox import CogVideoXAdapter
from .ltx import LtxAdapter
from .svd import SvdAdapter

# Listed in the Model Library for transparency, but not implemented as local adapters.
PLANNED = [
    {"id": "wan22_ti2v5b", "name": "Wan 2.2 TI2V-5B", "status": "blocked",
     "note": "Official single-GPU example needs about 24 GB VRAM; a T4 has 14.5 GB. Not enabled."},
    {"id": "ltx25", "name": "LTX-2.5", "status": "blocked",
     "note": "Component pack is about 66 GB; Kaggle has roughly 15-20 GB of working disk. Not enabled."},
    {"id": "kling3", "name": "Kling 3.0", "status": "api_needed",
     "note": "Hosted paid API. Needs an account, API key and credits. Not integrated."},
    {"id": "minimax_hailuo", "name": "MiniMax / Hailuo", "status": "api_needed",
     "note": "Hosted paid API. Needs an account, API key and credits. Not integrated."},
]


def is_oom(exc: BaseException) -> bool:
    return type(exc).__name__ == "OutOfMemoryError" or "out of memory" in str(exc).lower()


class ModelManager:
    def __init__(self, adapters: list[ModelAdapter] | None = None):
        adapters = adapters if adapters is not None else [SvdAdapter(), LtxAdapter(), CogVideoXAdapter()]
        self.adapters: dict[str, ModelAdapter] = {a.id: a for a in adapters}
        self._lock = threading.RLock()
        self.loaded_id: str | None = None
        self.load_state: dict[str, dict] = {i: {"state": "idle", "message": ""} for i in self.adapters}
        self._verified_path = config.STATE_DIR / "verified_models.json"
        self._verified = self._read_verified()

    # ---- persisted verification ------------------------------------------------
    def _read_verified(self) -> dict:
        try:
            return json.loads(self._verified_path.read_text())
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_verified(self):
        tmp = self._verified_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._verified, indent=2))
        tmp.replace(self._verified_path)

    def record_result(self, model_id: str, ok: bool, seconds: float = 0.0, error: str | None = None, params: dict | None = None):
        peak = None
        try:
            import torch
            if torch.cuda.is_available():
                peak = round(torch.cuda.max_memory_allocated() / 1024 ** 3, 2)
                torch.cuda.reset_peak_memory_stats()
        except Exception:  # noqa: BLE001
            pass
        entry = {"ok": ok, "at": now_iso(), "seconds": round(seconds, 1), "peak_vram_gb": peak, "error": error, "params": params or {}}
        if not ok and self._verified.get(model_id, {}).get("ok"):
            # keep the earlier success; just remember the latest failure
            self._verified[model_id]["last_failure"] = {"at": entry["at"], "error": error}
        else:
            self._verified[model_id] = entry
        self._write_verified()

    def status(self, model_id: str) -> str:
        v = self._verified.get(model_id)
        if v is None:
            return "untested"
        return "ready" if v.get("ok") else "failed"

    # ---- listing -------------------------------------------------------------------
    def describe(self) -> list[dict]:
        out = []
        for a in self.adapters.values():
            v = self._verified.get(a.id)
            out.append({
                "id": a.id, "name": a.name, "kind": a.kind, "implemented": True, "status": self.status(a.id),
                "loaded": self.loaded_id == a.id, "load_state": self.load_state[a.id],
                "verified": ({k: v.get(k) for k in ("ok", "at", "seconds", "peak_vram_gb", "error")} if v else None),
                "prompt_supported": a.prompt_supported, "note": a.note, "license": a.license,
                "requirements": a.requirements, "hf_repo": a.hf_repo, "capabilities": a.public_capabilities(),
            })
        for p in PLANNED:
            out.append({**p, "kind": "planned", "implemented": False, "loaded": False, "prompt_supported": True})
        return out

    def get(self, model_id: str) -> ModelAdapter:
        a = self.adapters.get(model_id)
        if not a:
            raise ModelError(f"Model '{model_id}' is not available. Choose one of: {', '.join(self.adapters)}.", "unknown_model")
        return a

    # ---- loading -----------------------------------------------------------------
    def _check_disk(self, adapter: ModelAdapter):
        config.MODEL_CACHE.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(config.MODEL_CACHE).free / 1024 ** 3
        need = adapter.requirements.get("approx_download_gb", 0) * 1.1
        cached = config.MODEL_CACHE / ("models--" + adapter.hf_repo.replace("/", "--"))
        already = (sum(p.stat().st_size for p in cached.rglob("*") if p.is_file()) / 1024 ** 3) if cached.exists() else 0
        if free + already < need:
            raise ModelError(
                f"Not enough disk space for {adapter.name}: about {need:.0f} GB needed, {free:.1f} GB free in "
                f"{config.MODEL_CACHE}. Re-run the notebook's cache-folder cell (it picks the largest disk, e.g. /kaggle/temp or /tmp).",
                "disk_space")

    def ensure_loaded(self, model_id: str, progress) -> ModelAdapter:
        adapter = self.get(model_id)
        with self._lock:
            if self.loaded_id == model_id and adapter.is_loaded():
                return adapter
            if self.loaded_id and self.loaded_id != model_id:
                prev = self.adapters[self.loaded_id]
                progress(2, f"Unloading {prev.name} to free GPU memory…")
                prev.unload()
                self.load_state[prev.id] = {"state": "idle", "message": "Unloaded"}
                self.loaded_id = None
            self.load_state[model_id] = {"state": "loading", "message": "Loading…"}
            try:
                self._check_disk(adapter)
                adapter.load(config.MODEL_CACHE, progress)
            except Exception as exc:  # noqa: BLE001
                adapter.unload()
                code = getattr(exc, "code", None) or ("out_of_memory" if is_oom(exc) else "load_failed")
                msg = str(exc) if not is_oom(exc) else "Out of GPU memory while loading the model. Unload other models or restart the Kaggle session."
                self.load_state[model_id] = {"state": "error", "message": msg[:400]}
                raise ModelError(msg, code) from exc
            self.loaded_id = model_id
            self.load_state[model_id] = {"state": "loaded", "message": "Loaded"}
            return adapter

    def unload(self, model_id: str):
        with self._lock:
            adapter = self.get(model_id)
            adapter.unload()
            if self.loaded_id == model_id:
                self.loaded_id = None
            self.load_state[model_id] = {"state": "idle", "message": "Unloaded"}

    # ---- generation ----------------------------------------------------------------
    def generate_video(self, model_id: str, image_path, params: GenParams, out_path: Path, progress, *, record: bool = True) -> dict:
        started = time.time()
        adapter = self.get(model_id)
        adapter.validate(params)
        try:
            adapter = self.ensure_loaded(model_id, progress)
            progress(10, "Preparing the image…")
            image = imageprep.prepare(image_path, params.width, params.height, "cover")
            with self._lock:  # one inference at a time on the GPU
                result = adapter.generate(image, params, progress)
        except ModelError as exc:
            if record and exc.code in ("load_failed", "checkpoint_missing", "out_of_memory", "blank_output", "no_gpu"):
                self.record_result(model_id, False, time.time() - started, str(exc))
            raise
        except Exception as exc:  # noqa: BLE001
            if type(exc).__name__ == "JobCancelled":
                free_gpu_memory()
                raise
            free_gpu_memory()
            if is_oom(exc):
                msg = ("Out of GPU memory. Try a lower resolution, fewer frames, or (CogVideoX) low-memory mode. "
                       "You can also unload the model and run again.")
                if record:
                    self.record_result(model_id, False, time.time() - started, msg)
                raise ModelError(msg, "out_of_memory") from exc
            if record:
                self.record_result(model_id, False, time.time() - started, str(exc)[:400])
            raise ModelError(f"Generation failed: {exc}"[:600], "generation_failed") from exc

        progress(94, "Encoding video…")
        if _looks_blank(result.frames):
            msg = ("The model returned a blank or near-constant video. On a T4 this is often a precision problem: "
                   "set the environment variable AI_STUDIO_DTYPE=fp16 (or bf16) and run the self-test again.")
            if record:
                self.record_result(model_id, False, time.time() - started, msg)
            raise ModelError(msg, "blank_output")
        media.write_video(result.frames, result.fps, out_path)
        seconds = time.time() - started
        if record:
            self.record_result(model_id, True, seconds, params={"w": params.width, "h": params.height, "frames": params.num_frames, "steps": params.steps})
        return {"seconds": round(seconds, 1), "frames": len(result.frames), "fps": result.fps}


def _looks_blank(frames) -> bool:
    """True when sampled frames have almost no pixel variation (all black / NaN-decoded)."""
    try:
        from PIL import ImageStat
        picks = [frames[0], frames[len(frames) // 2], frames[-1]]
        spread = 0.0
        for f in picks:
            if not hasattr(f, "convert"):
                return False
            stat = ImageStat.Stat(f.convert("L"))
            spread = max(spread, stat.stddev[0])
        return spread < 1.0
    except Exception:  # noqa: BLE001
        return False
