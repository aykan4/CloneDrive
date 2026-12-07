#!/usr/bin/env bash
# CloneDrive macOS Installer
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
CONFIG_DIR="$HOME/.config/clonedrive"
CONFIG_FILE="$CONFIG_DIR/config.json"
EXCLUDE_FILE="$CONFIG_DIR/exclude.txt"
ALERTS_FILE="$CONFIG_DIR/alerts.json"
LAUNCH_DIR="$HOME/Library/LaunchAgents"
DAEMON_PLIST="$LAUNCH_DIR/com.clonedrive.daemon.plist"
MYSQL_PLIST="$LAUNCH_DIR/com.clonedrive.mysql-backup.plist"

echo "=== CloneDrive Installer ==="
echo "Repository : $REPO_DIR"
echo "Config dir : $CONFIG_DIR"
echo ""

# 1. Check required dependencies
missing=()
for bin in rclone fswatch python3 php; do
  if ! command -v "$bin" >/dev/null 2>&1; then
    missing+=("$bin")
  fi
done

if [ "${#missing[@]}" -gt 0 ]; then
  echo "Missing dependencies: ${missing[*]}"
  echo "Install them via Homebrew first:"
  echo "  brew install rclone fswatch php"
  exit 1
fi

RCLONE_BIN="$(command -v rclone)"
FSWATCH_BIN="$(command -v fswatch)"
PYTHON_BIN="$(command -v python3)"

# 2. Initialize config directory and files (never overwrite existing config)
mkdir -p "$CONFIG_DIR" "$REPO_DIR/web/data" "$LAUNCH_DIR"
chmod +x "$REPO_DIR/daemon/clonedrive_daemon.py" "$REPO_DIR/scripts/mysql-backup.sh"

if [ ! -f "$EXCLUDE_FILE" ]; then
  cp "$REPO_DIR/exclude.example.txt" "$EXCLUDE_FILE"
  echo "Created: $EXCLUDE_FILE"
else
  echo "Kept existing: $EXCLUDE_FILE"
fi

if [ ! -f "$CONFIG_FILE" ]; then
  "$PYTHON_BIN" - "$REPO_DIR/config.example.json" "$CONFIG_FILE" "$REPO_DIR" "$RCLONE_BIN" "$FSWATCH_BIN" <<'PY'
import json, os, sys
src, dst, repo_dir, rclone_bin, fswatch_bin = sys.argv[1:]
with open(src, "r", encoding="utf-8") as f:
    cfg = json.load(f)
cfg["data_dir"] = os.path.join(repo_dir, "web", "data")
cfg["rclone_bin"] = rclone_bin
cfg["fswatch_bin"] = fswatch_bin
cfg["mysql"]["script_path"] = os.path.join(repo_dir, "scripts", "mysql-backup.sh")
with open(dst, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2)
PY
  echo "Created: $CONFIG_FILE"
else
  echo "Kept existing: $CONFIG_FILE"
fi

# 3. Generate & load macOS LaunchAgent for the daemon
sed \
  -e "s|__PYTHON__|$PYTHON_BIN|g" \
  -e "s|__REPO_DIR__|$REPO_DIR|g" \
  -e "s|__CONFIG_FILE__|$CONFIG_FILE|g" \
  -e "s|__HOME__|$HOME|g" \
  "$REPO_DIR/launchd/com.clonedrive.daemon.plist.template" > "$DAEMON_PLIST"

launchctl bootout "gui/$(id -u)" "$DAEMON_PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$DAEMON_PLIST"
echo "Loaded LaunchAgent: com.clonedrive.daemon"

# 4. Optional: generate MySQL LaunchAgent template note
sed \
  -e "s|__REPO_DIR__|$REPO_DIR|g" \
  -e "s|__CONFIG_FILE__|$CONFIG_FILE|g" \
  -e "s|__HOME__|$HOME|g" \
  "$REPO_DIR/launchd/com.clonedrive.mysql-backup.plist.template" > "$CONFIG_DIR/com.clonedrive.mysql-backup.plist"

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Next steps:"
echo "  1. Configure your cloud remote in rclone (if not done yet):"
echo "       rclone config create gdrive drive scope=drive"
echo "     (Tip: use your own free Google Cloud OAuth Client ID for maximum speed.)"
echo ""
echo "  2. Launch the CloneDrive Web Dashboard:"
echo "       CLONEDRIVE_CONFIG=\"$CONFIG_FILE\" php -S 127.0.0.1:8080 -t \"$REPO_DIR/web\""
echo "     Then open: http://127.0.0.1:8080/"
echo ""
echo "  3. (Optional) Enable nightly MySQL backups:"
echo "       Edit \"mysql\" in $CONFIG_FILE, then run:"
echo "       cp \"$CONFIG_DIR/com.clonedrive.mysql-backup.plist\" \"$MYSQL_PLIST\""
echo "       launchctl bootstrap \"gui/\$(id -u)\" \"$MYSQL_PLIST\""
echo ""
echo "  4. (Optional) Enable webhook / iPhone push alerts:"
echo "       cp \"$REPO_DIR/alerts.example.json\" \"$ALERTS_FILE\""
echo "       chmod 600 \"$ALERTS_FILE\""
