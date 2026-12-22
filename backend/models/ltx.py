from pathlib import Path

from .base import GenParams, GenResult, ModelAdapter, ModelError, ProgressCb, free_gpu_memory, pick_dtype, step_callback

REPO = "Lightricks/LTX-Video"
FILE_HINT = "ltxv-2b-0.9.8-distilled.safetensors"


class LtxAdapter(ModelAdapter):
    id = "ltx_video_2b_distilled"
    name = "LTX-Video 2B Distilled"
    hf_repo = REPO
    prompt_supported = True
    note = ("Prompt-guided image-to-video. Distilled model: use about 8 steps and guidance near 1 "
            "(negative prompts have little effect at guidance 1). Resolution must be a multiple of 32 and "
            "frames must be 8n+1. Untested on this hardware until you run the self-test.")
    license = {"name": "LTXV Open Weights License", "commercial": "yes_under_10m_revenue",
               "note": "Commercial use is allowed for entities under US$10M annual revenue; larger companies need a paid licence. "
                       "Published content must clearly disclose it is machine-generated."}
    requirements = {"min_vram_gb": 12, "approx_download_gb": 15, "dtype": "bf16"}
    capabilities = {
        "prompt": True, "negative_prompt": True, "motion": None,
        "aspect_ratios": ["16:9", "9:16", "1:1"],
        "resolution_meta": {
            "360p": {"label": "360p (640×352)", "note": "Fastest."},
            "480p": {"label": "480p (864×480)", "note": "Recommended balance on a T4."},
            "720p": {"label": "HD 1216×704 → exported as 1280×720", "note": "Target quality. Heavy: may run out of memory on a 14.5 GB T4; the app then suggests 480p."},
        },
        "size_table": {
            "360p": {"16:9": (640, 352), "9:16": (352, 640), "1:1": (448, 448)},
            "480p": {"16:9": (864, 480), "9:16": (480, 864), "1:1": (480, 480)},
            "720p": {"16:9": (1216, 704), "9:16": (704, 1216), "1:1": (704, 704)},
        },
        "frames": {"min": 9, "max": 121, "step": 8, "default": 97, "rule": "8n+1 between 9 and 121"},
        "fps": {"min": 8, "max": 30, "default": 24},
        "steps": {"min": 4, "max": 16, "default": 8},
        "guidance": {"min": 1.0, "max": 4.0, "default": 1.0}, "low_vram_option": False,
    }

    def _find_checkpoint(self, cache_dir: Path) -> str:
        from huggingface_hub import HfApi, hf_hub_download
        try:
            return hf_hub_download(REPO, FILE_HINT, cache_dir=str(cache_dir))
        except Exception:  # noqa: BLE001 - fall back to scanning the repo listing
            names = [f for f in HfApi().list_repo_files(REPO) if "2b" in f.lower() and "distilled" in f.lower() and f.endswith(".safetensors") and "fp8" not in f.lower()]
            if not names:
                raise ModelError("Could not find the 2B distilled checkpoint in the Lightricks/LTX-Video repository. "
                                 "The repository layout may have changed.", "checkpoint_missing")
            return hf_hub_download(REPO, sorted(names)[-1], cache_dir=str(cache_dir))

    def load(self, cache_dir: Path, progress: ProgressCb) -> None:
        import torch
        from diffusers import LTXImageToVideoPipeline, LTXVideoTransformer3DModel
        if not torch.cuda.is_available():
            raise ModelError("A CUDA GPU is required. In Kaggle Settings choose GPU T4 x2.", "no_gpu")
        dtype = pick_dtype(torch, "bf16")
        progress(5, "Downloading LTX-Video 2B distilled (about 15 GB on the first run)…")
        ckpt = self._find_checkpoint(cache_dir)
        progress(25, "Building the pipeline…")
        transformer = LTXVideoTransformer3DModel.from_single_file(ckpt, torch_dtype=dtype)
        kwargs = {}
        try:
            from diffusers import AutoencoderKLLTXVideo
            kwargs["vae"] = AutoencoderKLLTXVideo.from_single_file(ckpt, torch_dtype=dtype)
        except Exception:  # noqa: BLE001 - use the VAE shipped in the repo instead
            pass
        pipe = LTXImageToVideoPipeline.from_pretrained(REPO, transformer=transformer, torch_dtype=dtype,
                                                       cache_dir=str(cache_dir), **kwargs)
        pipe.enable_model_cpu_offload()
        if hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_tiling"):
            pipe.vae.enable_tiling()
        self.pipe = pipe

    def generate(self, image, params: GenParams, progress: ProgressCb) -> GenResult:
        import torch
        progress(8, "Generating…")
        # Diffusers LTX pipeline expects the generator on CUDA when the pipeline
        # runs with CUDA/CPU offloading. A CPU generator triggers:
        # "Expected a 'cuda' device type for generator but found 'cpu'".
        if not torch.cuda.is_available():
            raise ModelError(
                "CUDA is not available. Enable GPU in Kaggle Settings and restart the session.",
                "no_gpu",
            )
        generator = torch.Generator(device="cuda").manual_seed(int(params.seed))
        with torch.inference_mode():
            result = self.pipe(
                image=image, prompt=params.prompt or "smooth natural camera motion",
                negative_prompt=params.negative_prompt or None,
                width=params.width, height=params.height, num_frames=params.num_frames,
                frame_rate=params.fps, num_inference_steps=params.steps,
                guidance_scale=params.guidance, generator=generator,
                callback_on_step_end=step_callback(progress, params.steps))
        frames = result.frames[0]
        free_gpu_memory()
        return GenResult(frames=frames, fps=params.fps)
