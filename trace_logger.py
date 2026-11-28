"""Append one JSON line per run to traces/level{N}.jsonl (shared trace format).

Record format (Interface 2):
{"run_id", "timestamp", "level", "test_id", "query",
 "steps": [{"step", "type", "tool", "arguments", "effect", "ok", "error",
            "tokens", "duration_s", "result"}],
 "answer", "citations", "stop_reason", "usage", "latency_s"}
"""
import json
import os
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRACE_DIR = Path(os.getenv("TRACE_DIR", ROOT / "traces"))
MAX_FIELD_CHARS = 2000


def new_run_id():
    return uuid.uuid4().hex[:12]


def _shorten(value):
    """Keep traces readable: long strings are truncated, structure is kept."""
    if isinstance(value, str):
        return value if len(value) <= MAX_FIELD_CHARS else value[:MAX_FIELD_CHARS] + "...[truncated]"
    if isinstance(value, dict):
        return {k: _shorten(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_shorten(v) for v in value]
    return value


def log_run(record, trace_dir=None):
    """Append a run record and return the path written to. Never raises."""
    try:
        directory = Path(trace_dir) if trace_dir is not None else TRACE_DIR
        directory.mkdir(parents=True, exist_ok=True)
        record = dict(record)
        record.setdefault("run_id", new_run_id())
        record.setdefault("timestamp", time.strftime("%Y-%m-%dT%H:%M:%S"))
        path = directory / f"level{record.get('level', 'x')}.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(_shorten(record), ensure_ascii=False, default=str) + "\n")
        return path
    except OSError:
        return None


def read_runs(level, trace_dir=None):
    """Load all records of one level (handy for error analysis and the UI)."""
    directory = Path(trace_dir) if trace_dir is not None else TRACE_DIR
    path = directory / f"level{level}.jsonl"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
