# Accounts, API keys and setup

## Kaggle
1. Open Kaggle notebook → Settings → GPU T4 x2 → Internet on.
2. Add secrets under Add-ons → Secrets: `AI_VIDEO_API_KEY`, `HF_TOKEN`, `GITHUB_TOKEN`.
3. `AI_VIDEO_API_KEY`: generate a long random secret; use the same value in the website API key box. Never commit it.
4. `HF_TOKEN`: optional for public SVD-XT; gated models require accepting model terms and a Hugging Face read token with gated-repository access.
5. `GITHUB_TOKEN`: optional; only needed for automatic tunnel-config updates. Fine-grained token scoped to this repository with Contents read/write. Without it, Phase 7 prints the JSON; manually update `site/tunnel-config.json` and commit it.
6. Do not print secrets in notebook cells or paste them into chat.

## GitHub Pages
1. Push `backend/`, `kaggle/`, `site/`, `.github/`, requirements and docs at repository root.
2. GitHub → Settings → Pages → Source: GitHub Actions.
3. Actions → Deploy AI Video Studio → wait for success.
4. Site: https://suryaprakash8t.github.io/
5. Public `site/tunnel-config.json` may contain only the temporary tunnel URL, never an API key.

## Kling 3.0
1. Sign in at https://kling.ai/dev
2. Create key at https://kling.ai/dev/api-key
3. Purchase/top up a Video Generation API resource package: https://kling.ai/dev/pricing
4. Store the key as Kaggle Secret `KLING_API_KEY` only when a provider adapter is added.
5. API docs show image-to-video, 3–15 seconds and 720p/1080p/4K settings; model/package availability varies.
6. No paid test is performed by this package.

## MiniMax / Hailuo
1. Sign in at https://platform.minimax.io/
2. Open API console and verify the current video product, API region, model ID, image-to-video request schema and price.
3. Store the key as Kaggle Secret `MINIMAX_API_KEY` only after the matching adapter is implemented and verified.
4. Check https://platform.minimax.io/docs/pricing/overview. Some paid Token Plan tiers advertise limited Hailuo 2.3 daily clips; do not assume free API video or unlimited use.
5. Do not put provider keys in frontend HTML, GitHub, notebook outputs or chat.
