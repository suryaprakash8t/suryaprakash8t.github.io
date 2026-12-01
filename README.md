# AI Video Studio — audited upgrade package

Based on your uploaded GitHub Pages project and Kaggle notebook. Existing dark website, FastAPI backend, editor, Pages workflow and Kaggle startup notebook are retained. The uploaded notebook is included unchanged as `kaggle/AI_Video_Studio_Kaggle_original_upload.ipynb`.

## Model truth
- SVD-XT: existing local integration retained. The uploaded notebook's saved run output shows model loaded, backend health passed, two T4 GPUs at 14.56 GiB each, RAM 31.35 GiB and free disk 15.3 GiB. This is prior-run evidence, not a fresh test of this ZIP.
- Wan 2.2 TI2V-5B: blocked. Official single-GPU example requires 24 GiB; each T4 has 14.56 GiB. GPU VRAM is not pooled by merely having two cards.
- LTX-2.5: blocked locally. Official model component set is about 66 GiB; uploaded run showed 15.3 GiB free disk. Each T4 is 14.56 GiB.
- Kling 3.0: hosted API; needs developer account, API key and paid resource units. Not connected or tested here.
- MiniMax/Hailuo: hosted API; needs account, key and paid quota. Exact model/region/API contract must be checked in current account docs before enabling. Not connected or tested here.

## Selected SVD-XT preset
Model SVD-XT; prompt stored as note only; 720p-class upscale and 5-second retiming/interpolation are post-processing targets. Native output is 25 frames (~3.57 sec at 7 fps). SVD-XT is not prompt-conditioned.

## Included
- Original project source and original uploaded Kaggle notebook
- Model registry and hardware readiness states
- SVD-XT 720p / 5-second FFmpeg delivery helper
- Separate safe Kaggle model preflight notebook (no downloads)
- Account/API setup, test and deployment guides
- Official source index

## Setup
1. Extract ZIP.
2. Review diff and duplicate your original Kaggle notebook.
3. Follow `docs/ACCOUNT_AND_SECRET_SETUP.md`.
4. Run existing Kaggle phases 1–8.
5. Run `kaggle/MODEL_PREFLIGHT_ONLY.ipynb`.
6. Test SVD-XT native and post-processed MP4.
7. Deploy GitHub Pages after reviewing changes.

## Validation disclosure
Static Python compilation, notebook JSON and code syntax, and required project paths are checked during packaging. No live Kaggle generation, public tunnel, GitHub Pages deploy or paid provider API call is claimed. See `docs/TEST_AND_DEPLOY.md`.
