# Test report (what was really run)
**Automated, in a CPU sandbox:** `pytest` → 58 passed (~13 s). Covers login/lockout/logout, signed URLs, file-name traversal, upload validation, queue/cancel, OOM and blank-output handling (with a fake model), post-processing, and real FFmpeg exports with pixel checks (crossfade, picture-in-picture, text, audio).
**Browser (headless Chromium, fake model):** wrong password rejected; right password enters; image upload → generate → video appears in library; add clip + text; drag clip; play; export MP4 and download link works. Only console error was the expected 401 from the wrong-password attempt.
**NOT tested (needs your Kaggle):** real LTX/CogVideoX/SVD generation, speed and VRAM on T4, the real Cloudflare tunnel, the GitHub publish step, the HF download. Models stay **Untested** until you press *Run self-test*; the app never shows Ready without a real result.
**Editor limits:** preview is a browser approximation; export is by FFmpeg and may differ slightly (fonts, fades). No waveforms, wipe transitions, keyframes or multi-select yet.

**New: `backend/e2e_check.py`** (notebook Step 9b) runs the real chain login → upload image → prompt → generate → download MP4 → ffprobe. It was verified against the fake model here (passed); on Kaggle it is the real-GPU proof. Its output is the evidence to trust the system – paste it to me if it fails.
**Checked:** the LTX checkpoint file `ltxv-2b-0.9.8-distilled.safetensors` exists in Lightricks/LTX-Video on Hugging Face.

**Spec checklist (image+prompt→video):** prompt is passed to LTX/CogVideoX as the real `prompt`/`negative_prompt`; SVD-XT is labelled image-only. LTX HD target = 1216×704, 121 frames (8n+1, ≈5.04 s at 24 fps), exported as exactly 1280×720 H.264 (verified with FFmpeg here: 1216×704 → 1280×720). The generator stays on CPU on purpose: with `enable_model_cpu_offload()` this is the diffusers-supported placement and avoids a CPU/CUDA mismatch. Interpolation is only the optional "retime" post-process and is labelled as such.
**NOT RUN (no GPU here):** LTX/CogVideoX/SVD real generation, peak VRAM, generation time. Run Step 9b on Kaggle; the table below must be filled from its real output.
| Model | Loaded | Generated | GPU | Peak VRAM | Time | Output |
|---|---|---|---|---|---|---|
| LTX 2B distilled | NOT RUN | NOT RUN | – | – | – | – |
| CogVideoX I2V | NOT RUN | NOT RUN | – | – | – | – |
| SVD-XT | NOT RUN | NOT RUN | – | – | – | – |
