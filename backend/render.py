"""Timeline project validation and FFmpeg export.

The browser sends a JSON project (tracks of clips). This module validates it, resolves every
source to a file the server already holds (clients can never name arbitrary paths), builds one
FFmpeg filter graph and renders an H.264/AAC MP4.
"""
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from . import config, media

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
FONT_REGULAR = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"]
FONT_BOLD = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"]
VIDEO_TRACKS = ("V1", "V2")
AUDIO_TRACKS = ("A1", "A2")


class ExportError(ValueError):
    pass


class Crop(BaseModel):
    x: float = Field(0, ge=0, le=0.95)
    y: float = Field(0, ge=0, le=0.95)
    w: float = Field(1, ge=0.05, le=1)
    h: float = Field(1, ge=0.05, le=1)

    @model_validator(mode="after")
    def _inside(self):
        if self.x + self.w > 1.0001 or self.y + self.h > 1.0001:
            raise ValueError("crop rectangle must stay inside the picture")
        return self


class Clip(BaseModel):
    id: str = Field(max_length=60)
    type: Literal["video", "image", "audio", "text"]
    track: Literal["V1", "V2", "T1", "A1", "A2"]
    start: float = Field(ge=0, le=3600)
    duration: float = Field(ge=0.05, le=3600)
    src: str | None = None
    in_point: float = Field(0, ge=0, le=36000)
    speed: float = Field(1, ge=0.5, le=2)
    volume: float = Field(1, ge=0, le=2)
    fade_in: float = Field(0, ge=0, le=30)
    fade_out: float = Field(0, ge=0, le=30)
    fit: Literal["contain", "cover"] = "contain"
    scale: float = Field(1, ge=0.1, le=4)
    x: float = Field(0, ge=-1, le=1)
    y: float = Field(0, ge=-1, le=1)
    opacity: float = Field(1, ge=0, le=1)
    crop: Crop = Crop()
    text: str = Field("", max_length=400)
    font_size: int = Field(64, ge=8, le=400)
    color: str = "#ffffff"
    bg_color: str | None = None
    bold: bool = False
    text_x: float = Field(0.5, ge=0, le=1)
    text_y: float = Field(0.85, ge=0, le=1)

    @field_validator("color", "bg_color")
    @classmethod
    def _hex(cls, v):
        if v is not None and not HEX.match(v):
            raise ValueError("colours must look like #RRGGBB")
        return v

    @model_validator(mode="after")
    def _consistent(self):
        ok = {"video": VIDEO_TRACKS, "image": VIDEO_TRACKS, "audio": AUDIO_TRACKS, "text": ("T1",)}[self.type]
        if self.track not in ok:
            raise ValueError(f"a {self.type} clip cannot be placed on track {self.track}")
        if self.type != "text" and not self.src:
            raise ValueError(f"{self.type} clips need a source file")
        if self.type == "text" and not self.text.strip():
            raise ValueError("text clips need some text")
        return self


class Project(BaseModel):
    width: int = Field(1280, ge=128, le=1920)
    height: int = Field(720, ge=128, le=1920)
    fps: Literal[24, 25, 30] = 30
    background: str = "#000000"
    clips: list[Clip] = Field(max_length=80)

    @field_validator("background")
    @classmethod
    def _bg(cls, v):
        if not HEX.match(v):
            raise ValueError("background must look like #RRGGBB")
        return v

    @model_validator(mode="after")
    def _limits(self):
        if not self.clips:
            raise ValueError("The timeline is empty. Add at least one clip.")
        if self.width % 2 or self.height % 2:
            raise ValueError("width and height must be even numbers")
        if self.width * self.height > 1920 * 1080:
            raise ValueError("maximum export size is 1920×1080")
        if self.total_duration() > 1800:
            raise ValueError("maximum export length is 30 minutes")
        return self

    def total_duration(self) -> float:
        return max(c.start + c.duration for c in self.clips)


def _find_font(candidates: list[str]) -> str:
    for path in candidates:
        if os.path.isfile(path):
            return path
    try:
        found = subprocess.run(["fc-match", "-f", "%{file}", "sans"], capture_output=True, text=True, timeout=10).stdout.strip()
        if found and os.path.isfile(found):
            return found
    except Exception:  # noqa: BLE001
        pass
    raise ExportError("No font found for text overlays. Install it with: apt-get install -y fonts-dejavu-core")


