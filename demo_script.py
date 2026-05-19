"""
Scripted demo of SmartBin — runs all operations in sequence
for capturing output for the report.
"""
import os
import sys
import time

sys.path.insert(0, r"d:\Dev\KFAU-Operating-Systems")

from smartbin.metadata import MetadataStore
from smartbin.monitor import initial_baseline, start_watching
from smartbin.versioning import version_file, reconstruct_content
from smartbin.rollback import rollback_file, rollback_all
from smartbin.utils import set_hidden, smartbin_path, file_hash

DEMO = r"d:\Dev\KFAU-Operating-Systems\demo_folder"
SEP = "=" * 60


def header(text):
    print(f"\n{SEP}")
    print(f"  {text}")
    print(f"{SEP}\n")


def show_file(path, label=""):
    name = os.path.basename(path)
    print(f"  [{label}{name}]")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                print(f"    {line.rstrip()}")
    else:
        print("    (file does not exist)")
    print()


# ── STEP 1: Create demo folder with initial files ───────────────────
header("STEP 1: Create demo folder with initial files")
os.makedirs(DEMO, exist_ok=True)

with open(os.path.join(DEMO, "readme.txt"), "w") as f:
    f.write("Project: Smart Recycle Bin\nAuthor: Student\nDate: 2026-05-19\n")

with open(os.path.join(DEMO, "config.txt"), "w") as f:
    f.write("setting1=true\nsetting2=100\nsetting3=hello\n")

print("  Created demo_folder/ with readme.txt and config.txt\n")
show_file(os.path.join(DEMO, "readme.txt"), "Initial ")
show_file(os.path.join(DEMO, "config.txt"), "Initial ")


# ── STEP 2: Initialize SmartBin ─────────────────────────────────────
header("STEP 2: Initialize SmartBin")
sb = smartbin_path(DEMO)
os.makedirs(os.path.join(sb, "baselines"), exist_ok=True)
os.makedirs(os.path.join(sb, "deltas"), exist_ok=True)
set_hidden(sb)

store = MetadataStore(DEMO)
count = initial_baseline(DEMO, store, log_callback=print)
print(f"\n  Baselined {count} file(s).")
print(f"  Storage directory: {sb}")


# ── STEP 3: Modify files ────────────────────────────────────────────
header("STEP 3: First modification — edit readme.txt")
with open(os.path.join(DEMO, "readme.txt"), "w") as f:
    f.write("Project: Smart Recycle Bin\nAuthor: Student\nDate: 2026-05-19\nVersion: 1.0 (updated)\n")

version_file(os.path.join(DEMO, "readme.txt"), "readme.txt", store, "modified")
show_file(os.path.join(DEMO, "readme.txt"), "Modified ")


header("STEP 4: Second modification — edit readme.txt again")
with open(os.path.join(DEMO, "readme.txt"), "w") as f:
    f.write("Project: Smart Recycle Bin\nAuthor: Student (updated name)\nDate: 2026-05-20\nVersion: 2.0\nStatus: Complete\n")

version_file(os.path.join(DEMO, "readme.txt"), "readme.txt", store, "modified")
show_file(os.path.join(DEMO, "readme.txt"), "Modified ")


header("STEP 5: Modify config.txt")
with open(os.path.join(DEMO, "config.txt"), "w") as f:
    f.write("setting1=false\nsetting2=200\nsetting3=world\nsetting4=new_value\n")

version_file(os.path.join(DEMO, "config.txt"), "config.txt", store, "modified")
show_file(os.path.join(DEMO, "config.txt"), "Modified ")


# ── STEP 6: View version history ────────────────────────────────────
header("STEP 6: Version history")
for key in store.all_file_keys():
    versions = store.get_versions(key)
    print(f"  File: {key}")
    print(f"  {'Ver':<5} {'Event':<12} {'Type':<10} {'Timestamp':<30}")
    print(f"  {'-'*4} {'-'*11} {'-'*9} {'-'*29}")
    for v in versions:
        ts = v['timestamp'][:19]  # trim for readability
        print(f"  {v['version']:<5} {v['event']:<12} {v['type']:<10} {ts}")
    print()


# ── STEP 7: Show reconstructed content at v1 ────────────────────────
header("STEP 7: Reconstruct readme.txt at version 1")
content = reconstruct_content("readme.txt", store, 1)
print("  Reconstructed content:")
for line in content.splitlines():
    print(f"    {line}")
print()


# ── STEP 8: Rollback readme.txt to v1 ───────────────────────────────
header("STEP 8: Rollback readme.txt to version 1")
print("  Current content:")
show_file(os.path.join(DEMO, "readme.txt"))

ok, msg = rollback_file("readme.txt", store, target_version=1)
print(f"  Result: [{('SUCCESS' if ok else 'FAILED')}] {msg}")
print()
print("  After rollback:")
show_file(os.path.join(DEMO, "readme.txt"))


# ── STEP 9: Final status ────────────────────────────────────────────
header("STEP 9: Final version history after rollback")
for key in store.all_file_keys():
    versions = store.get_versions(key)
    print(f"  File: {key}")
    print(f"  {'Ver':<5} {'Event':<12} {'Type':<10}")
    print(f"  {'-'*4} {'-'*11} {'-'*9}")
    for v in versions:
        print(f"  {v['version']:<5} {v['event']:<12} {v['type']:<10}")
    print()


# ── STEP 10: Show delta file contents ───────────────────────────────
header("STEP 10: Inspect stored delta (patch file)")
delta_dir = os.path.join(sb, "deltas", "readme.txt")
if os.path.isdir(delta_dir):
    for fname in sorted(os.listdir(delta_dir)):
        patch_path = os.path.join(delta_dir, fname)
        print(f"  Patch file: {fname}")
        with open(patch_path, "r", encoding="utf-8") as f:
            for line in f:
                print(f"    {line.rstrip()}")
        print()
else:
    print("  No delta files found (all baselines).")


header("DEMO COMPLETE")
print("  All operations completed successfully.")
print(f"  Demo folder: {DEMO}")
print(f"  Storage: {sb}")
print()
