# The Smart Recycle Bin in Modern File Systems
by **Mustafa Emir Kaynar** - 222010020068

## 1. Introduction
Every operating system provides a "recycle bin" or "trash" mechanism, but these are rudimentary - they simply move deleted files to a hidden folder and lose all intermediate modification history. When a user accidentally overwrites a file or needs to recover a previous version, the recycle bin offers nothing.

This project implements **SmartBin**, a user-space file versioning system that monitors a folder in real-time, stores space-efficient deltas (for text files) or compressed snapshots (for binary files), and provides instant rollback to any previous version - all without requiring a full backup infrastructure.

## 2. Background: How Production Systems Handle Versioning
Modern operating systems use two core techniques to preserve file history at scale: **journaling** and **snapshotting**.

### 2.1 Journaling
A **journal** (or write-ahead log) records every pending change *before* it is committed to the main file system structures. If the system crashes mid-write, the journal replays or discards incomplete operations on the next boot.

- **NTFS (Windows)** maintains a `$LogFile` that journals metadata transactions (file creation, deletion, attribute changes). The `$UsnJrnl` (Update Sequence Number Journal) provides a chronological stream of change events that applications can subscribe to.

- **ext4 (Linux)** uses a circular journal (`jbd2`) that can operate in three modes: `journal` (data + metadata), `ordered` (metadata journaled, data written first), and `writeback` (metadata only, fastest).

- **APFS (macOS)** uses a copy-on-write (CoW) model instead of a traditional journal - every write creates a new block, and the superblock pointer is atomically swapped.

> [!important]
> Journals protect **filesystem integrity** (preventing corruption), not **user data history**. They do not let you "undo" a file edit.

<div class="page-break" style="page-break-before: always;"></div>

### 2.2 Snapshotting
A **snapshot** captures the entire state of a volume or directory at a specific moment. Unlike full backups, snapshots are space-efficient because they share unchanged data blocks with the live filesystem.

**How block-level sharing works:**
When a snapshot is taken, no data is actually copied. The system records pointers to the current data blocks. When a block is later modified, the *original* block is preserved (or redirected) so the snapshot still references the old data. Only the *changed* blocks consume additional space.

| System                          | Mechanism                                                | Granularity                              | Space Efficiency                                              |
| ------------------------------- | -------------------------------------------------------- | ---------------------------------------- | ------------------------------------------------------------- |
| **Windows Shadow Copies (VSS)** | Copy-on-write at block level via Volume Snapshot Service | Entire volume                            | Stores only changed blocks; old blocks redirected             |
| **macOS Time Machine**          | Hardlink-based snapshots + APFS snapshots                | Per-file (hardlinks) / per-volume (APFS) | Unchanged files share inodes; APFS shares blocks              |
| **ZFS / Btrfs**                 | Native CoW with snapshot subvolumes                      | Block-level                              | Near-zero overhead - snapshots are just frozen metadata trees |

### 2.3 Gap Addressed by SmartBin
These production systems operate at the **kernel/filesystem driver level** and require administrator privileges, specific filesystem formats, or scheduled tasks. SmartBin operates entirely in **user space** using standard file I/O, making it:

- Portable across any OS with Python
- Applicable to any folder on any filesystem
- Transparent - no special drivers or permissions
<div class="page-break" style="page-break-before: always;"></div>

## 3. Design
### 3.1 Architecture

```mermaid

graph TD

    A["Target Folder"] -->|"watchdog events"| B["Monitor<br/>(watchdog Observer)"]

    B -->|"text file changed"| C["Delta Engine<br/>(difflib unified_diff)"]

    B -->|"binary file changed"| D["Baseline Engine<br/>(gzip full copy)"]

    B -->|"file deleted"| E["Tombstone<br/>(metadata only)"]

    C --> F[".smartbin/deltas/"]

    D --> G[".smartbin/baselines/"]

    E --> H[".smartbin/metadata.json"]

    F --> H

    G --> H

    I["CLI"] -->|"rollback / log / diff"| H

    I -->|"reconstruct file"| F

    I -->|"restore binary"| G

```

### 3.2 Storage Strategy
SmartBin classifies each file as **text** or **binary** (via UTF-8 decode probe on the first 8 KB) and applies a different strategy:

