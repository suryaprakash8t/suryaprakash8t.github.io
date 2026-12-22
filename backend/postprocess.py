"""Optional FFmpeg post-processing of a finished clip: scaling and re-timing.

These are NOT native model capabilities: scaling stretches pixels, and re-timing interpolates
extra frames. The dashboard labels them as post-processing.
"""
import subprocess
from pathlib import Path

SCALE_PRESETS = {"none": None, "360p": 360, "480p": 480, "720p": 720}


def process(input_path, output_path, scale="none", target_seconds=None, native_seconds=None):
    src, dst = Path(input_path), Path(output_path)
    if not src.is_file():
        raise FileNotFoundError(src)
    if scale not in SCALE_PRESETS:
        raise ValueError(f"scale must be one of {sorted(SCALE_PRESETS)}")
    vf = []
    if target_seconds and native_seconds and abs(target_seconds - native_seconds) > 0.05:
        factor = target_seconds / native_seconds
        vf += [f"setpts={factor:.8f}*PTS", "minterpolate=fps=24:mi_mode=mci", "fps=24"]
    short_side = SCALE_PRESETS[scale]
    if scale == "720p":
        from .media import probe
        i = probe(src); r = i["width"] / i["height"]
        if 1.6 <= r <= 1.9:      # 16:9-ish (e.g. 1216x704) -> exactly 1280x720 (slight edge crop)
            vf.append("scale=1280:720:force_original_aspect_ratio=increase:flags=lanczos,crop=1280:720")
            short_side = None
        elif 1 / 1.9 <= r <= 1 / 1.6:   # 9:16-ish
            vf.append("scale=720:1280:force_original_aspect_ratio=increase:flags=lanczos,crop=720:1280")
            short_side = None
    if short_side:
        # keep proportions; short side becomes the preset height (landscape) or width (portrait)
        vf.append(f"scale='if(gte(iw,ih),-2,{short_side})':'if(gte(iw,ih),{short_side},-2)':flags=lanczos")
    if not vf:
        return str(src)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf", ",".join(vf)]
    if target_seconds:
        cmd += ["-t", f"{target_seconds}"]
    cmd += ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise RuntimeError("Post-processing failed: " + r.stderr[-400:])
    return str(dst)
