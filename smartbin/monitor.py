"""
Filesystem monitor for SmartBin.

Uses watchdog to observe a target folder in real-time and trigger
versioning on file create/modify/delete/move events.
"""

import os
import time
import threading

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from .metadata import MetadataStore
from .versioning import version_file, store_tombstone
from .utils import is_inside_smartbin, relative_key


_DEBOUNCE_SECONDS = 1.0


class _SmartBinHandler(FileSystemEventHandler):
    """Handles watchdog events and delegates to the versioning engine."""

    def __init__(self, target_folder, store, log_callback=None):
        super().__init__()
        self.target = os.path.normpath(target_folder)
        self.store = store
        self.log = log_callback or (lambda msg: None)
        self._last_event = {}
        self._lock = threading.Lock()

    def _debounce(self, path):
        now = time.time()
        with self._lock:
            last = self._last_event.get(path, 0)
            if now - last < _DEBOUNCE_SECONDS:
                return True
            self._last_event[path] = now
        return False

    def _should_ignore(self, path):
        if is_inside_smartbin(path, self.target):
            return True
        if os.path.isdir(path):
            return True
        return False

    def on_created(self, event):
        if self._should_ignore(event.src_path) or self._debounce(event.src_path):
            return
        key = relative_key(event.src_path, self.target)
        self.log(f"  [CREATED]  {key}")
        try:
            version_file(event.src_path, key, self.store, event="created")
        except Exception as e:
            self.log(f"  [ERROR]    {key}: {e}")

    def on_modified(self, event):
        if self._should_ignore(event.src_path) or self._debounce(event.src_path):
            return
        key = relative_key(event.src_path, self.target)
        self.log(f"  [MODIFIED] {key}")
        try:
            version_file(event.src_path, key, self.store, event="modified")
        except Exception as e:
            self.log(f"  [ERROR]    {key}: {e}")

    def on_deleted(self, event):
        if self._should_ignore(event.src_path):
            return
        key = relative_key(event.src_path, self.target)
        latest = self.store.latest_version(key)
        if latest is None:
            return
        self.log(f"  [DELETED]  {key}")
        try:
            store_tombstone(key, self.store, latest.get("hash_after"))
        except Exception as e:
            self.log(f"  [ERROR]    {key}: {e}")

    def on_moved(self, event):
        if self._should_ignore(event.src_path) and self._should_ignore(event.dest_path):
            return
        old_key = relative_key(event.src_path, self.target)
        new_key = relative_key(event.dest_path, self.target)
        self.log(f"  [MOVED]    {old_key} -> {new_key}")
        latest = self.store.latest_version(old_key)
        if latest:
            store_tombstone(old_key, self.store, latest.get("hash_after"))
        if os.path.exists(event.dest_path) and not os.path.isdir(event.dest_path):
            try:
                version_file(event.dest_path, new_key, self.store, event="created")
            except Exception as e:
                self.log(f"  [ERROR]    {new_key}: {e}")


def initial_baseline(target_folder, store, log_callback=None):
    """Walk target folder and baseline every un-versioned file."""
    log = log_callback or (lambda msg: None)
    count = 0
    for root, dirs, files in os.walk(target_folder):
        dirs[:] = [d for d in dirs if d != ".smartbin"]
        for fname in files:
            fpath = os.path.join(root, fname)
            key = relative_key(fpath, target_folder)
            if store.latest_version(key) is None:
                log(f"  [BASELINE] {key}")
                version_file(fpath, key, store, event="created")
                count += 1
    return count


def start_watching(target_folder, store, log_callback=None):
    """Start a watchdog observer. Returns the observer (call .stop() to shut down)."""
    handler = _SmartBinHandler(target_folder, store, log_callback)
    observer = Observer()
    observer.schedule(handler, target_folder, recursive=True)
    observer.start()
    return observer
