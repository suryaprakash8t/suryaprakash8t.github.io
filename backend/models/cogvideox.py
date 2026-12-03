from pathlib import Path

from .base import GenParams, GenResult, ModelAdapter, ModelError, ProgressCb, free_gpu_memory, pick_dtype, step_callback

REPO = "zai-org/CogVideoX-5b-I2V"


class CogVideoXAdapter(ModelAdapter):
    id = "cogvideox_5b_i2v"
    name = "CogVideoX 5B Image-to-Video"
    hf_repo = REPO
    prompt_supported = True
    note = ("Prompt-guided image-to-video at its one native size: 720×480, 49 frames at 8 fps (about 6 s). "
            "Other sizes are not supported by the model. It is heavy: expect very slow generation on a T4 "
            "(low-memory mode uses sequential CPU offload). Untested until you run the self-test.")
    license = {"name": "CogVideoX License", "commercial": "verify",
               "note": "Read the licence in the model repository before using outputs commercially; its terms were not verified here."}
    requirements = {"min_vram_gb": 12, "approx_download_gb": 21, "dtype": "bf16"}
    capabilities = {
        "prompt": True, "negative_prompt": True, "motion": None,
        "aspect_ratios": ["3:2"],
        "resolution_meta": {"native": {"label": "480p native (720×480)", "note": "The only size this model supports."}},
        "size_table": {"native": {"3:2": (720, 480)}},
        "frames": {"min": 17, "max": 49, "step": 8, "default": 49, "rule": "17, 25, 33, 41 or 49"},
        "fps": {"min": 6, "max": 16, "default": 8},
        "steps": {"min": 10, "max": 50, "default": 30},
        "guidance": {"min": 1.0, "max": 12.0, "default": 6.0}, "low_vram_option": True,
    }

    def load(self, cache_dir: Path, progress: ProgressCb) -> None:
        import torch
        from diffusers import CogVideoXImageToVideoPipeline
        if not torch.cuda.is_available():
            raise ModelError("A CUDA GPU is required. In Kaggle Settings choose GPU T4 x2.", "no_gpu")
        dtype = pick_dtype(torch, "bf16")
        progress(5, "Downloading CogVideoX-5B-I2V (about 21 GB on the first run)…")
        pipe = CogVideoXImageToVideoPipeline.from_pretrained(REPO, torch_dtype=dtype, cache_dir=str(cache_dir))
        pipe.vae.enable_slicing()
        pipe.vae.enable_tiling()
        self.pipe = pipe
        self._offload_mode = None

    def _apply_offload(self, low_vram: bool):
        mode = "sequential" if low_vram else "model"
        if mode == self._offload_mode:
            return
        # Re-register hooks for the requested mode.
        try:
            self.pipe.remove_all_hooks()
        except Exception:  # noqa: BLE001
            pass
        if low_vram:
            self.pipe.enable_sequential_cpu_offload()
        else:
            self.pipe.enable_model_cpu_offload()
        self._offload_mode = mode

    def generate(self, image, params: GenParams, progress: ProgressCb) -> GenResult:
        import torch
        self._apply_offload(params.low_vram)
        progress(8, "Generating…")
        generator = torch.Generator(device="cpu").manual_seed(int(params.seed))
        with torch.inference_mode():
            result = self.pipe(
                image=image, prompt=params.prompt or "smooth natural camera motion",
                negative_prompt=params.negative_prompt or None,
                height=params.height, width=params.width, num_frames=params.num_frames,
                num_inference_steps=params.steps, guidance_scale=params.guidance,
                generator=generator, callback_on_step_end=step_callback(progress, params.steps))
        frames = result.frames[0]
        free_gpu_memory()
        return GenResult(frames=frames, fps=params.fps)
