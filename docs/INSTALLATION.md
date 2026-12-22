# Installation – step by step

## A. Put the files on GitHub (once)
1. Unzip this project. Open https://github.com/suryaprakash8t/suryaprakash8t.github.io → **Add file → Upload files**.
2. Drag in **everything inside the unzipped folder** (`backend`, `site`, `kaggle`, `tests`, `docs`, `.github`, `requirements-*.txt`, README). Keep the folders. Commit to `main`.
3. Repo **Settings → Pages → Source: GitHub Actions**. Wait for the "Deploy site" action to turn green (1–2 min). Your site: https://suryaprakash8t.github.io
   (If `.github` is hidden when dragging, create the file `.github/workflows/deploy-pages.yml` via *Add file → Create new file* and paste it from the zip.)

## B. Kaggle secrets (once) – see PASSWORD_SETUP.md
Add `STUDIO_PASSWORD` (required). Optional: `GITHUB_TOKEN`, `HF_TOKEN`.

## C. Run the backend (each session)
1. kaggle.com → **Create → Notebook → File → Import Notebook** → upload `kaggle/AI_Video_Studio_Kaggle.ipynb`.
2. Right panel: **Accelerator = GPU T4 ×2**, **Internet = On**, Secrets attached.
3. Run cells 1–9b in order (9b = real image+prompt→video test, first run downloads ~15 GB) (Step 10 keeps it alive). Step 7 prints `YOUR BACKEND URL`.
4. Open the website. If `GITHUB_TOKEN` was set, the URL is filled in automatically; otherwise paste it. Enter your password.
5. **Model Library → Run self-test** on LTX first (downloads ~15 GB once per session). Only after it passes does it show **Ready**.

## D. Daily use
Create Video → upload image → pick model → write/assist prompt → Generate → "Edit in timeline" → arrange, add text/music → Export MP4 → Download **before** stopping Kaggle (files are not permanent).

## If something goes wrong
- "Cannot reach the backend": Kaggle stopped or the tunnel URL changed → re-run Steps 6–8, press *Look for new URL*.
- "Not enough disk": re-run Step 5; it picks the biggest free disk.
- "Out of GPU memory": lower resolution/frames, or tick *Low-VRAM mode*.
- "Too many attempts": wait 5 minutes.