| File Type                   | Storage Method               | Rationale                                                            |
| --------------------------- | ---------------------------- | -------------------------------------------------------------------- |
| **Text, normal version**    | Unified diff (`.patch`)      | Diffs are tiny - a 1-line change in a 1000-line file stores ~5 lines |
| **Text, every 5th version** | Full gzipped copy (baseline) | Bounds rollback cost - never need to replay more than 4 patches      |
| **Binary**                  | Full gzipped copy            | Binary diffs are fragile; gzip typically achieves 60-80% compression |
| **Deleted file**            | Tombstone (metadata record)  | No storage needed - just marks the event                             |
<div class="page-break" style="page-break-before: always;"></div>

### 3.3 Metadata Schema
All version history is persisted in `.smartbin/metadata.json`:

```json
{

  "config": {
    "target_folder": "D:\\Demo\\WatchedFolder",
    "baseline_interval": 5,
    "created_at": "2026-05-19T17:30:00+00:00"
  },
  "files": {
    "readme.txt": {
      "versions": [
        {
          "version": 1,
          "timestamp": "2026-05-19T17:31:00+00:00",
          "event": "created",
          "type": "baseline",
          "storage": "baselines/readme.txt/v1_20260519T173100.gz",
          "hash_before": null,
          "hash_after": "a1b2c3d4..."
        }
      ]
    }
  }
}
```

Each version record captures:
- **version**: monotonically increasing counter per file
- **event**: `created` | `modified` | `deleted` | `moved` | `rollback`
- **type**: `baseline` (full copy) | `delta` (unified diff) | `tombstone` (deletion marker)
- **hash_before / hash_after**: SHA-256 for change detection and deduplication

### 3.4 Rollback Algorithm
**Text file rollback to version N:**
1. Find the nearest baseline at or before version N.
2. Decompress the baseline to get the full file content.
3. Sequentially apply each delta patch from (baseline version + 1) through N.
4. Write the reconstructed content to the file.
5. Record a "rollback" event in metadata.

**Binary file rollback:** Directly decompress the baseline for the target version - no patching needed.

### 3.5 Debouncing
Text editors (VS Code, Notepad++, etc.) often trigger multiple rapid `write` events for a single user save. SmartBin applies a **1-second debounce** per file path - if the same file emits another event within 1 second, the duplicate is suppressed.

## 4. Implementation
### 4.1 Project Structure

```
smartbin/
├── __init__.py          # Package metadata
├── __main__.py          # python -m smartbin entry point
├── cli.py               # Argument parser + command dispatch
├── metadata.py          # Thread-safe JSON metadata store
├── monitor.py           # Watchdog-based filesystem observer
├── rollback.py          # Single-file and folder-wide restore
├── utils.py             # File classification, hashing, path helpers
└── versioning.py        # Delta engine + baseline engine + reconstruction
```

**Dependencies:** Only `watchdog` (filesystem monitoring). Everything else is Python standard library (`difflib`, `gzip`, `json`, `hashlib`, `argparse`, `ctypes`).

### 4.2 Key Code Walkthrough
**File classification** (`utils.py`) - determines delta vs. baseline strategy:

```python
def is_text_file(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower()
    if ext in _TEXT_EXTENSIONS:
        return True
    
    mime, _ = mimetypes.guess_type(path)
    if mime and mime.startswith("text/"):
        return True

    # Binary probe: try decoding first 8 KB as UTF-8
    try:
        with open(path, "rb") as f:
            chunk = f.read(8192)

        chunk.decode("utf-8")
        return True

    except (UnicodeDecodeError, OSError):
        return False
```

**Delta computation** (`versioning.py`) - unified diff between previous and current content:

```python

def store_delta(file_path, file_key, store, previous_content, hash_before):
    with open(file_path, "r", encoding="utf-8", newline="") as f:
        raw = f.read().replace("\r\n", "\n")

    current_lines = raw.splitlines(keepends=True)
    prev_lines = previous_content.splitlines(keepends=True)
    diff = list(difflib.unified_diff(prev_lines, current_lines, lineterm=""))

    if not diff:
        return  # identical - nothing to store

    # Write patch file
    with open(patch_path, "w", encoding="utf-8") as f:
        f.write("\n".join(diff) + "\n")
```

**Real-time monitoring** (`monitor.py`) - watchdog event handler with debouncing:

