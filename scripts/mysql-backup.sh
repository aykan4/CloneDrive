#!/usr/bin/env bash
# CloneDrive MySQL / MariaDB Nightly Backup Script
#   Output: <backup_dir>/mysql-YYYY-MM-DD_HHMM.tar.gz (one .sql file per database)
#   Cloud : Triggers CloneDrive's "mysql" source via local loopback API to upload & enforce retention
#   Local : Prunes local mysql-*.tar.gz archives older than keep_days
set -uo pipefail

CONFIG_FILE="${CLONEDRIVE_CONFIG:-$HOME/.config/clonedrive/config.json}"

# Read MySQL & daemon settings cleanly from config.json (with safe defaults)
eval "$(/usr/bin/python3 -I - "$CONFIG_FILE" <<'PY'
import json, os, shlex, sys

cfg_path = sys.argv[1]
cfg = {}
if os.path.isfile(cfg_path):
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        pass

mysql = cfg.get("mysql") or {}
home = os.path.expanduser("~")
vals = {
    "MYSQL_BIN_DIR": os.path.expanduser(mysql.get("bin_dir", "/opt/homebrew/bin")),
    "MYSQL_SOCKET": os.path.expanduser(mysql.get("socket", "")),
    "MYSQL_USER": mysql.get("user", "root"),
    "OUT_DIR": os.path.expanduser(mysql.get("backup_dir", os.path.join(home, "Backups", "mysql"))),
    "STATUS_FILE": os.path.expanduser(mysql.get("status_file", os.path.join(home, ".config", "clonedrive", "mysql-backup-status.json"))),
    "KEEP_DAYS": str(int(mysql.get("keep_days", 30) or 30)),
    "DATA_DIR": os.path.expanduser(cfg.get("data_dir", "")),
    "API_PORT": str(int(cfg.get("api_port", 18765) or 18765)),
}
for k, v in vals.items():
    print(f"{k}={shlex.quote(v)}")
PY
)"

LOG_FILE="$HOME/.config/clonedrive/mysql-backup.log"
TOKEN_FILE="${DATA_DIR}/.token"
API_URL="http://127.0.0.1:${API_PORT}/sources/sync"
SKIP_DBS=" information_schema performance_schema sys "

mkdir -p "$(dirname "$LOG_FILE")" "$(dirname "$STATUS_FILE")" "$OUT_DIR"

log() { echo "$(date '+%F %T') $*" >> "$LOG_FILE"; }
notify() {
  /usr/bin/osascript -e "display notification \"$1\" with title \"CloneDrive Database Backup\"" >/dev/null 2>&1 || true
}

SOCK_ARGS=()
if [ -n "$MYSQL_SOCKET" ]; then
  SOCK_ARGS=("--socket=$MYSQL_SOCKET")
fi

if ! "$MYSQL_BIN_DIR/mysqladmin" "${SOCK_ARGS[@]}" -u "$MYSQL_USER" ping >/dev/null 2>&1; then
  log "ERROR: MySQL server is not running; backup skipped."
  notify "MySQL server is offline — database backup skipped."
  exit 1
fi

STAMP="$(date +%F_%H%M)"
NAME="mysql-$STAMP"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/clonedrive-mysql.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
mkdir "$WORK/$NAME"

if ! DBS="$("$MYSQL_BIN_DIR/mysql" "${SOCK_ARGS[@]}" -u "$MYSQL_USER" -N -B -e 'SHOW DATABASES' 2>>"$LOG_FILE")"; then
  log "ERROR: Failed to list databases."
  notify "Failed to list MySQL databases."
  exit 1
fi

ok_count=0
failed=()
while IFS= read -r db; do
  [ -z "$db" ] && continue
  case "$SKIP_DBS" in *" $db "*) continue ;; esac
  # Verify both exit code AND "-- Dump completed" footer marker
  if "$MYSQL_BIN_DIR/mysqldump" "${SOCK_ARGS[@]}" -u "$MYSQL_USER" \
      --single-transaction --quick --routines --triggers --events --hex-blob \
      --default-character-set=utf8mb4 --databases "$db" \
      > "$WORK/$NAME/$db.sql" 2>>"$LOG_FILE" \
     && tail -n 1 "$WORK/$NAME/$db.sql" | grep -q -- "-- Dump completed"; then
    ok_count=$((ok_count + 1))
  else
    failed+=("$db")
  fi
done <<< "$DBS"

if [ "${#failed[@]}" -gt 0 ]; then
  printf '%s\n' "${failed[@]}" > "$WORK/$NAME/FAILED.txt"
fi

# Package atomically in temp directory before moving to OUT_DIR
if ! tar -czf "$WORK/$NAME.tar.gz" -C "$WORK" "$NAME" 2>>"$LOG_FILE"; then
  log "ERROR: Failed to create tar.gz archive."
  notify "Failed to archive database dumps."
  exit 1
fi

# Verify archive integrity (gzip + tar listing)
verified=true
if ! gzip -t "$WORK/$NAME.tar.gz" 2>>"$LOG_FILE" || ! tar -tzf "$WORK/$NAME.tar.gz" >/dev/null 2>>"$LOG_FILE"; then
  verified=false
  log "ERROR: Archive integrity check failed: $NAME.tar.gz"
fi

mv "$WORK/$NAME.tar.gz" "$OUT_DIR/$NAME.tar.gz"
size="$(du -h "$OUT_DIR/$NAME.tar.gz" | cut -f1)"
log "OK: $NAME.tar.gz ($size, $ok_count databases, ${#failed[@]} failed, verified=$verified)"

# Write structured status JSON for drive_health.py
/usr/bin/python3 -I - "$STATUS_FILE" "$NAME.tar.gz" "$ok_count" "$verified" "${failed[@]}" <<'PY'
import json, os, sys, time
from datetime import datetime
path, archive, ok_count, verified, *failed = sys.argv[1:]
data = {
    "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
    "epoch": int(time.time()),
    "file": archive,
    "db_count": int(ok_count),
    "failed": failed,
    "verified": verified == "true",
}
tmp = path + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
os.replace(tmp, path)
PY

# Local retention: only prune mysql-*.tar.gz in OUT_DIR older than KEEP_DAYS
find "$OUT_DIR" -maxdepth 1 -type f -name 'mysql-*.tar.gz' -mtime +"$KEEP_DAYS" -print -delete \
  | while read -r f; do log "Pruned locally (>${KEEP_DAYS}d): $(basename "$f")"; done

# Trigger immediate cloud upload via CloneDrive daemon API
if [ -n "$DATA_DIR" ] && [ -r "$TOKEN_FILE" ]; then
  /usr/bin/curl -s -m 10 -X POST -H "X-Drive-Token: $(cat "$TOKEN_FILE")" \
    -H "Content-Type: application/json" -d '{"id":"mysql"}' "$API_URL" >> "$LOG_FILE" 2>&1
  echo >> "$LOG_FILE"
fi

if [ "${#failed[@]}" -gt 0 ] || [ "$verified" != true ]; then
  notify "Database backup completed with issues: ${#failed[@]} failed, verified=$verified"
  exit 2
fi
exit 0
