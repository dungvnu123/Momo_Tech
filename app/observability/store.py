"""Per-application, bounded metadata storage; model callbacks never perform I/O."""

from collections import deque
from datetime import datetime, timezone
import json
from math import isfinite
from pathlib import Path
from queue import Empty, Queue
import re
from threading import Event, Lock, Thread
from uuid import uuid4

from .usage import TOKEN_FIELDS, TRACE_FIELDS, _count, _label, _FINISH_REASONS


def _timestamp(value):
    if isinstance(value, str) and len(value) <= 40:
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is not None:
                return parsed.astimezone(timezone.utc).isoformat(timespec="milliseconds")
        except ValueError:
            pass
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sanitize_record(value, *, stored=False):
    """Copy only bounded usage metadata; never retain the original dictionary."""
    if not isinstance(value, dict) or value.get("event") != "llm_usage":
        return None
    record_id = value.get("record_id") if stored else None
    if not isinstance(record_id, str) or not re.fullmatch(r"[0-9a-f]{32}", record_id):
        record_id = uuid4().hex
    result = {"event": "llm_usage", "record_id": record_id, "timestamp": _timestamp(value.get("timestamp"))}
    for field in ("feature", "model", "response_id", "error_code"):
        result[field] = _label(value.get(field))
    for field in TRACE_FIELDS:
        identifier = value.get(field)
        if isinstance(identifier, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", identifier):
            result[field] = identifier
    for field in (*TOKEN_FIELDS, "attempt"):
        count = _count(value.get(field))
        result[field] = count if count is not None and count <= 2**63 - 1 else None
    status = value.get("status_code")
    result["status_code"] = status if type(status) is int and 100 <= status <= 599 else None
    finish = value.get("finish_reason")
    result["finish_reason"] = finish if isinstance(finish, str) and finish in _FINISH_REASONS else None
    duration = value.get("duration_ms")
    try:
        result["duration_ms"] = round(duration, 2) if type(duration) in (int, float) and isfinite(duration) and duration >= 0 else None
    except OverflowError:
        result["duration_ms"] = None
    return result


class UsageStore:
    """One process owns one path; rotated files supplement a recent in-memory view.

    ``backup_count`` excludes the active file. Closing flushes queued writes for
    at most ``close_timeout`` seconds; this is bounded telemetry, not a ledger.
    """

    def __init__(self, path=None, *, max_records=10_000, max_bytes=5 * 1024 * 1024,
                 backup_count=3, queue_size=1024, close_timeout=2.0):
        for name, value in (("max_records", max_records), ("max_bytes", max_bytes), ("queue_size", queue_size)):
            if type(value) is not int or value < 1:
                raise ValueError(name + " must be positive")
        if type(backup_count) is not int or backup_count < 0:
            raise ValueError("backup_count must not be negative")
        if type(close_timeout) not in (int, float) or not isfinite(close_timeout) or close_timeout < 0:
            raise ValueError("close_timeout must be finite and nonnegative")
        self.path = Path(path) if path is not None else None
        self.max_records, self.max_bytes, self.backup_count = max_records, max_bytes, backup_count
        self.close_timeout = close_timeout
        self._records = deque(maxlen=max_records)
        self._queue = Queue(maxsize=queue_size)
        self._lock, self._stop = Lock(), Event()
        self._thread = None
        self._started = self._closed = False
        self._available = self._degraded = self._shutdown_incomplete = False
        self._dropped = self._queue_dropped = self._io_errors = self._load_errors = 0
        self._rejected = self._evicted = self._written = self._loaded = 0

    def _rotation(self, number):
        return self.path.with_name(self.path.name + "." + str(number))

    def _load(self):
        loaded = deque(maxlen=self.max_records)
        for path in [*(self._rotation(n) for n in range(self.backup_count, 0, -1)), self.path]:
            try:
                with path.open("rb") as source:
                    size = source.seek(0, 2)
                    offset = max(0, size - self.max_bytes)
                    source.seek(offset)
                    lines = source.read(self.max_bytes).splitlines()
                if offset:
                    lines = lines[1:]  # The bounded tail may start mid-record.
                for line in lines:
                    try:
                        item = sanitize_record(json.loads(line), stored=True)
                    except (ValueError, RecursionError, OverflowError):
                        item = None
                    if item is not None:
                        loaded.append(item)
                    else:
                        self._load_errors += 1
                        self._degraded = True
            except FileNotFoundError:
                continue
            except OSError:
                self._load_errors += 1
                self._degraded = True
        return loaded

    def start(self):
        with self._lock:
            if self._started or self._closed:
                return
            self._started = True
        if self.path is None:
            return
        loaded = self._load()
        with self._lock:
            current = list(self._records)
            self._records = deque([*loaded, *current], maxlen=self.max_records)
            self._loaded = len(loaded)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("ab"):
                pass
            self._available = True
        except OSError:
            self._io_errors += 1
            self._degraded = True
        try:
            self._thread = Thread(target=self._writer, name="llm-usage-writer", daemon=True)
            self._thread.start()
        except Exception:
            with self._lock:
                self._available = False
                self._degraded = True

    def record(self, record):
        """Append to memory and enqueue immediately; never wait for disk or space."""
        try:
            item = sanitize_record(record)
            with self._lock:
                if item is None:
                    self._rejected += 1
                    return
                self._evicted += len(self._records) == self.max_records
                self._records.append(item)
                if self.path is None:
                    return
                if self._closed or not self._started:
                    self._dropped += 1
                    self._degraded = True
                    return
                try:
                    self._queue.put_nowait(item)
                except Exception:
                    self._dropped += 1
                    self._queue_dropped += 1
                    self._degraded = True
        except Exception:
            # A telemetry callback must not alter the model result or retry path.
            with self._lock:
                self._rejected += 1
                self._degraded = True

    def _append(self, record):
        encoded = (json.dumps(record, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        if len(encoded) > self.max_bytes:
            raise OSError("Usage record exceeds configured rotation size")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        size = self.path.stat().st_size if self.path.exists() else 0
        if size + len(encoded) > self.max_bytes:
            if self.backup_count:
                self._rotation(self.backup_count).unlink(missing_ok=True)
                for number in range(self.backup_count - 1, 0, -1):
                    source = self._rotation(number)
                    if source.exists():
                        source.replace(self._rotation(number + 1))
                if self.path.exists():
                    self.path.replace(self._rotation(1))
            else:
                self.path.unlink(missing_ok=True)
        with self.path.open("ab") as destination:
            destination.write(encoded)

    def _writer(self):
        while not self._stop.is_set() or not self._queue.empty():
            try:
                item = self._queue.get(timeout=.05)
            except Empty:
                continue
            try:
                self._append(item)
                with self._lock:
                    self._written += 1
                    self._available = True
            except Exception:
                with self._lock:
                    self._io_errors += 1
                    self._dropped += 1
                    self._available = False
                    self._degraded = True
            finally:
                self._queue.task_done()

    def close(self):
        with self._lock:
            self._closed = True
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.ident is not None:
            thread.join(timeout=self.close_timeout)
            with self._lock:
                self._shutdown_incomplete = thread.is_alive()
                self._degraded |= self._shutdown_incomplete
        else:
            while True:
                try:
                    self._queue.get_nowait()
                except Empty:
                    break
                self._queue.task_done()
                with self._lock:
                    self._dropped += 1
                    self._degraded = True

    def snapshot(self):
        with self._lock:
            records = tuple(self._records)
            storage = {
                "retained_records": len(records), "max_records": self.max_records,
                "dropped_records": self._dropped, "queue_dropped_records": self._queue_dropped,
                "persistence_enabled": self.path is not None, "path_configured": self.path is not None,
                "persistence_available": self._available, "persistence_degraded": self._degraded,
                "io_errors": self._io_errors, "load_errors": self._load_errors,
                "rejected_records": self._rejected, "evicted_records": self._evicted,
                "written_records": self._written, "history_loaded_records": self._loaded,
                "queued_records": self._queue.qsize(), "queue_capacity": self._queue.maxsize,
                "max_bytes": self.max_bytes, "backup_count": self.backup_count,
                "started": self._started, "closed": self._closed,
                "shutdown_incomplete": self._shutdown_incomplete,
            }
        return {"records": [dict(record) for record in records], "storage": storage}
