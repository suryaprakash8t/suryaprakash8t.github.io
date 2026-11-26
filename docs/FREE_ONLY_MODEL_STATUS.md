# Free-only model status

## What works in this package

- Stable Video Diffusion XT (SVD-XT): implemented in the Kaggle backend. It is image-conditioned and does not follow text prompts. The prompt box is a note only.
- The video editor remains available for uploaded/generated clips.

## What is not enabled

- Wan 2.2 TI2V-5B: open weights, but no validated inference configuration for this project's two T4 GPUs and 31 GB system RAM. Do not assume two separate 16 GB GPUs form one 32 GB GPU.
- LTX-2.5: this package does not include a verified free local Kaggle inference setup. Hosted API usage is intentionally excluded.
- Kling 3.0 and Hailuo: hosted proprietary services. This package does not include paid API integrations or claim that their hosted free trials are unlimited/free API access.

## No paid calls

The backend only accepts `svd_xt`. Other model IDs return HTTP 501. The website disables unavailable choices. No paid provider credentials are requested or used.

## Validation status

Python syntax, notebook structure, and frontend script syntax can be checked locally. A live Kaggle model load, Cloudflare tunnel, and real video generation must be tested in the user's Kaggle session.
