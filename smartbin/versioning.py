"""
Versioning engine for SmartBin.

Handles two storage strategies:
  • **Delta** — stores a unified diff (text files).
  • **Baseline** — stores a full gzipped copy (binary files, initial
    snapshots, and every Nth text version for fast rollback).
"""

import difflib
import gzip
import os
from datetime import datetime, timezone

from .metadata import MetadataStore, make_version_record
from .utils import file_hash, is_text_file, smartbin_path


# ── helpers ──────────────────────────────────────────────────────────

def _ts() -> str:
    """Compact UTC timestamp for filenames."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")


def _ensure_dir(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)


# ── public API ───────────────────────────────────────────────────────

def store_baseline(
    file_path: str,
    file_key: str,
    store: MetadataStore,
    event: str = "created",
    hash_before: str | None = None,
) -> None:
    """
    Store a full gzipped copy of *file_path* as a baseline version.
    Used for: initial snapshots, binary files, and periodic text baselines.
    """
    sb = smartbin_path(store.target_folder)
    ver = store.next_version(file_key)
    rel = f"baselines/{file_key}/v{ver}_{_ts()}.gz"
    abs_path = os.path.join(sb, rel)
    _ensure_dir(abs_path)

    with open(file_path, "rb") as f_in:
        data = f_in.read()
    with gzip.open(abs_path, "wb") as f_out:
        f_out.write(data)

    h_after = file_hash(file_path)
    record = make_version_record(ver, event, "baseline", rel, hash_before, h_after)
    store.add_version(file_key, record)


def store_delta(
    file_path: str,
    file_key: str,
    store: MetadataStore,
    previous_content: str,
    hash_before: str,
) -> None:
    """
    Compute a unified diff between *previous_content* and the current
    content of *file_path*, then store it as a ``.patch`` file.

    Falls back to a baseline if the file is now unreadable as text.
    """
    try:
        with open(file_path, "r", encoding="utf-8", newline="") as f:
            raw = f.read().replace("\r\n", "\n")
        current_lines = raw.splitlines(keepends=True)
    except (UnicodeDecodeError, OSError):
        # File became binary — fall back to baseline
        store_baseline(file_path, file_key, store, event="modified", hash_before=hash_before)
        return

    prev_lines = previous_content.splitlines(keepends=True)
    diff = list(difflib.unified_diff(prev_lines, current_lines, lineterm=""))

    if not diff:
        return  # identical content — nothing to store

    sb = smartbin_path(store.target_folder)
    ver = store.next_version(file_key)
    rel = f"deltas/{file_key}/v{ver}_{_ts()}.patch"
    abs_path = os.path.join(sb, rel)
    _ensure_dir(abs_path)

    with open(abs_path, "w", encoding="utf-8") as f:
        f.write("\n".join(diff) + "\n")

    h_after = file_hash(file_path)
    record = make_version_record(ver, "modified", "delta", rel, hash_before, h_after)
    store.add_version(file_key, record)


def store_tombstone(
    file_key: str,
    store: MetadataStore,
    hash_before: str | None,
) -> None:
    """Record a deletion event (no file stored — just metadata)."""
    ver = store.next_version(file_key)
    record = make_version_record(ver, "deleted", "tombstone", "", hash_before, None)
    store.add_version(file_key, record)


def version_file(
    file_path: str,
    file_key: str,
    store: MetadataStore,
    event: str = "modified",
) -> None:
    """
    High-level entry point: decide whether to store a delta or baseline
    for the given file and event, then do it.
    """
    latest = store.latest_version(file_key)

    # ── first time seeing this file ──────────────────────────────────
    if latest is None or event == "created":
        store_baseline(file_path, file_key, store, event="created")
        return

    # ── deletion ─────────────────────────────────────────────────────
    if event == "deleted":
        store_tombstone(file_key, store, latest.get("hash_after"))
        return

    # ── modification ─────────────────────────────────────────────────
    cur_hash = file_hash(file_path)
    if cur_hash == latest.get("hash_after"):
        return  # content unchanged

    next_ver = store.next_version(file_key)
    interval = store.baseline_interval

    if not is_text_file(file_path):
        # Binary → always baseline
        store_baseline(file_path, file_key, store, event="modified",
                       hash_before=latest.get("hash_after"))
        return

    # Text file: delta normally, baseline every N versions
    if next_ver % interval == 1 or next_ver == 1:
        store_baseline(file_path, file_key, store, event="modified",
                       hash_before=latest.get("hash_after"))
    else:
        # Reconstruct previous content from latest baseline + patches
        prev_content = reconstruct_content(file_key, store, latest["version"])
        if prev_content is None:
            # Can't reconstruct — just store a baseline
            store_baseline(file_path, file_key, store, event="modified",
                           hash_before=latest.get("hash_after"))
        else:
            store_delta(file_path, file_key, store, prev_content,
                        latest.get("hash_after", ""))


# ── Reconstruction (used by rollback and delta computation) ──────────

def reconstruct_content(
    file_key: str,
    store: MetadataStore,
    target_version: int,
) -> str | None:
    """
    Reconstruct the text content of *file_key* at *target_version*.

    Algorithm:
      1. Find the nearest baseline at or before *target_version*.
      2. Read and decompress the baseline.
      3. Sequentially apply each delta patch from baseline+1 → target.

    Returns None if reconstruction is impossible (binary file, missing data).
    """
    versions = store.get_versions(file_key)
    if not versions:
        return None

    # Find nearest baseline ≤ target_version
    baseline_rec = None
    for v in versions:
        if v["version"] <= target_version and v["type"] == "baseline":
            baseline_rec = v

    if baseline_rec is None:
        return None

    sb = smartbin_path(store.target_folder)
    baseline_path = os.path.join(sb, baseline_rec["storage"])

    try:
        with gzip.open(baseline_path, "rb") as f:
            content = f.read().decode("utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return None

    # Apply deltas from baseline_version+1 up to target_version
    for v in versions:
        if v["version"] <= baseline_rec["version"]:
            continue
        if v["version"] > target_version:
            break
        if v["type"] != "delta":
            continue

        patch_path = os.path.join(sb, v["storage"])
        try:
            with open(patch_path, "r", encoding="utf-8") as f:
                patch_text = f.read()
        except OSError:
            return None

        content = _apply_patch(content, patch_text)

    return content


def _apply_patch(original: str, patch_text: str) -> str:
    """
    Apply a unified diff *patch_text* to *original* and return the result.

    This is a simplified patch applicator that handles standard unified
    diff hunks produced by ``difflib.unified_diff``.
    """
    orig_lines = original.splitlines(keepends=True)
    patch_lines = patch_text.splitlines()

    result: list[str] = []
    orig_idx = 0  # current position in orig_lines
    patch_idx = 0

    while patch_idx < len(patch_lines):
        line = patch_lines[patch_idx]

        # Skip header lines (--- / +++ / diff)
        if line.startswith("--- ") or line.startswith("+++ ") or line.startswith("diff "):
            patch_idx += 1
            continue

        # Parse hunk header: @@ -start,count +start,count @@
        if line.startswith("@@ "):
            parts = line.split()
            old_range = parts[1]  # e.g. -1,5
            old_start = int(old_range.split(",")[0].lstrip("-"))
            # Copy unchanged lines before this hunk
            target_idx = old_start - 1  # 0-indexed
            while orig_idx < target_idx and orig_idx < len(orig_lines):
                result.append(orig_lines[orig_idx])
                orig_idx += 1
            patch_idx += 1
            continue

        if line.startswith("-"):
            # Remove line from original
            orig_idx += 1
            patch_idx += 1
        elif line.startswith("+"):
            # Add new line
            result.append(line[1:] + "\n")
            patch_idx += 1
        else:
            # Context line (starts with space or is empty)
            if orig_idx < len(orig_lines):
                result.append(orig_lines[orig_idx])
            orig_idx += 1
            patch_idx += 1

    # Append any remaining original lines
    while orig_idx < len(orig_lines):
        result.append(orig_lines[orig_idx])
        orig_idx += 1

    return "".join(result)


def read_baseline(file_key: str, store: MetadataStore, version_num: int) -> bytes | None:
    """Read the raw bytes of a baseline version (for binary rollback)."""
    rec = store.get_version(file_key, version_num)
    if rec is None or rec["type"] != "baseline":
        return None
    sb = smartbin_path(store.target_folder)
    path = os.path.join(sb, rec["storage"])
    try:
        with gzip.open(path, "rb") as f:
            return f.read()
    except OSError:
        return None
