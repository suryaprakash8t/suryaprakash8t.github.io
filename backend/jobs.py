"""In-memory job store + single-worker queues (one GPU job at a time, one export at a time)."""
import queue
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Callable


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobCancelled(Exception):
    pass


class JobStore:
    def __init__(self, max_jobs: int = 300):
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._max = max_jobs

    def create(self, kind: str, **fields) -> dict:
        job = {
            "job_id": uuid.uuid4().hex, "kind": kind, "status": "queued", "progress": 0,
            "message": "Queued", "created_at": now_iso(), "started_at": None, "finished_at": None,
            "output": None, "error": None, "error_code": None, "cancel_requested": False, **fields,
        }
        with self._lock:
            self._jobs[job["job_id"]] = job
            if len(self._jobs) > self._max:
                done = [j for j in self._jobs.values() if j["status"] in ("completed", "failed", "cancelled")]
                for old in sorted(done, key=lambda j: j["created_at"])[: len(self._jobs) - self._max]:
                    self._jobs.pop(old["job_id"], None)
        return job

    def update(self, job_id: str, **fields):
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(fields)

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def list(self, limit: int = 50, kind: str | None = None) -> list[dict]:
        with self._lock:
            items = [dict(j) for j in self._jobs.values() if kind is None or j["kind"] == kind]
        items.sort(key=lambda j: j["created_at"], reverse=True)
        return items[:limit]

    def queue_position(self, job_id: str) -> int:
        with self._lock:
            queued = sorted((j for j in self._jobs.values() if j["status"] == "queued"), key=lambda j: j["created_at"])
        for i, j in enumerate(queued):
            if j["job_id"] == job_id:
                return i + 1
        return 0


class Worker:
    """Runs jobs one at a time on a daemon thread so the API never blocks."""

    def __init__(self, store: JobStore, name: str):
        self.store = store
        self._q: "queue.Queue[tuple[str, Callable]]" = queue.Queue()
        self._thread = threading.Thread(target=self._loop, name=name, daemon=True)
        self._thread.start()

    def submit(self, job_id: str, fn: Callable[[Callable[[int, str | None], None]], str | None]):
        self._q.put((job_id, fn))

    def _loop(self):
        while True:
            job_id, fn = self._q.get()
            job = self.store.get(job_id)
            if not job or job["status"] == "cancelled":
                continue
            self.store.update(job_id, status="running", started_at=now_iso(), message="Starting…")

            def progress(percent: int, message: str | None = None):
                current = self.store.get(job_id)
                if current and current.get("cancel_requested"):
                    raise JobCancelled()
                fields = {"progress": max(0, min(100, int(percent)))}
                if message:
                    fields["message"] = message
                self.store.update(job_id, **fields)

            try:
                output = fn(progress)
                self.store.update(job_id, status="completed", progress=100, output=output,
                                  message="Done", finished_at=now_iso())
            except JobCancelled:
                self.store.update(job_id, status="cancelled", message="Cancelled", finished_at=now_iso())
            except Exception as exc:  # noqa: BLE001 - surface every failure to the UI
                code = getattr(exc, "code", None) or "error"
                self.store.update(job_id, status="failed", error=str(exc)[:1500], error_code=code,
                                  message=str(exc)[:300], finished_at=now_iso())