def _f(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") or "0"


def _even(v: float) -> int:
    n = int(round(v))
    return max(2, n - (n % 2))


def build(project: Project, lookup: Callable[[str], tuple[Path, dict]], tmp_dir: Path) -> tuple[list[str], str, list[Path], float]:
    """Return (input args, filter_complex script, temp files, total seconds)."""
    W, H, FPS = project.width, project.height, project.fps
    total = round(project.total_duration(), 3)
    inputs: list[str] = []
    lines: list[str] = []
    temps: list[Path] = []
    n_inputs = 0
    last = "base"
    lines.append(f"color=c=0x{project.background[1:]}:s={W}x{H}:r={FPS}:d={_f(total)},format=yuv420p[base]")

    video_clips = sorted((c for c in project.clips if c.type in ("video", "image")), key=lambda c: (c.track, c.start))
    audio_labels: list[str] = []

    def source(clip: Clip) -> tuple[Path, dict]:
        path, meta = lookup(clip.src)
        return path, meta

    for i, clip in enumerate(video_clips):
        path, meta = source(clip)
        if clip.type == "video":
            if not meta["has_video"]:
                raise ExportError(f"'{clip.src}' has no picture; use it on an audio track instead.")
            need = clip.in_point + clip.duration * clip.speed
            if meta["duration"] and need > meta["duration"] + 0.35:
                raise ExportError(f"Clip '{clip.id}' needs {need:.1f}s of footage but the source is only {meta['duration']:.1f}s long.")
            inputs += ["-ss", _f(clip.in_point), "-t", _f(clip.duration * clip.speed), "-i", str(path)]
        else:
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t", _f(clip.duration), "-i", str(path)]
        k = n_inputs
        n_inputs += 1
        chain = [f"setpts=(PTS-STARTPTS)/{_f(clip.speed)}", f"fps={FPS}"]
        cr = clip.crop
        if (cr.x, cr.y, cr.w, cr.h) != (0, 0, 1, 1):
            chain.append(f"crop=trunc(iw*{_f(cr.w)}/2)*2:trunc(ih*{_f(cr.h)}/2)*2:iw*{_f(cr.x)}:ih*{_f(cr.y)}")
        bw, bh = _even(W * clip.scale), _even(H * clip.scale)
        if clip.fit == "cover":
            chain += [f"scale={bw}:{bh}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={bw}:{bh}"]
        else:
            chain.append(f"scale={bw}:{bh}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos")
        if clip.opacity < 1:
            chain += ["format=rgba", f"colorchannelmixer=aa={_f(clip.opacity)}"]
        chain.append("format=yuva420p")
        if clip.fade_in > 0:
            chain.append(f"fade=t=in:st=0:d={_f(min(clip.fade_in, clip.duration))}:alpha=1")
        if clip.fade_out > 0:
            fo = min(clip.fade_out, clip.duration)
            chain.append(f"fade=t=out:st={_f(clip.duration - fo)}:d={_f(fo)}:alpha=1")
        chain.append(f"setpts=PTS+{_f(clip.start)}/TB")
        lines.append(f"[{k}:v]{','.join(chain)}[v{i}]")
        end = clip.start + clip.duration
        out = f"o{i}"
        lines.append(f"[{last}][v{i}]overlay=x='(W-w)/2+({_f(clip.x)})*W':y='(H-h)/2+({_f(clip.y)})*H':"
                     f"enable='between(t,{_f(clip.start)},{_f(end)})':eof_action=pass:format=auto[{out}]")
        last = out
        if clip.type == "video" and meta["has_audio"] and clip.volume > 0:
            audio_labels.append(_audio_chain(lines, k, clip, f"a{i}"))

    text_clips = sorted((c for c in project.clips if c.type == "text"), key=lambda c: c.start)
    for j, clip in enumerate(text_clips):
        font = _find_font(FONT_BOLD if clip.bold else FONT_REGULAR)
        tf = tmp_dir / f"text_{uuid.uuid4().hex[:10]}.txt"
        tf.write_text(clip.text, encoding="utf-8")
        temps.append(tf)
        s, e = clip.start, clip.start + clip.duration
        fi, fo = max(clip.fade_in, 0.001), max(clip.fade_out, 0.001)
        alpha = "1"
        if clip.fade_in > 0 or clip.fade_out > 0:
            alpha = f"min(clip(((t-{_f(s)})/{_f(fi)}),0,1),clip((({_f(e)}-t)/{_f(fo)}),0,1))"
        opts = [f"fontfile={font}", f"textfile={tf}", "expansion=none",
                f"fontsize={max(8, int(round(clip.font_size * H / 1080)))}", f"fontcolor=0x{clip.color[1:]}",
                f"alpha='{alpha}'", f"x='(w-text_w)*{_f(clip.text_x)}'", f"y='(h-text_h)*{_f(clip.text_y)}'",
                f"enable='between(t,{_f(s)},{_f(e)})'"]
        if clip.bg_color:
            opts += ["box=1", f"boxcolor=0x{clip.bg_color[1:]}@0.65", f"boxborderw={max(4, int(H * 0.012))}"]
        out = f"t{j}"
        lines.append(f"[{last}]drawtext={':'.join(opts)}[{out}]")
        last = out

    for clip in (c for c in project.clips if c.type == "audio"):
        path, meta = source(clip)
        if not meta["has_audio"]:
            raise ExportError(f"'{clip.src}' has no audio.")
        need = clip.in_point + clip.duration * clip.speed
        if meta["duration"] and need > meta["duration"] + 0.35:
            raise ExportError(f"Audio clip '{clip.id}' needs {need:.1f}s but the source is only {meta['duration']:.1f}s long.")
        inputs += ["-ss", _f(clip.in_point), "-t", _f(clip.duration * clip.speed), "-i", str(path)]
        k = n_inputs
        n_inputs += 1
        audio_labels.append(_audio_chain(lines, k, clip, f"m{k}"))

    lines.append(f"[{last}]format=yuv420p[vout]")
    lines.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={_f(total)}[sil]")
    if audio_labels:
        mix = "".join(f"[{a}]" for a in audio_labels)
        lines.append(f"[sil]{mix}amix=inputs={len(audio_labels) + 1}:normalize=0:duration=first,alimiter=limit=0.97[aout]")
    else:
        lines.append("[sil]anull[aout]")
    return inputs, ";\n".join(lines), temps, total


def _audio_chain(lines: list[str], k: int, clip: Clip, label: str) -> str:
    chain = ["asetpts=PTS-STARTPTS"]
    if abs(clip.speed - 1) > 1e-3:
        chain.append(f"atempo={_f(clip.speed)}")
    chain += ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", f"volume={_f(clip.volume)}"]
    if clip.fade_in > 0:
        chain.append(f"afade=t=in:st=0:d={_f(min(clip.fade_in, clip.duration))}")
    if clip.fade_out > 0:
        fo = min(clip.fade_out, clip.duration)
        chain.append(f"afade=t=out:st={_f(clip.duration - fo)}:d={_f(fo)}")
    ms = int(round(clip.start * 1000))
    if ms > 0:
        chain.append(f"adelay={ms}|{ms}")
    lines.append(f"[{k}:a]{','.join(chain)}[{label}]")
    return label


def default_lookup(name: str) -> tuple[Path, dict]:
    try:
        path = media.locate(name)
    except (FileNotFoundError, media.MediaError) as exc:
        raise ExportError(f"Media file '{name}' was not found on the server. Re-upload it.") from exc
    return path, media.probe(path)


def export(project_data: dict, progress: Callable[[int, str | None], None], lookup=default_lookup) -> str:
    try:
        project = Project.model_validate(project_data)
    except Exception as exc:  # pydantic ValidationError -> friendly message
        raise ExportError(_friendly(exc)) from exc
    if not media.have_ffmpeg():
        raise ExportError("FFmpeg is not installed on the server.")
    tmp_dir = config.STATE_DIR / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out_name = media.new_output_name("export")
    out_path = config.OUTPUTS / out_name
    progress(3, "Preparing the timeline…")
    inputs, script, temps, total = build(project, lookup, tmp_dir)
    script_file = tmp_dir / f"graph_{uuid.uuid4().hex[:10]}.txt"
    script_file.write_text(script, encoding="utf-8")
    temps.append(script_file)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", *inputs, "-filter_complex_script", str(script_file),
           "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-r", str(project.fps), "-c:a", "aac", "-b:a", "192k", "-t", f"{total}",
           "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(out_path)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.time() + max(300, total * 40)
    err_chunks: list[str] = []
    import threading

    def drain():
        for line in proc.stderr:
            err_chunks.append(line)
            del err_chunks[:-60]

    threading.Thread(target=drain, daemon=True).start()
    try:
        for line in proc.stdout:
            if line.startswith("out_time_us="):
                try:
                    done = int(line.split("=")[1]) / 1_000_000
                    progress(min(98, 5 + int(done / total * 93)), f"Rendering {done:.1f}s of {total:.1f}s")
                except ValueError:
                    pass
            if time.time() > deadline:
                proc.kill()
                raise ExportError("Export took too long and was stopped.")
        code = proc.wait()
    except BaseException:
        if proc.poll() is None:
            proc.kill()
        out_path.unlink(missing_ok=True)
        raise
    finally:
        for t in temps:
            t.unlink(missing_ok=True)
    if code != 0 or not out_path.is_file():
        out_path.unlink(missing_ok=True)
        raise ExportError("FFmpeg could not render the timeline: " + "".join(err_chunks)[-500:])
    return out_name


def _friendly(exc: Exception) -> str:
    try:
        errs = exc.errors()  # type: ignore[attr-defined]
        first = errs[0]
        where = ".".join(str(p) for p in first["loc"] if p != "clips")
        return f"Invalid project ({where}): {first['msg'].replace('Value error, ', '')}"
    except Exception:  # noqa: BLE001
        return "Invalid project data."
