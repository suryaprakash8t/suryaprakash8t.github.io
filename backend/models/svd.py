from pathlib import Path

from .base import GenParams, GenResult, ModelAdapter, ModelError, ProgressCb, free_gpu_memory, step_callback

REPO = "stabilityai/stable-video-diffusion-img2vid-xt"


class SvdAdapter(ModelAdapter):
    id = "svd_xt"
    name = "Stable Video Diffusion XT"
    hf_repo = REPO
    prompt_supported = False
    note = ("Image-only model: it does not read text prompts, so the prompt box is ignored. "
            "Native output is 25 frames. Use the motion-strength slider to control movement.")
    license = {"name": "Stability AI Community License", "commercial": "verify",
               "note": "Free for small businesses under a revenue threshold. Read the licence on the model page before selling client work."}
    requirements = {"min_vram_gb": 12, "approx_download_gb": 5, "dtype": "fp16"}
    capabilities = {
        "prompt": False, "negative_prompt": False, "motion": {"min": 1, "max": 255, "default": 127},
        "aspect_ratios": ["16:9", "9:16"],
        "resolution_meta": {"native": {"label": "576p native (1024×576)", "note": "SVD-XT is trained at this size."}},
        "size_table": {"native": {"16:9": (1024, 576), "9:16": (576, 1024)}},
        "frames": {"min": 14, "max": 25, "step": 1, "default": 25, "rule": "14-25"},
        "fps": {"min": 4, "max": 30, "default": 7},
        "steps": {"min": 5, "max": 25, "default": 10},
        "guidance": None, "low_vram_option": False,
    }

    def load(self, cache_dir: Path, progress: ProgressCb) -> None:
        import torch
        from diffusers import StableVideoDiffusionPipeline
        if not torch.cuda.is_available():
            raise ModelError("A CUDA GPU is required. In Kaggle Settings choose GPU T4 x2.", "no_gpu")
        progress(5, "Loading SVD-XT (first run downloads about 5 GB)…")
        pipe = StableVideoDiffusionPipeline.from_pretrained(
            REPO, torch_dtype=torch.float16, variant="fp16", use_safetensors=True, cache_dir=str(cache_dir))
        pipe.enable_model_cpu_offload()
        pipe.unet.enable_forward_chunking()
        self.pipe = pipe

    def generate(self, image, params: GenParams, progress: ProgressCb) -> GenResult:
        import torch
        progress(8, "Generating…")
        generator = torch.Generator(device="cpu").manual_seed(int(params.seed))
        with torch.inference_mode():
            result = self.pipe(
                image, width=params.width, height=params.height, num_frames=params.num_frames,
                num_inference_steps=params.steps, motion_bucket_id=int(params.motion),
                noise_aug_strength=0.1, decode_chunk_size=2, generator=generator,
                callback_on_step_end=step_callback(progress, params.steps))
        frames = result.frames[0]
        free_gpu_memory()
        return GenResult(frames=frames, fps=params.fps)
