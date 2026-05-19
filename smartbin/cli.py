"""
CLI entry point for SmartBin.

Usage:
    python -m smartbin init <folder>
    python -m smartbin watch
    python -m smartbin status
    python -m smartbin log [<file>]
    python -m smartbin diff <file> [--version N]
    python -m smartbin rollback <file> [--version N]
    python -m smartbin rollback-all [--timestamp T]
"""

import argparse
import json
import os
import sys
import time

from .metadata import MetadataStore
from .monitor import initial_baseline, start_watching
from .rollback import rollback_file, rollback_all
from .utils import set_hidden, smartbin_path, SMARTBIN_DIR
from .versioning import reconstruct_content


def _find_config():
    """Search current directory upward for a .smartbin folder."""
    cur = os.getcwd()
    while True:
        sb = os.path.join(cur, SMARTBIN_DIR)
        if os.path.isdir(sb):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def _print_header(text):
    print(f"\n{'='*60}")
    print(f"  {text}")
    print(f"{'='*60}\n")


# ── Commands ─────────────────────────────────────────────────────────

def cmd_init(args):
    folder = os.path.abspath(args.folder)
    sb = smartbin_path(folder)
    if os.path.isdir(sb):
        print(f"SmartBin already initialized in: {folder}")
        return

    os.makedirs(sb, exist_ok=True)
    os.makedirs(os.path.join(sb, "baselines"), exist_ok=True)
    os.makedirs(os.path.join(sb, "deltas"), exist_ok=True)
    set_hidden(sb)

    store = MetadataStore(folder)
    _print_header("SmartBin Initialized")
    print(f"  Target folder : {folder}")
    print(f"  Storage       : {sb}")
    print()

    count = initial_baseline(folder, store, log_callback=print)
    print(f"\n  Baselined {count} existing file(s).\n")


def cmd_watch(args):
    folder = _find_config()
    if folder is None:
        print("Error: No SmartBin found. Run 'smartbin init <folder>' first.")
        sys.exit(1)

    store = MetadataStore(folder)
    _print_header("SmartBin Watcher Active")
    print(f"  Monitoring: {folder}")
    print(f"  Press Ctrl+C to stop.\n")

    observer = start_watching(folder, store, log_callback=print)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n  Stopping watcher...")
        observer.stop()
    observer.join()
    print("  Done.\n")


def cmd_status(args):
    folder = _find_config()
    if folder is None:
        print("Error: No SmartBin found.")
        sys.exit(1)

    store = MetadataStore(folder)
    keys = store.all_file_keys()
    total_versions = sum(len(store.get_versions(k)) for k in keys)

    _print_header("SmartBin Status")
    print(f"  Target folder  : {folder}")
    print(f"  Tracked files  : {len(keys)}")
    print(f"  Total versions : {total_versions}")
    print()


def cmd_log(args):
    folder = _find_config()
    if folder is None:
        print("Error: No SmartBin found.")
        sys.exit(1)

    store = MetadataStore(folder)

    if args.file:
        keys = [args.file.replace("\\", "/")]
    else:
        keys = store.all_file_keys()

    if not keys:
        print("  No files tracked yet.")
        return

    _print_header("Version History")

    for key in keys:
        versions = store.get_versions(key)
        if not versions:
            continue
        print(f"  File: {key}")
        print(f"  {'Ver':<5} {'Timestamp':<28} {'Event':<12} {'Type':<10}")
        print(f"  {'-'*4} {'-'*27} {'-'*11} {'-'*9}")
        for v in versions:
            print(f"  {v['version']:<5} {v['timestamp']:<28} {v['event']:<12} {v['type']:<10}")
        print()


def cmd_diff(args):
    folder = _find_config()
    if folder is None:
        print("Error: No SmartBin found.")
        sys.exit(1)

    store = MetadataStore(folder)
    file_key = args.file.replace("\\", "/")
    versions = store.get_versions(file_key)

    if not versions:
        print(f"  No history for '{file_key}'.")
        return

    target_ver = args.version if args.version else versions[-1]["version"]
    content = reconstruct_content(file_key, store, target_ver)

    if content is None:
        print(f"  Cannot reconstruct '{file_key}' at v{target_ver} (binary or missing data).")
        return

    _print_header(f"Content of '{file_key}' at v{target_ver}")

    # Show current vs stored
    abs_path = os.path.join(folder, file_key.replace("/", os.sep))
    if os.path.exists(abs_path):
        try:
            with open(abs_path, "r", encoding="utf-8") as f:
                current = f.read()
        except UnicodeDecodeError:
            print("  (current file is binary, cannot diff)")
            return

        import difflib
        diff = difflib.unified_diff(
            content.splitlines(keepends=True),
            current.splitlines(keepends=True),
            fromfile=f"{file_key} (v{target_ver})",
            tofile=f"{file_key} (current)",
        )
        diff_text = "".join(diff)
        if diff_text:
            print(diff_text)
        else:
            print("  (no differences)")
    else:
        print("  (file does not exist on disk; showing stored version)")
        print(content)
    print()


def cmd_rollback(args):
    folder = _find_config()
    if folder is None:
        print("Error: No SmartBin found.")
        sys.exit(1)

    store = MetadataStore(folder)
    file_key = args.file.replace("\\", "/")
    ok, msg = rollback_file(file_key, store, args.version)
    _print_header("Rollback Result")
    status = "SUCCESS" if ok else "FAILED"
    print(f"  [{status}] {msg}\n")


def cmd_rollback_all(args):
    folder = _find_config()
    if folder is None:
        print("Error: No SmartBin found.")
        sys.exit(1)

    store = MetadataStore(folder)
    results = rollback_all(store, args.timestamp)
    _print_header("Rollback-All Results")
    for key, ok, msg in results:
        status = "OK" if ok else "FAIL"
        print(f"  [{status}] {msg}")
    print()


# ── Argument parser ──────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="smartbin",
        description="SmartBin — intelligent file versioning with rollback.",
    )
    sub = parser.add_subparsers(dest="command")

    # init
    p_init = sub.add_parser("init", help="Initialize SmartBin on a folder.")
    p_init.add_argument("folder", help="Path to the folder to monitor.")

    # watch
    sub.add_parser("watch", help="Start real-time file monitoring.")

    # status
    sub.add_parser("status", help="Show SmartBin status.")

    # log
    p_log = sub.add_parser("log", help="Show version history.")
    p_log.add_argument("file", nargs="?", default=None, help="Specific file to show.")

    # diff
    p_diff = sub.add_parser("diff", help="Show diff between stored and current.")
    p_diff.add_argument("file", help="File to diff.")
    p_diff.add_argument("--version", "-v", type=int, default=None)

    # rollback
    p_rb = sub.add_parser("rollback", help="Restore a file to a previous version.")
    p_rb.add_argument("file", help="File to rollback.")
    p_rb.add_argument("--version", "-v", type=int, default=None)

    # rollback-all
    p_rba = sub.add_parser("rollback-all", help="Restore all files to a point in time.")
    p_rba.add_argument("--timestamp", "-t", default=None)

    args = parser.parse_args()

    commands = {
        "init": cmd_init,
        "watch": cmd_watch,
        "status": cmd_status,
        "log": cmd_log,
        "diff": cmd_diff,
        "rollback": cmd_rollback,
        "rollback-all": cmd_rollback_all,
    }

    if args.command in commands:
        commands[args.command](args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
