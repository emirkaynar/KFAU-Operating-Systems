"""
Rollback engine for SmartBin.

Provides single-file and whole-folder restore operations by
reconstructing file contents from stored baselines and deltas.
"""

import gzip
import os
from datetime import datetime, timezone

from .metadata import MetadataStore, make_version_record
from .utils import file_hash, is_text_file, smartbin_path
from .versioning import read_baseline, reconstruct_content


def rollback_file(
    file_key: str,
    store: MetadataStore,
    target_version: int | None = None,
) -> tuple[bool, str]:
    """
    Restore *file_key* to *target_version* (default: previous version).

    Returns ``(success, message)``.
    """
    versions = store.get_versions(file_key)
    if not versions:
        return False, f"No version history for '{file_key}'."

    if target_version is None:
        # Default: one version back from latest
        if len(versions) < 2:
            target_version = versions[0]["version"]
        else:
            target_version = versions[-2]["version"]

    target_rec = store.get_version(file_key, target_version)
    if target_rec is None:
        return False, f"Version {target_version} not found for '{file_key}'."

    # If the target version was a deletion, remove the file
    if target_rec["type"] == "tombstone":
        abs_path = os.path.join(store.target_folder, file_key.replace("/", os.sep))
        if os.path.exists(abs_path):
            os.remove(abs_path)
        _record_rollback(file_key, store, target_version)
        return True, f"Rolled back '{file_key}' to v{target_version} (deleted state)."

    # Try text reconstruction first
    content_str = reconstruct_content(file_key, store, target_version)
    abs_path = os.path.join(store.target_folder, file_key.replace("/", os.sep))

    if content_str is not None:
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        with open(abs_path, "w", encoding="utf-8") as f:
            f.write(content_str)
        _record_rollback(file_key, store, target_version)
        return True, f"Rolled back '{file_key}' to v{target_version}."

    # Fall back to binary baseline
    data = read_baseline(file_key, store, target_version)
    if data is None:
        # Search backwards for nearest baseline
        for v in reversed(versions):
            if v["version"] <= target_version and v["type"] == "baseline":
                data = read_baseline(file_key, store, v["version"])
                if data is not None:
                    break

    if data is None:
        return False, f"Cannot reconstruct '{file_key}' at v{target_version}."

    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    with open(abs_path, "wb") as f:
        f.write(data)
    _record_rollback(file_key, store, target_version)
    return True, f"Rolled back '{file_key}' to v{target_version}."


def rollback_all(
    store: MetadataStore,
    target_timestamp: str | None = None,
) -> list[tuple[str, bool, str]]:
    """
    Restore every tracked file to its state at *target_timestamp*.

    If *target_timestamp* is None, rolls back every file by one version.

    Returns a list of ``(file_key, success, message)`` tuples.
    """
    results = []

    for file_key in store.all_file_keys():
        versions = store.get_versions(file_key)
        if not versions:
            continue

        if target_timestamp is None:
            # Roll back one version
            ok, msg = rollback_file(file_key, store)
            results.append((file_key, ok, msg))
        else:
            # Find the latest version at or before the timestamp
            target_ver = None
            for v in versions:
                if v["timestamp"] <= target_timestamp:
                    target_ver = v["version"]
                else:
                    break
            if target_ver is not None:
                ok, msg = rollback_file(file_key, store, target_ver)
                results.append((file_key, ok, msg))
            else:
                results.append((file_key, False, "No version at or before that timestamp."))

    return results


def _record_rollback(file_key: str, store: MetadataStore, target_version: int) -> None:
    """Record a rollback event in the metadata."""
    abs_path = os.path.join(store.target_folder, file_key.replace("/", os.sep))
    h_after = file_hash(abs_path) if os.path.exists(abs_path) else None
    ver = store.next_version(file_key)
    record = make_version_record(
        ver, "rollback", "baseline" if h_after else "tombstone",
        f"(rollback to v{target_version})", None, h_after,
    )
    store.add_version(file_key, record)
