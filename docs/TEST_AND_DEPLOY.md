# Test and deploy checklist

## Static checks
Run:
```bash
python -m compileall backend
python -m json.tool kaggle/MODEL_PREFLIGHT_ONLY.ipynb > /dev/null
```
If Node is installed, validate inline JavaScript by copying it to a `.js` file and running `node --check`.

## Kaggle
1. Duplicate the current working notebook.
2. Run its existing eight phases in order. Confirm model load and backend health.
3. Run `MODEL_PREFLIGHT_ONLY.ipynb`; it does not download weights.
4. Generate one native SVD-XT clip.
5. Generate one 720p-class / 5-second post-processed clip.
6. Verify MP4 using ffprobe and play/download from website.
7. Do not attempt Wan/LTX weight downloads on current disk/GPU configuration.
8. Do not make paid provider calls without checking price and explicit spend approval.

## Deploy
1. Review all changes in GitHub Desktop.
2. Commit and push to `main`.
3. Wait for GitHub Actions Pages workflow.
4. Start Kaggle backend; refresh temporary tunnel URL.
5. Enter API key on website and connect.
6. Test generation and video editor.

## Limitations
- Kaggle sessions and output files are temporary; download important videos.
- Quick Tunnel URLs may change after restart.
- Backend job metadata is in-memory and resets on restart.
- Media URLs are random UUID filenames to support HTML video playback; treat them as private.
- No live Kaggle generation, Cloudflare tunnel, GitHub Pages deployment or paid API call was performed during this package build.


## API access
- `/api/health` intentionally remains public for local readiness and tunnel probes and returns only service/model-loaded status.
- `/api/models`, `/api/system`, job status, generation and editor actions require the `X-API-Key` header.
- Media files use random UUID filenames for browser-native video playback; treat their URLs as private.
