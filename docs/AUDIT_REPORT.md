# Audit report (2026-12-01)
Tested: backend run with GPU libs stubbed (no GPU here), dashboard driven in headless Chromium, FFmpeg paths run for real.
NOT tested (needs your Kaggle/GitHub/Cloudflare): real SVD-XT generation, tunnel, Pages deploy.

## Bugs found and fixed
1. HIGH  Join clips: stream-copy concat of clips with different size/fps produced corrupt MP4 (dts errors) but returned "success". Now each clip is normalised to 1280x720/30fps/AAC (silent track added if missing) before joining.
2. MED   Trim with start beyond clip end returned "success" with an empty file. Now HTTP 400 with clear message.
3. MED   "5 seconds" delivery was actually 4.64 s. Now exactly 5.00 s (fps=14 + tpad + -t).
4. MED   XSS in dashboard: uploaded filename `<img onerror=alert(1)>.mp4` executed script (reproduced). All innerHTML values now escaped.
5. LOW   API key compared with `!=`; now secrets.compare_digest.
6. LOW   Uploads were fully read into RAM before size check (500 MB). Now chunked with early 413.
7. LOW   Storage path configurable via AI_STUDIO_BASE (testable off Kaggle).

## Remaining risks (not changed)
- /api/files/* has no auth (random UUID names only) and CORS is "*".
- Notebook Phase 8 smoke tests need model loaded; fine on Kaggle.
- site/tunnel-config.json holds a stale trycloudflare URL; overwritten by Phase 7.
- Notebook uses GITHUB_TOKEN with write access; keep it fine-grained, single repo.
- Job store is in memory; cross-origin `download` attribute is ignored by browsers (link opens in tab).
- requirements: diffusers 0.39.0 exists on PyPI; consider pinning torch version used on Kaggle.
- Notebook Phase 7 error string uses "\\n" (prints literal backslash-n) - cosmetic.

## Dashboard redesign (added)
site/index.html rebuilt to match the supplied mockup: sidebar (Dashboard, Create Video, Video Editor, Model Library, Jobs, Settings), status badge, light/dark theme, image preview, model list with status badges, GPU cards, RAM/disk bars, Latest Output with Preview/Download.
Backend additions: GET /api/jobs (newest first, auth required), disk_total_gb in /api/system, job-store pruning.
Not copied from the mockup: the "Welcome, <name>" login (backend has one API key only). Connection details now live in Settings; opens there on first visit.
Tested in headless Chromium against a live backend with a fake model: connect, bad key, image preview, generate (progress -> 1280x720 5.00s MP4), download, jobs list, editor merge, all 6 views, light/dark, mobile width (no horizontal scroll). Real GPU generation still untested.

## Models: decision
Only SVD-XT is enabled. Wan 2.2 5B / CogVideoX-5B were NOT added: their diffusers repos are larger than the ~15 GiB free disk on /kaggle/working, and I cannot test GPU code here. kaggle/CAPACITY_BENCHMARK.ipynb checks free space on every mount (/kaggle/temp may have more), reads candidate model sizes from Hugging Face, and times real SVD-XT clips to project weekly capacity. Add a model only after that shows it fits.
