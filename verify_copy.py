#!/usr/bin/env python3
import os
import sys
import hashlib
import argparse
import subprocess
import shutil

try:
    import xxhash
    HAS_XXHASH = True
except ImportError:
    HAS_XXHASH = False

CHUNK_SIZE = 1024 * 1024  # Read in 1 MB chunks (optimal for USB flash drives)
CORRUPTED_PREFIX = "_CORRUPTED_"

# Soft 256-color ANSI palette (easy on the eyes on dark/transparent terminals)
CORAL = "\033[38;5;203m"   # Soft salmon/terracotta
MINT = "\033[38;5;114m"    # Soft sage/mint green
AMBER = "\033[38;5;221m"   # Warm soft yellow
DIM = "\033[38;5;244m"     # Muted gray for secondary details
RESET = "\033[0m"

def drop_caches():
    """Flushes write buffers and attempts to clear the Linux read cache."""
    print(f"{DIM}[SYNCING] Flushing OS write buffers to disk...{RESET}", flush=True)
    os.sync()
    try:
        subprocess.run(
            ["sh", "-c", "echo 3 > /proc/sys/vm/drop_caches"],
            check=True, stderr=subprocess.DEVNULL
        )
        print(f"{DIM}[INFO] OS cache cleared: reading directly from device.{RESET}")
    except Exception:
        print(f"{AMBER}[WARN] No root privileges to drop cache. For 100% accurate results,{RESET}")
        print(f"{AMBER}       run with sudo or replug the drive before testing.{RESET}")

def check_hash_engine():
    """Informs the user which hash algorithm is active."""
    if HAS_XXHASH:
        print(f"{DIM}[INFO] Hash engine: xxHash (XXH64){RESET}\n")
    else:
        print(f"{AMBER}[INFO] Hash engine: built-in BLAKE2b (fallback).{RESET}")
        print(f"{DIM}       For faster hashing on SSD/NVMe, install xxhash: sudo apt install python3-xxhash{RESET}\n")

