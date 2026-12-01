from pathlib import Path
import subprocess

def make_delivery(input_path, output_path, resolution="720p", duration_seconds=5.0, native_duration=25/7):
    src, dst = Path(input_path), Path(output_path)
    if not src.is_file(): raise FileNotFoundError(src)
    if resolution not in {"native","720p"}: raise ValueError("resolution must be native or 720p")
    if duration_seconds not in {3.57,5.0}: raise ValueError("duration must be 3.57 or 5.0 seconds")
    vf=[]
    if abs(duration_seconds-native_duration)>0.03:
        vf += [f"setpts={duration_seconds/native_duration:.8f}*PTS","minterpolate=fps=14:mi_mode=mci",
               "fps=14","tpad=stop_mode=clone:stop=20"]
    if resolution=="720p":
        vf.append("scale='if(gte(iw,ih),1280,720)':'if(gte(iw,ih),720,1280)':force_original_aspect_ratio=decrease")
    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(src)]
    if vf: cmd += ["-vf",",".join(vf)]
    cmd += ["-t", f"{duration_seconds}", "-an","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-movflags","+faststart",str(dst)]
    subprocess.run(cmd,check=True)
    return str(dst)
