#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_FILE="$SCRIPT_DIR/verify_copy.py"
DEST_FILE="/usr/local/bin/verify-copy"

if [ ! -f "$SRC_FILE" ]; then
    echo "Error: verify_copy.py not found in $SCRIPT_DIR"
    exit 1
fi

echo "Installing verify-copy to $DEST_FILE..."
sudo cp "$SRC_FILE" "$DEST_FILE"
sudo chown root:root "$DEST_FILE"
sudo chmod 755 "$DEST_FILE"

echo "Done! You can now run 'verify-copy' from anywhere."