def get_file_hash(filepath):
    """Calculates 64-bit file hash (XXH64 if available, otherwise BLAKE2b) in chunks."""
    hasher = xxhash.xxh64() if HAS_XXHASH else hashlib.blake2b(digest_size=8)
    with open(filepath, "rb") as f:
        while chunk := f.read(CHUNK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest()
    
def collect_target_files(src_dir, dst_dir, only_bad=False):
    """Returns a sorted list of relative paths to verify."""
    targets = []
    if only_bad:
        for root, _, files in os.walk(dst_dir):
            for name in files:
                if name.startswith(CORRUPTED_PREFIX):
                    clean_name = name[len(CORRUPTED_PREFIX):]
                    clean_dst_path = os.path.join(root, clean_name)
                    rel_path = os.path.relpath(clean_dst_path, dst_dir)
                    targets.append(rel_path)
    else:
        for root, _, files in os.walk(src_dir):
            for name in files:
                if name.startswith(CORRUPTED_PREFIX):
                    continue
                src_path = os.path.join(root, name)
                rel_path = os.path.relpath(src_path, src_dir)
                targets.append(rel_path)

    return sorted(targets)

def print_summary(ok_count, missing, size_mismatch, hash_mismatch, read_errors, aborted=False):
    """Prints final or partial summary report."""
    title = "PARTIAL SUMMARY (ABORTED)" if aborted else "SUMMARY"
    print(f"\n{DIM}{'=' * 40}{RESET}")
    print(f"{AMBER if aborted else ''}{title}{RESET}")
    print(f"{DIM}{'-' * 40}{RESET}")
    print(f"Verified OK:    {MINT}{ok_count}{RESET}")
    print(f"Missing:        {CORAL if missing else DIM}{len(missing)}{RESET}")
    print(f"Size mismatch:  {CORAL if size_mismatch else DIM}{len(size_mismatch)}{RESET}")
    print(f"Hash mismatch:  {CORAL if hash_mismatch else DIM}{len(hash_mismatch)}{RESET}")
    if read_errors:
        print(f"Read errors:    {CORAL}{len(read_errors)}{RESET}")
    print(f"{DIM}{'=' * 40}{RESET}")

def rename_corrupted_files(dst_dir, corrupted_rel_paths):
    """Safely renames corrupted files in destination directory with _CORRUPTED_ prefix."""
    if not corrupted_rel_paths:
        return

    print(f"\n{AMBER}Found {len(corrupted_rel_paths)} corrupted file(s) in destination.{RESET}")
    try:
        answer = input(f"Rename them with '{CORRUPTED_PREFIX}' prefix? [y/N]: ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        print(f"\n{DIM}[INFO] Rename skipped.{RESET}")
        return

    if answer not in ("y", "yes"):
        print(f"{DIM}[INFO] No files were renamed.{RESET}")
        return

    renamed_count = 0
    for rel_path in corrupted_rel_paths:
        old_full_path = os.path.join(dst_dir, rel_path)
        dir_name, file_name = os.path.split(old_full_path)

        if file_name.startswith(CORRUPTED_PREFIX):
            print(f"{DIM}[SKIPPED] Already prefixed: {rel_path}{RESET}")
            continue

        new_full_path = os.path.join(dir_name, f"{CORRUPTED_PREFIX}{file_name}")

        # Prevent overwriting if a file with the target name already exists
        if os.path.exists(new_full_path):
            print(f"{CORAL}[RENAME FAILED]{RESET} Target already exists: {os.path.relpath(new_full_path, dst_dir)}")
            continue

        try:
            os.rename(old_full_path, new_full_path)
            new_rel_path = os.path.relpath(new_full_path, dst_dir)
            print(f"{MINT}[RENAMED]{RESET} {rel_path} -> {AMBER}{new_rel_path}{RESET}")
            renamed_count += 1
        except OSError as e:
            print(f"{CORAL}[RENAME FAILED]{RESET} {rel_path} ({e.strerror})")

    print(f"{DIM}[INFO] Renamed {renamed_count} of {len(corrupted_rel_paths)} file(s).{RESET}")
    
def cleanup_old_corrupted_markers(dst_dir, fixed_rel_paths):
    """Offers to remove old _CORRUPTED_* files after their replacements pass verification."""
    markers_to_delete = []
    for rel_path in fixed_rel_paths:
        dir_name, file_name = os.path.split(os.path.join(dst_dir, rel_path))
        marker_path = os.path.join(dir_name, f"{CORRUPTED_PREFIX}{file_name}")
        if os.path.exists(marker_path):
            markers_to_delete.append(marker_path)

    if not markers_to_delete:
        return

    print(f"\n{MINT}{len(markers_to_delete)} previously corrupted file(s) are now verified OK.{RESET}")
    try:
        answer = input(f"Delete old '{CORRUPTED_PREFIX}*' copies from destination? [y/N]: ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        print(f"\n{DIM}[INFO] Cleanup skipped.{RESET}")
        return

    if answer not in ("y", "yes"):
        print(f"{DIM}[INFO] Old '{CORRUPTED_PREFIX}*' files kept.{RESET}")
        return

    deleted_count = 0
    for marker_path in markers_to_delete:
        rel_marker = os.path.relpath(marker_path, dst_dir)
        try:
            os.remove(marker_path)
            print(f"{MINT}[DELETED]{RESET} {rel_marker}")
            deleted_count += 1
        except OSError as e:
            print(f"{CORAL}[DELETE FAILED]{RESET} {rel_marker} ({e.strerror})")

    print(f"{DIM}[INFO] Deleted {deleted_count} of {len(markers_to_delete)} old file(s).{RESET}")

def verify_directories(src_dir, dst_dir, only_bad=False):
    if not os.path.isdir(src_dir):
        print(f"{CORAL}[ERROR]{RESET} Source directory not found: {src_dir}")
        sys.exit(1)
    if not os.path.isdir(dst_dir):
        print(f"{CORAL}[ERROR]{RESET} Destination directory not found: {dst_dir}")
        sys.exit(1)

    drop_caches()
    check_hash_engine()

    targets = collect_target_files(src_dir, dst_dir, only_bad=only_bad)
    if only_bad:
        if not targets:
            print(f"{MINT}[INFO] No '{CORRUPTED_PREFIX}*' files found in destination. Nothing to re-verify.{RESET}")
            sys.exit(0)
        print(f"{AMBER}[MODE] --only-bad: re-verifying {len(targets)} previously corrupted file(s).{RESET}\n")

    missing = []
    size_mismatch = []
    hash_mismatch = []
    read_errors = []
    passed_files = []

    try:
        for rel_path in targets:
            src_path = os.path.join(src_dir, rel_path)
            dst_path = os.path.join(dst_dir, rel_path)

            if not os.path.exists(src_path):
                print(f"{CORAL}[MISSING SOURCE]{RESET} {rel_path} ... {CORAL}NOT FOUND IN SRC{RESET}")
                missing.append(rel_path)
                continue

            if not os.path.exists(dst_path):
                print(f"{CORAL}[MISSING]{RESET} {rel_path} ... {CORAL}NOT FOUND{RESET}")
                missing.append(rel_path)
                continue

            try:
                src_size = os.path.getsize(src_path)
                dst_size = os.path.getsize(dst_path)
                if src_size != dst_size:
                    print(f"{CORAL}[SIZE MISMATCH]{RESET} {rel_path} ... {CORAL}CORRUPTED{RESET} {DIM}({src_size} != {dst_size}){RESET}")
                    size_mismatch.append(rel_path)
                    continue

                print(f"{DIM}[CHECKING]{RESET} {rel_path} ... ", end="", flush=True)
                src_hash = get_file_hash(src_path)
                dst_hash = get_file_hash(dst_path)

                if src_hash == dst_hash:
                    print(f"\r{MINT}[PASSED]{RESET} {rel_path} ... {MINT}OK{RESET}      ")
                    passed_files.append(rel_path)
                else:
                    print(f"\r{CORAL}[HASH MISMATCH]{RESET} {rel_path} ... {CORAL}CORRUPTED{RESET} {DIM}({src_hash} != {dst_hash}){RESET}")
                    hash_mismatch.append(rel_path)

            except OSError as e:
                print(f"\r{CORAL}[READ ERROR]{RESET} {rel_path} ... {CORAL}FAILED{RESET} {DIM}({e.strerror}){RESET}")
                read_errors.append(rel_path)

    except KeyboardInterrupt:
        print(f"\n\n{AMBER}[ABORTED]{RESET} Interrupted by user (Ctrl+C).")
        print_summary(len(passed_files), missing, size_mismatch, hash_mismatch, read_errors, aborted=True)
        sys.exit(130)

    print_summary(len(passed_files), missing, size_mismatch, hash_mismatch, read_errors, aborted=False)

    # In --only-bad mode, offer to clean up old _CORRUPTED_* files for items that passed now
    if only_bad and passed_files:
        cleanup_old_corrupted_markers(dst_dir, passed_files)

    # Offer to rename newly discovered corrupted files
    corrupted_files = size_mismatch + hash_mismatch
    if corrupted_files:
        rename_corrupted_files(dst_dir, corrupted_files)

    if missing or size_mismatch or hash_mismatch or read_errors:
        sys.exit(1)

def replace_bad_files(src_dir, dst_dir):
    """Copies fresh files from src for all _CORRUPTED_* markers in dst, then verifies them."""
    if not os.path.isdir(src_dir):
        print(f"{CORAL}[ERROR]{RESET} Source directory not found: {src_dir}")
        sys.exit(1)
    if not os.path.isdir(dst_dir):
        print(f"{CORAL}[ERROR]{RESET} Destination directory not found: {dst_dir}")
        sys.exit(1)

    targets = collect_target_files(src_dir, dst_dir, only_bad=True)
    if not targets:
        print(f"{MINT}[INFO] No '{CORRUPTED_PREFIX}*' files found in destination. Nothing to replace.{RESET}")
        sys.exit(0)

    print(f"{AMBER}[MODE] --replace-bad: found {len(targets)} marked file(s) to restore from source:{RESET}")
    for rel_path in targets:
        print(f"  {DIM}->{RESET} {rel_path}")

    try:
        answer = input(f"\nOverwrite these {len(targets)} file(s) in destination from source? [y/N]: ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        print(f"\n{DIM}[INFO] Operation cancelled.{RESET}")
        sys.exit(130)

    if answer not in ("y", "yes"):
        print(f"{DIM}[INFO] Cancelled. No files were copied.{RESET}")
        sys.exit(0)

    print()
    check_hash_engine()

    copied_ok = []
    failed = []

    try:
        for rel_path in targets:
            src_path = os.path.join(src_dir, rel_path)
            dst_path = os.path.join(dst_dir, rel_path)

            if not os.path.exists(src_path):
                print(f"{CORAL}[MISSING SOURCE]{RESET} {rel_path} ... {CORAL}CANNOT RESTORE{RESET}")
                failed.append(rel_path)
                continue

            try:
                print(f"{DIM}[COPYING]{RESET} {rel_path} ... ", end="", flush=True)
                os.makedirs(os.path.dirname(dst_path), exist_ok=True)
                shutil.copy2(src_path, dst_path)
                print(f"\r{MINT}[COPIED]{RESET}  {rel_path} ... {MINT}DONE{RESET}      ")
                copied_ok.append(rel_path)
            except OSError as e:
                print(f"\r{CORAL}[COPY ERROR]{RESET} {rel_path} ... {CORAL}FAILED{RESET} {DIM}({e.strerror}){RESET}")
                failed.append(rel_path)

        if copied_ok:
            print(f"\n{DIM}[INFO] Flushing write buffers and verifying restored files...{RESET}")
            drop_caches()
            verify_directories(src_dir, dst_dir, only_bad=True)

    except KeyboardInterrupt:
        print(f"\n\n{AMBER}[ABORTED]{RESET} Interrupted by user (Ctrl+C).")
        sys.exit(130)



if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Verify copied files against source using size and 64-bit hash (XXH64 / BLAKE2b)."
    )
    parser.add_argument("src", help="Path to source directory")
    parser.add_argument("dst", help="Path to destination directory (e.g. USB drive)")

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--only-bad",
        action="store_true",
        help=f"Verify only files that have a '{CORRUPTED_PREFIX}*' counterpart in destination"
    )
    mode_group.add_argument(
        "--replace-bad",
        action="store_true",
        help=f"Re-copy files marked with '{CORRUPTED_PREFIX}*' from source and verify them"
    )

    try:
        args = parser.parse_args()
        if args.replace_bad:
            replace_bad_files(args.src, args.dst)
        else:
            verify_directories(args.src, args.dst, only_bad=args.only_bad)
    except KeyboardInterrupt:
        print(f"\n{AMBER}[ABORTED]{RESET} Interrupted by user.")
        sys.exit(130)
