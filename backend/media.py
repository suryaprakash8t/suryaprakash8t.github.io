"""ffprobe / thumbnails / video writing / safe file lookup."""
import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from . import config

NAME_RE = re.compile(config.NAME_RE)
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_EXT = VIDEO_EXT | AUDIO_EXT | IMAGE_EXT


class MediaError(ValueError):
    pass


def have_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def kind_for_ext(ext: str) -> str | None:
    ext = ext.lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in IMAGE_EXT:
        return "image"
    return None


def safe_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name) or ".." in name:
        raise MediaError("Invalid file name.")
    if Path(name).suffix.lower() not in ALLOWED_EXT:
        raise MediaError("Unsupported file type.")
    return name


def locate(name: str) -> Path:
    """Find a stored file by name in uploads, outputs or thumbs; never outside those folders."""
    safe_name(name)
    for folder in (config.OUTPUTS, config.UPLOADS, config.THUMBS):
        candidate = (folder / name).resolve()
        if candidate.parent == folder.resolve() and candidate.is_file():
            return candidate
    raise FileNotFoundError(name)


def probe(path: Path) -> dict:
    """Return {duration, width, height, fps, has_video, has_audio}. Raises MediaError if unreadable."""
    if not have_ffmpeg():
        raise MediaError("FFmpeg/ffprobe is not installed on the server.")
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height,r_frame_rate,avg_frame_rate,nb_frames",
         "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
    try:
        info = json.loads(r.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise MediaError("File is not a readable media file.") from exc
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video and not audio:
        raise MediaError("File has no video or audio stream.")
    try:
        duration = float(info.get("format", {}).get("duration") or 0)
    except ValueError:
        duration = 0.0
    fps = 0.0
    if video:
        rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
        try:
            num, den = rate.split("/")
            fps = round(float(num) / float(den), 3) if float(den) else 0.0
        except (ValueError, ZeroDivisionError):
            fps = 0.0
    return {"duration": round(duration, 3), "width": int(video.get("width", 0)) if video else 0,
            "height": int(video.get("height", 0)) if video else 0, "fps": fps,
            "has_video": bool(video), "has_audio": bool(audio)}


def make_thumbnail(path: Path, kind: str) -> str | None:
    if kind == "audio":
        return None
    out = config.THUMBS / f"{path.stem}.jpg"
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if kind == "video":
        cmd += ["-ss", "0.3"]
    cmd += ["-i", str(path), "-frames:v", "1", "-vf", "scale=240:-2", str(out)]
    r = subprocess.run(cmd, capture_output=True, timeout=60)
    if r.returncode != 0 or not out.is_file():
        # very short clips: retry from the first frame
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(path), "-frames:v", "1",
               "-vf", "scale=240:-2", str(out)]
        r = subprocess.run(cmd, capture_output=True, timeout=60)
    return out.name if out.is_file() else None


def describe(path: Path, original: str | None = None, source: str = "upload") -> dict:
    kind = kind_for_ext(path.suffix) or "video"
    meta = probe(path)
    if kind == "video" and not meta["has_video"]:
        kind = "audio"
    thumb = make_thumbnail(path, kind) if kind in ("video", "image") else None
    return {"id": path.name, "original": original or path.name, "kind": kind, "source": source,
            "thumb": thumb, **meta}


def write_video(frames, fps: int, out_path: Path, progress=None):
    """Encode PIL/numpy frames to H.264 MP4 by piping raw RGB into FFmpeg (no extra Python deps)."""
    from PIL import Image
    frames = list(frames)
    if not frames:
        raise MediaError("The model returned no frames.")
    first = frames[0]
    if not hasattr(first, "convert"):
        import numpy as np

        def to_image(arr):
            arr = np.asarray(arr)
            if arr.dtype != np.uint8:
                arr = (np.clip(arr, 0.0, 1.0) * 255).astype("uint8")
            return Image.fromarray(arr)

        frames = [to_image(f) for f in frames]
    w, h = frames[0].size
    w -= w % 2
    h -= h % 2
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for i, frame in enumerate(frames):
            proc.stdin.write(frame.convert("RGB").crop((0, 0, w, h)).tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="ignore")
        if proc.wait() != 0:
            raise MediaError("FFmpeg could not encode the video: " + err[-400:])
    finally:
        if proc.poll() is None:
            proc.kill()
    return out_path


def new_output_name(prefix: str, ext: str = ".mp4") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}{ext}"
