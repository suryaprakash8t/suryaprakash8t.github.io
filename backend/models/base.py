"""Shared types for model adapters. Adapters import torch/diffusers lazily so the backend
(and its tests) can run on machines without a GPU stack."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "3:2": (3, 2)}


class ModelError(RuntimeError):
    """Error with a machine-readable code the UI can act on."""

    def __init__(self, message: str, code: str = "model_error"):
        super().__init__(message)
        self.code = code


@dataclass
class GenParams:
    prompt: str = ""
    negative_prompt: str = ""
    width: int = 1024
    height: int = 576
    num_frames: int = 25
    fps: int = 7
    steps: int = 10
    guidance: float = 1.0
    seed: int = 42
    motion: int = 127
    low_vram: bool = False


@dataclass
class GenResult:
    frames: list
    fps: int


ProgressCb = Callable[[int, str | None], None]


class ModelAdapter:
    """Subclass and fill the class attributes, then implement load/generate/unload."""

    id: str = ""
    name: str = ""
    hf_repo: str = ""
    kind: str = "local"
    prompt_supported: bool = False
    note: str = ""
    license: dict = {}
    requirements: dict = {}
    capabilities: dict = {}

    def __init__(self):
        self.pipe = None

    # --- lifecycle -------------------------------------------------------
    def is_loaded(self) -> bool:
        return self.pipe is not None

    def load(self, cache_dir: Path, progress: ProgressCb) -> None:  # pragma: no cover - needs GPU
        raise NotImplementedError

    def unload(self) -> None:
        self.pipe = None
        _free_gpu_memory()

    def generate(self, image, params: GenParams, progress: ProgressCb) -> GenResult:  # pragma: no cover
        raise NotImplementedError

    # --- helpers ---------------------------------------------------------
    def resolve_size(self, resolution_id: str, aspect: str) -> tuple[int, int]:
        table = self.capabilities["size_table"]
        try:
            return table[resolution_id][aspect]
        except KeyError as exc:
            raise ModelError(f"{self.name} does not support {resolution_id} at {aspect}.", "unsupported_setting") from exc

    def public_capabilities(self) -> dict:
        caps = {k: v for k, v in self.capabilities.items() if k != "size_table"}
        caps["resolutions"] = [
            {"id": rid, "label": meta["label"], "note": meta.get("note", ""),
             "sizes": {a: list(s) for a, s in self.capabilities["size_table"][rid].items()}}
            for rid, meta in self.capabilities["resolution_meta"].items()
        ]
        caps.pop("resolution_meta", None)
        return caps

    def validate(self, params: GenParams):
        caps = self.capabilities
        fr = caps["frames"]
        if not (fr["min"] <= params.num_frames <= fr["max"]) or (params.num_frames - fr["min"]) % fr["step"] != 0:
            raise ModelError(f"{self.name}: frames must be {fr['rule']} (got {params.num_frames}).", "unsupported_setting")
        fp = caps["fps"]
        if not (fp["min"] <= params.fps <= fp["max"]):
            raise ModelError(f"{self.name}: FPS must be {fp['min']}-{fp['max']}.", "unsupported_setting")
        st = caps["steps"]
        if not (st["min"] <= params.steps <= st["max"]):
            raise ModelError(f"{self.name}: steps must be {st['min']}-{st['max']}.", "unsupported_setting")


def _free_gpu_memory():
    import gc
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001 - torch may be absent in tests
        pass


def free_gpu_memory():
    _free_gpu_memory()


def step_callback(progress: ProgressCb, total_steps: int, lo: int = 10, hi: int = 92):
    """Build a diffusers callback_on_step_end that reports progress and honours cancellation."""

    def _cb(pipe, step_index, timestep, callback_kwargs):
        percent = lo + (hi - lo) * (step_index + 1) / max(1, total_steps)
        progress(int(percent), f"Denoising step {step_index + 1}/{total_steps}")
        return callback_kwargs

    return _cb


def pick_dtype(torch, default: str):
    import os
    choice = os.environ.get("AI_STUDIO_DTYPE", default).lower()
    return torch.float16 if choice in ("fp16", "float16", "half") else torch.bfloat16
