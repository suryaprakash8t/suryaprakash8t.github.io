# Model support matrix — December 1, 2026

| Model | Execution | Current status | T4 x2 |
|---|---|---|---|
| SVD-XT | Kaggle local | Existing integration retained | Prior uploaded run shows model loaded |
| Wan 2.2 TI2V-5B | Kaggle local | Not enabled | Official single-GPU minimum 24 GiB; each T4 14.56 GiB |
| LTX-2.5 | Local or hosted | Not enabled locally | 66 GiB model components vs 15.3 GiB free disk in uploaded run; T4 14.56 GiB |
| Kling 3.0 | Hosted API | Requires account/key/credits; not connected in this package | No Kaggle VRAM use |
| MiniMax/Hailuo | Hosted API | Requires account/key/quota; exact current endpoint/model must be confirmed | No Kaggle VRAM use |

Uploaded Kaggle notebook output (prior run) reports two T4 GPUs at 14.56 GiB each, RAM 31.35 GiB, free disk 15.3 GiB, SVD-XT loaded and backend health passed. No new model generation was performed for this rebuild.
