"""One record per candidate: an append-only JSONL log plus a final JSON summary.

records/<id>.jsonl   every event as it happens (survives a crash)
records/<id>.json    the summary, written when the candidate is done
"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Record:
    def __init__(self, folder, kind="show"):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.id = datetime.now().strftime("%Y%m%d-%H%M%S")
        while (self.folder / f"{self.id}.jsonl").exists():
            self.id += "b"
        self.started = time.monotonic()
        self.data = {"id": self.id, "kind": kind, "started_at": _now(), "status": "running",
                     "designation": None, "questions": [], "transcript": [], "pauses": [], "reply_delays": [],
                     "evidence": [], "verdict": None, "errors": []}
        self._log = open(self.folder / f"{self.id}.jsonl", "a", encoding="utf-8")

    def _write(self, kind, **fields):
        line = {"t": round(time.monotonic() - self.started, 2), "type": kind, **fields}
        self._log.write(json.dumps(line, ensure_ascii=False) + "\n")
        self._log.flush()
        return line

    def event(self, kind, **fields):
        self._write(kind, **fields)

    def set(self, **fields):
        self.data.update(fields)
        self._write("set", **fields)

    def turn(self, speaker, text):
        line = self._write("turn", speaker=speaker, text=text)
        self.data["transcript"].append({"speaker": speaker, "text": text, "t": line["t"]})

    def pause(self, seconds, after):
        self._write("pause", seconds=round(seconds, 2), after=after)
        self.data["pauses"].append(round(seconds, 2))

    def reply_delay(self, seconds):
        """How long Reachy took to answer: the candidate stopped speaking, Reachy started."""
        self._write("reply_delay", seconds=round(seconds, 2))
        self.data["reply_delays"].append(round(seconds, 2))

    def error(self, source, exc):
        detail = f"{type(exc).__name__}: {exc}"[:200]
        self._write("error", source=source, detail=detail)
        self.data["errors"].append({"source": source, "detail": detail})

    def candidate_lines(self):
        return [t["text"] for t in self.data["transcript"] if t["speaker"] == "Candidate"]

    def longest_pause(self):
        return max(self.data["pauses"], default=0.0)

    def close(self, status="complete"):
        if self._log.closed:
            return
        self.data.update(status=status, ended_at=_now(), seconds=round(time.monotonic() - self.started, 1))
        self._write("closed", status=status)
        self._log.close()
        path = self.folder / f"{self.id}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)


def recent_question_ids(folder, candidates=5):
    """Question ids used by the last few candidates, so they are not repeated right away
    (visits that never reached the questions, such as false starts, do not count)."""
    used, counted = [], 0
    for path in sorted(Path(folder).glob("*.json"), reverse=True):
        try:
            ids = json.loads(path.read_text(encoding="utf-8")).get("questions", [])
        except (OSError, ValueError):
            continue
        if ids:
            used, counted = used + ids, counted + 1
            if counted == candidates:
                break
    return used
