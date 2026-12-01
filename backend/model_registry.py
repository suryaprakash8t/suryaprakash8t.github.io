MODEL_REGISTRY = [
 {"id":"svd_xt","name":"Stable Video Diffusion XT","kind":"local","status":"ready","prompt_supported":False,"requires_paid_api":False,"note":"Existing Kaggle model. Prompt is metadata only. Native output is 25 frames."},
 {"id":"wan22_ti2v5b","name":"Wan 2.2 TI2V-5B","kind":"local","status":"blocked_hardware","prompt_supported":True,"requires_paid_api":False,"note":"720p image/text-to-video. Official single-GPU example requires at least 24 GiB VRAM; each Kaggle T4 has 14.56 GiB. Not enabled."},
 {"id":"ltx25","name":"LTX-2.5","kind":"local_or_hosted","status":"blocked_hardware","prompt_supported":True,"requires_paid_api":False,"note":"Open weights; component pack about 66 GiB. Uploaded Kaggle run had 15.3 GiB free disk and 14.56 GiB per T4. Not enabled locally."},
 {"id":"kling3","name":"Kling 3.0","kind":"hosted_api","status":"requires_api_and_credits","prompt_supported":True,"requires_paid_api":True,"note":"Hosted asynchronous API. Requires developer account, API key and purchased resource units."},
 {"id":"minimax_hailuo","name":"MiniMax / Hailuo","kind":"hosted_api","status":"requires_api_and_credits","prompt_supported":True,"requires_paid_api":True,"note":"Hosted API. Confirm current model ID, region, endpoint and billing in your MiniMax console before enabling."},
]