```python
class _SmartBinHandler(FileSystemEventHandler):
    def on_modified(self, event):
        if self._should_ignore(event.src_path) or self._debounce(event.src_path):
            return

        key = relative_key(event.src_path, self.target)
        version_file(event.src_path, key, self.store, event="modified")
```

**Content reconstruction** (`versioning.py`) - replays baseline + deltas:

```python
def reconstruct_content(file_key, store, target_version):
    # 1. Find nearest baseline ≤ target_version
    for v in versions:
        if v["version"] <= target_version and v["type"] == "baseline":
            baseline_rec = v

    # 2. Decompress baseline
    with gzip.open(baseline_path, "rb") as f:
        content = f.read().decode("utf-8").replace("\r\n", "\n")

    # 3. Apply each delta sequentially
    for v in versions:
        if baseline_rec["version"] < v["version"] <= target_version:
            if v["type"] == "delta":
                content = _apply_patch(content, patch_text)

    return content
```

### 4.3 CLI Interface

```
python -m smartbin init <folder>              # Initialize monitoring

python -m smartbin watch                      # Start real-time watcher

python -m smartbin status                     # Show tracked files count

python -m smartbin log [<file>]               # Show version history

python -m smartbin diff <file> [--version N]  # Show diff vs current

python -m smartbin rollback <file> [-v N]     # Restore single file

python -m smartbin rollback-all [-t T]        # Restore entire folder
```

## 5. Demo & Output
### 5.1 Initialization

```
============================================================

  SmartBin Initialized

============================================================

  Target folder : D:\Dev\KFAU-Operating-Systems\demo_folder

  Storage       : D:\Dev\KFAU-Operating-Systems\demo_folder\.smartbin

  [BASELINE] config.txt

  [BASELINE] readme.txt

  Baselined 2 file(s).
```

### 5.2 Version History After Multiple Edits

```
============================================================

  Version History

============================================================

  File: config.txt

  Ver   Event        Type       Timestamp
  ---- ----------- --------- -----------------------------
  1     created      baseline   2026-05-19T16:09:56
  2     modified     delta      2026-05-19T16:09:56

  File: readme.txt

  Ver   Event        Type       Timestamp
  ---- ----------- --------- -----------------------------
  1     created      baseline   2026-05-19T16:09:56
  2     modified     delta      2026-05-19T16:09:56
  3     modified     delta      2026-05-19T16:09:56
```

Notice `readme.txt` has 3 versions: v1 is a full baseline (gzipped copy), v2 and v3 are deltas (unified diffs). This means v2 and v3 store only the changed lines, not the entire file.

### 5.3 Inspecting a Stored Delta

```
Patch file: v2_20260519T160956.patch
  ---
  +++
  @@ -1,3 +1,4 @@

   Project: Smart Recycle Bin
   Author: Student
   Date: 2026-05-19
  +Version: 1.0 (updated)
```

This patch shows that version 2 only added one line (`Version: 1.0 (updated)`) - the three context lines are unchanged references, not stored copies. Total patch size: **~150 bytes** vs. a full copy that would be **~80 bytes** - but as files grow larger, the savings compound dramatically.

### 5.4 Rollback

```
============================================================

  Rollback readme.txt to version 1

============================================================

  Current content:

    Project: Smart Recycle Bin
    Author: Student (updated name)
    Date: 2026-05-20
    Version: 2.0
    Status: Complete

  Result: [SUCCESS] Rolled back 'readme.txt' to v1.

  After rollback:

    Project: Smart Recycle Bin
    Author: Student
    Date: 2026-05-19
```

The file is restored to its original state. A new version entry (v4, type `rollback`) is recorded in the metadata so the rollback itself is tracked.

### 5.5 Real-Time Watcher

```
============================================================

  SmartBin Watcher Active

============================================================

  Monitoring: D:\Dev\KFAU-Operating-Systems\demo_folder

  Press Ctrl+C to stop.


  [CREATED]  test_new.txt
  [MODIFIED] notes.txt
```

The watcher runs as a foreground process, printing events as they occur. Each event triggers automatic versioning.

### 5.6 Storage Layout

