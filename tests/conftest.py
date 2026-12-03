import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

TMP = tempfile.mkdtemp(prefix="studio_test_")
os.environ["AI_STUDIO_BASE"] = TMP
os.environ["STUDIO_PASSWORD"] = "correct-horse-battery"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from backend import app as appmod  # noqa: E402
from backend.auth import auth  # noqa: E402

PASSWORD = os.environ["STUDIO_PASSWORD"]


def ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@pytest.fixture(scope="session")
def media_dir():
    d = Path(TMP) / "src"
    d.mkdir(exist_ok=True)
    ff("-f", "lavfi", "-i", "color=c=red:s=640x360:r=25:d=4", "-f", "lavfi", "-i", "sine=f=440:d=4", "-shortest",
       "-c:v", "libx264", "-c:a", "aac", "-pix_fmt", "yuv420p", str(d / "red.mp4"))
    ff("-f", "lavfi", "-i", "color=c=blue:s=1280x720:r=30:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "blue.mp4"))
    ff("-f", "lavfi", "-i", "sine=f=880:d=6", "-c:a", "libmp3lame", str(d / "music.mp3"))
    ff("-f", "lavfi", "-i", "color=c=green:s=400x400:d=1", "-frames:v", "1", str(d / "green.png"))
    (d / "garbage.mp4").write_bytes(b"this is not a video" * 50)
    (d / "notes.txt").write_text("hello")
    return d


@pytest.fixture()
def client():
    auth._sessions.clear()
    auth._failures.clear()
    auth._locked_until.clear()
    return TestClient(appmod.app)


@pytest.fixture()
def authed(client):
    r = client.post("/api/auth/login", json={"password": PASSWORD})
    assert r.status_code == 200
    client.headers["Authorization"] = "Bearer " + r.json()["token"]
    return client


@pytest.fixture()
def upload(authed, media_dir):
    def _up(name, mime="application/octet-stream"):
        with open(media_dir / name, "rb") as fh:
            r = authed.post("/api/editor/upload", files={"file": (name, fh, mime)})
        assert r.status_code == 200, r.text
        return r.json()
    return _up


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(TMP, ignore_errors=True)
