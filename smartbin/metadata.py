"""
Metadata store for SmartBin.

Persists version history as a JSON file inside ``.smartbin/metadata.json``.
Each tracked file gets a list of version records that describe what changed,
when, and where the snapshot or delta is stored on disk.
"""

import json
import os
import threading
from datetime import datetime, timezone
from typing import Any

from .utils import smartbin_path

_LOCK = threading.Lock()


# ── Version record factory ───────────────────────────────────────────

def make_version_record(
    version: int,
    event: str,
    storage_type: str,
    storage_path: str,
    hash_before: str | None,
    hash_after: str | None,
) -> dict[str, Any]:
    """Create a single version-history entry."""
    return {
        "version": version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,           # created | modified | deleted | moved | rollback
        "type": storage_type,     # baseline | delta | tombstone
        "storage": storage_path,  # relative to .smartbin/
        "hash_before": hash_before,
        "hash_after": hash_after,
    }


# ── MetadataStore ────────────────────────────────────────────────────

class MetadataStore:
    """Thread-safe JSON metadata store."""

    def __init__(self, target_folder: str):
        self.target_folder = os.path.normpath(target_folder)
        self._sb = smartbin_path(self.target_folder)
        self._path = os.path.join(self._sb, "metadata.json")
        self._data: dict[str, Any] = {}
        self._load()

    # ── persistence ──────────────────────────────────────────────────

    def _load(self) -> None:
        if os.path.exists(self._path):
            with open(self._path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        else:
            self._data = {
                "config": {
                    "target_folder": self.target_folder,
                    "baseline_interval": 5,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                },
                "files": {},
            }
            self._save()

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2, ensure_ascii=False)

    # ── public API ───────────────────────────────────────────────────

    @property
    def baseline_interval(self) -> int:
        return self._data["config"].get("baseline_interval", 5)

    def files(self) -> dict[str, Any]:
        """Return the files dict (file_key → {versions: [...]})."""
        return self._data.setdefault("files", {})

    def get_versions(self, file_key: str) -> list[dict]:
        """Return the version list for *file_key*, or empty list."""
        entry = self.files().get(file_key)
        if entry is None:
            return []
        return entry.get("versions", [])

    def next_version(self, file_key: str) -> int:
        """Return the next version number for *file_key*."""
        versions = self.get_versions(file_key)
        if not versions:
            return 1
        return versions[-1]["version"] + 1

    def add_version(self, file_key: str, record: dict) -> None:
        """Append a version record and persist."""
        with _LOCK:
            files = self.files()
            if file_key not in files:
                files[file_key] = {"versions": []}
            files[file_key]["versions"].append(record)
            self._save()

    def all_file_keys(self) -> list[str]:
        """Return a sorted list of all tracked file keys."""
        return sorted(self.files().keys())

    def latest_version(self, file_key: str) -> dict | None:
        """Return the most recent version record, or None."""
        versions = self.get_versions(file_key)
        return versions[-1] if versions else None

    def get_version(self, file_key: str, version_num: int) -> dict | None:
        """Return a specific version record by number, or None."""
        for v in self.get_versions(file_key):
            if v["version"] == version_num:
                return v
        return None

    def reload(self) -> None:
        """Re-read metadata from disk."""
        with _LOCK:
            self._load()