```
demo_folder/
├── .smartbin/                          # Hidden directory (Windows)
│   ├── metadata.json                   # Version history index
│   ├── baselines/
│   │   ├── config.txt/
│   │   │   └── v1_20260519T160956.gz   # Full gzipped copy (587 bytes)
│   │   └── readme.txt/
│   │       └── v1_20260519T160956.gz   # Full gzipped copy (612 bytes)
│   └── deltas/
│       ├── config.txt/
│       │   └── v2_20260519T160956.patch # Unified diff (148 bytes)
│       └── readme.txt/
│           ├── v2_20260519T160956.patch # Unified diff (152 bytes)
│           └── v3_20260519T160956.patch # Unified diff (241 bytes)
├── config.txt
└── readme.txt
```

## 6. Comparison with Production Systems

| Feature | SmartBin | Windows VSS | macOS Time Machine | ZFS Snapshots |
|---|---|---|---|---|
| **Level** | User-space (Python) | Kernel driver | Kernel + daemon | Filesystem driver |
| **Granularity** | Per-file, per-change | Per-volume snapshot | Per-file (hourly) | Per-dataset snapshot |
| **Space** | Deltas for text, gzip for binary | Copy-on-write blocks | Hardlinks + CoW (APFS) | CoW blocks |
| **Rollback** | Any version, any file | Restore full snapshot | Browse by time | Clone + rollback |
| **Requires admin** | No | Yes | No (but needs backup disk) | Yes (pool admin) |
| **Cross-platform** | Yes (Python) | Windows only | macOS only | Linux/FreeBSD |
| **Real-time** | Yes (watchdog) | Scheduled / on-demand | Hourly | On-demand |
| **Tracks deletions** | Yes (tombstones) | Yes (snapshot diff) | Yes (backup comparison) | Yes (snapshot diff) |

## 7. Advantages & Drawbacks
### Advantages
1. **Space-efficient deltas for text** - unified diffs store only changed lines. A 1-line change in a 10,000-line file produces a ~10-line patch instead of a 10,000-line copy.
2. **Periodic baselines bound rollback cost** - with baselines every 5 versions, rollback never requires replaying more than 4 patches, regardless of total version count.
3. **Real-time monitoring** - `watchdog` uses the OS-native file notification API (`ReadDirectoryChangesW` on Windows, `inotify` on Linux, `FSEvents` on macOS), so monitoring has near-zero CPU overhead.
4. **Zero dependencies on filesystem type** - works on NTFS, FAT32, ext4, APFS, or any mounted filesystem.
5. **Transparent metadata** - all version history is human-readable JSON, easy to inspect and debug.
6. **Cross-platform** - identical code runs on Windows, macOS, and Linux.
### Drawbacks
1. **Binary files require full copies** - binary diffs (e.g., `bsdiff`) are complex and fragile. SmartBin uses gzip compression to mitigate this, but a 100 MB video file still produces a 100 MB version (minus compression).
2. **Missed changes while stopped** - if the watcher daemon is not running, file modifications go unversioned. Kernel-level solutions (VSS, ZFS) don't have this limitation.
3. **JSON metadata doesn't scale** - for a folder with millions of files and thousands of versions each, the single `metadata.json` would become unwieldy. A production system would use SQLite or a B-tree.
4. **No atomic multi-file rollback** - `rollback-all` restores files sequentially, not atomically. If it fails midway, the folder could be in a mixed state.
5. **No deduplication** - if two different files have identical content, they're stored separately. Production systems (ZFS, dedup backup tools) share blocks.
6. **Simplified patch applicator** - the built-in unified diff applier handles standard cases but may fail on complex multi-hunk patches with overlapping context. A production tool would use a full patch implementation.

## 8. Conclusion
SmartBin demonstrates the core principles of file system versioning - **metadata tracking**, **pointer-based storage** (baselines + deltas), and **state reconstruction** - in a portable, user-space tool. While production systems like VSS and Time Machine operate at the kernel level for better coverage and atomicity, SmartBin achieves the same conceptual goals with minimal infrastructure: one Python package, one external dependency, and a hidden directory.

The delta-based approach directly mirrors how journaling filesystems work: store the minimal description of a change rather than duplicating the entire state. The periodic baseline strategy parallels how snapshot systems balance space efficiency against restore speed.

Future enhancements could include SQLite-backed metadata for scale, binary delta algorithms (bsdiff4), encryption of stored versions, and network synchronization for remote backup.