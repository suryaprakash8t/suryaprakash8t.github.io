# AI Video Studio v3

Image → video on a free Kaggle GPU, with a password-protected website (GitHub Pages) and a drag-and-drop timeline editor.

```
Your browser (GitHub Pages, site/)  ──HTTPS──>  Cloudflare Quick Tunnel  ──>  FastAPI on Kaggle (backend/)
```
Your 4 GB laptop only shows web pages. All AI and video work runs on Kaggle.

**Start here:** `docs/INSTALLATION.md` (10 minutes, step by step).

| Folder | What it is |
|---|---|
| `site/` | The website (no build step). `tunnel-config.json` holds the current backend URL. |
| `backend/` | FastAPI server: login, models, jobs, editor export. |
| `kaggle/AI_Video_Studio_Kaggle.ipynb` | The 10-step notebook you run on Kaggle. |
| `tests/` | 58 automated tests (`pytest`). |
| `docs/` | Guides and honest reports. |

Models: LTX-Video 2B Distilled, CogVideoX-5B-I2V (both need a first-time download and a real self-test before they show **Ready**). Wan 2.2, LTX-2.5, Kling and MiniMax are listed as *planned / API needed*, not built.
