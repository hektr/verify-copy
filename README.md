# verify-copy

A lightweight Python CLI tool to verify that copied files match their originals and haven't been corrupted during transfer — especially useful for USB flash drives, SD cards, and external storage.

## Features

* **Two-stage verification:** Compares file sizes first to catch incomplete transfers immediately before reading gigabytes of data for hashing.
* **True hardware reads:** Flushes OS write buffers (`os.sync()`) and clears the Linux read cache (`/proc/sys/vm/drop_caches`) before checking so files are read directly from the drive, not RAM.
* **Zero mandatory dependencies:** Uses `xxhash` (`XXH64`) if installed, and seamlessly falls back to Python's built-in 64-bit `BLAKE2b` (`digest_size=8`).
* **Safe, non-destructive workflow:** Never modifies or deletes files silently. All changes require explicit `[y/N]` confirmation.

## Installation

### Clone the repository and run installation command
```bash
git clone https://github.com/hektr/verify-copy
cd verify-copy
bash install.sh
```
The installation script simply copies `verify_copy.py` to `/usr/local/bin/verify-copy` and sets the required executable permissions (`755`).
*(Optional)* Install `xxhash` for faster hashing on high-speed NVMe SSDs:
   ```bash
   sudo apt install python3-xxhash
   ```

## Usage

Show help
```bash
verify-copy --help
```

Run with `sudo` so the script can clear the Linux page cache for 100% accurate physical read verification:

### Step 1: Initial Verification & Tagging
```bash
sudo verify-copy /path/to/source /path/to/destination
```
> **Tip:** Both relative and absolute paths are supported. If you open a terminal directly inside your source directory, you can simply pass `.` (the current directory) as the source path:
> ```bash
> sudo verify-copy . /media/user/USB_FLASH
> ```

* Recursively compares all files in `source` and `destination`.
* If any corrupted files (size or hash mismatch) are found, the tool will ask to rename them in `destination` with the `_CORRUPTED_` prefix (e.g., `_CORRUPTED_Movie.mkv`). **Confirm with `y`** so the tool can track which files need recovery in the next step.

### Step 2: Fixing Corrupted Files (Choose Option A or Option B)

Once corrupted files are tagged with `_CORRUPTED_`, choose one of the two recovery methods:

#### Option A: Manual Copy + Re-verify (`--only-bad`)
If you prefer to copy the replacement files manually:
1. Manually re-copy the broken files from `source` to `destination` (keep the `_CORRUPTED_*` files in place for now).
2. Run:
   ```bash
   sudo verify-copy --only-bad /path/to/source /path/to/destination
   ```
3. The script will verify **only** the newly copied replacements without re-reading the rest of the drive, and then offer to delete the old `_CORRUPTED_*` marker files.

#### Option B: Automatic Restore & Verify (`--replace-bad`)
If you want the tool to overwrite the broken files automatically:
```bash
sudo verify-copy --replace-bad /path/to/source /path/to/destination
```
* Finds all `_CORRUPTED_*` markers in `destination`, asks for confirmation, copies fresh files from `source`, flushes caches, verifies the restored files, and offers to clean up the old `_CORRUPTED_*` markers.

## License

MIT
