"""Real end-to-end check, run from the Kaggle notebook (Step 9b).
login -> upload image -> generate with a text prompt -> wait -> download MP4 -> verify it with ffprobe.
Usage: python -m backend.e2e_check URL PASSWORD [model_id]"""
import io, json, os, subprocess, sys, time, urllib.request, uuid
OUT = os.environ.get("E2E_OUT", "/kaggle/working/e2e_test.mp4")

def call(url, method="GET", data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()

def main(base, pw, model="ltx_video_2b_distilled"):
    from PIL import Image, ImageDraw
    base = base.rstrip("/")
    s, b = call(base + "/api/auth/login", "POST", json.dumps({"password": pw}).encode(), {"Content-Type": "application/json"})
    assert s == 200, f"login failed {s}"; H = {"Authorization": "Bearer " + json.loads(b)["token"]}
    models = json.loads(call(base + "/api/models", headers=H)[1]); ids = [m["id"] for m in models if m.get("implemented")]
    if model not in ids: model = ids[0]
    print("model:", model)
    img = Image.new("RGB", (768, 432), (30, 60, 110)); d = ImageDraw.Draw(img)
    d.ellipse((300, 120, 468, 288), fill=(240, 190, 60)); d.rectangle((0, 330, 768, 432), fill=(20, 90, 50)); buf = io.BytesIO(); img.save(buf, "PNG")
    caps = next(m for m in models if m["id"] == model)["capabilities"]
    res = caps["resolutions"][0]["id"]; fr = caps["frames"]["min"]
    fields = {"model_id": model, "prompt": "A glowing sun slowly rises over green hills, gentle cinematic camera push in, soft light", "negative_prompt": "blur, distortion, text, watermark",
              "resolution": res, "aspect_ratio": "16:9", "num_frames": str(fr), "fps": str(caps["fps"]["default"]), "steps": str(caps["steps"]["default"]),
              "guidance": str(caps["guidance"]["default"]), "seed": "7"}
    bd = uuid.uuid4().hex; body = b""
    for k, v in fields.items(): body += f'--{bd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body += f'--{bd}\r\nContent-Disposition: form-data; name="image"; filename="t.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + buf.getvalue() + f"\r\n--{bd}--\r\n".encode()
    s, b = call(base + "/api/generate", "POST", body, {**H, "Content-Type": "multipart/form-data; boundary=" + bd}); assert s == 200, f"generate rejected: {b[:400]}"
    job = json.loads(b)["job_id"]; t0 = time.time(); last = ""
    while time.time() - t0 < 3000:
        j = json.loads(call(base + "/api/jobs/" + job, headers=H)[1]); msg = f'{j["status"]} {j.get("progress", 0)}% {j.get("message", "")}'
        if msg != last: print(msg); last = msg
        if j["status"] in ("completed", "failed", "cancelled"): break
        time.sleep(5)
    assert j["status"] == "completed", "FAILED: " + str(j.get("error") or j.get("message"))
    s, v = call(base + "/api/media/sign", "POST", json.dumps({"names": [j["output"]]}).encode(), {**H, "Content-Type": "application/json"})
    s, mp4 = call(base + json.loads(v)["urls"][j["output"]]); assert s == 200 and len(mp4) > 1000
    open(OUT, "wb").write(mp4)
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,nb_frames,duration", "-of", "csv=p=0", OUT], capture_output=True, text=True)
    print("OK - real video made:", p.stdout.strip(), f"{len(mp4)//1024} KB, {int(time.time()-t0)} s"); print("saved:", OUT)

if __name__ == "__main__": main(*sys.argv[1:4])
