"""Central configuration. Everything path- or secret-related lives here."""
import os
from pathlib import Path

BASE = Path(os.environ.get("AI_STUDIO_BASE", "/kaggle/working/AI_Video_Studio"))
UPLOADS = BASE / "uploads"
OUTPUTS = BASE / "outputs"
THUMBS = BASE / "thumbs"
STATE_DIR = BASE / "state"
for _d in (UPLOADS, OUTPUTS, THUMBS, STATE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Model weights can be very large. The notebook sets AI_STUDIO_MODEL_CACHE to the
# mount with the most free space (often /kaggle/temp or /tmp rather than /kaggle/working).
MODEL_CACHE = Path(os.environ.get("AI_STUDIO_MODEL_CACHE", str(BASE / "models")))

SESSION_TTL_SECONDS = int(os.environ.get("AI_STUDIO_SESSION_HOURS", "12")) * 3600
SIGNED_URL_TTL_SECONDS = 3600
MAX_FAILED_LOGINS = 5
LOGIN_WINDOW_SECONDS = 300
LOGIN_LOCK_SECONDS = 300

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 500 * 1024 * 1024
MAX_AUDIO_BYTES = 100 * 1024 * 1024
MAX_EDIT_IMAGE_BYTES = 30 * 1024 * 1024

RETENTION_HOURS_UPLOADS = int(os.environ.get("AI_STUDIO_UPLOAD_RETENTION_HOURS", "48"))
RETENTION_HOURS_OUTPUTS = int(os.environ.get("AI_STUDIO_OUTPUT_RETENTION_HOURS", "168"))

ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("AI_STUDIO_ALLOWED_ORIGINS", "*").split(",") if o.strip()] or ["*"]

NAME_RE = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$"
