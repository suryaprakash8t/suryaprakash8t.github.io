# Models and hardware (Kaggle 2× T4, 14.5 GB each, ~31 GB RAM, ~15 GB disk in /kaggle/working)
| Model | Status | Notes |
|---|---|---|
| LTX-Video 2B Distilled | Implemented, **untested on real GPU** | 360p/480p easy, 720p heavy. ~15 GB download. Licence: commercial OK under US$10M revenue; disclose AI-generated. |
| CogVideoX-5B-I2V | Implemented, **untested on real GPU** | 720×480 only, 6 s max, ~21 GB download, slow on T4 (low-VRAM mode available). Check its licence on Hugging Face before client work. |
| SVD-XT | Adapter present, optional, **untested**, no prompt | Verify licence before commercial use. |
| Wan 2.2, LTX-2.5 | Planned – not built | Too heavy / not confirmed for T4. |
| Kling, MiniMax | Planned – paid API | Not connected. |
Each model runs on **one** GPU (the two cards are not pooled). Only one model is loaded at a time. Free Kaggle GPU time is limited (about 30 h/week, unofficial); a 60 s promo made of 5 s clips needs many generations, so plan batches.
