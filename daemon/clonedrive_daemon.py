#!/usr/bin/env python3
"""
CloneDrive Multi-Source Cloud Backup Daemon (macOS).

Supported backup source types:
  - local  : Local macOS directories (real-time FSEvents via fswatch, or periodic)
  - volume : External USB/Thunderbolt drives under /Volumes (graceful unplug/replug)
  - smb    : LAN Windows / macOS / NAS shares via rclone's native SMB backend
  - sftp   : Remote Linux / macOS servers via rclone's SFTP/SSH backend

Exposes a loopback-only (127.0.0.1) token-protected HTTP control API consumed by the
CloneDrive local web dashboard.
"""

import fnmatch
import http.server
import json
import os
import re
import secrets
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import drive_health
import drive_restore


def load_config() -> dict:
    home = os.path.expanduser("~")
    candidates = [
        os.environ.get("CLONEDRIVE_CONFIG", ""),
        os.path.join(home, ".config", "clonedrive", "config.json"),
        os.path.join(REPO_DIR, "config.json"),
    ]
    raw = {}
    for p in candidates:
        if p and os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    raw = loaded
                    break
            except (OSError, json.JSONDecodeError):
                pass

    defaults = {
        "cloud_remote": "gdrive",
        "api_host": "127.0.0.1",
        "api_port": 18765,
        "data_dir": os.path.join(REPO_DIR, "web", "data"),
        "rclone_bin": shutil.which("rclone") or "/opt/homebrew/bin/rclone",
        "fswatch_bin": shutil.which("fswatch") or "/opt/homebrew/bin/fswatch",
        "exclude_file": os.path.join(home, ".config", "clonedrive", "exclude.txt"),
        "log_file": os.path.join(home, ".config", "clonedrive", "daemon.log"),
        "alerts_file": os.path.join(home, ".config", "clonedrive", "alerts.json"),
        "health_state_file": os.path.join(home, ".config", "clonedrive", "health-state.json"),
        "restore_root": os.path.join(home, "Backups", "Restored"),
        "debounce_seconds": 15,
        "max_wait_seconds": 90,
        "daily_job_log": "",
        "mysql": {
            "enabled": False,
            "bin_dir": "/opt/homebrew/bin",
            "socket": "",
            "user": "root",
            "backup_dir": os.path.join(home, "Backups", "mysql"),
            "status_file": os.path.join(home, ".config", "clonedrive", "mysql-backup-status.json"),
            "script_path": os.path.join(REPO_DIR, "scripts", "mysql-backup.sh"),
            "keep_days": 30,
        },
        "default_sources": [
            {
                "id": "projects",
                "name": "Local Projects",
                "type": "local",
                "source": os.path.join(home, "Projects"),
                "dest": "gdrive:CloneDrive/Projects",
                "mode": "realtime",
                "interval_min": 0,
                "filter_preset": "dev",
                "enabled": True,
            }
        ],
    }

    cfg = {**defaults, **raw}
    cfg["mysql"] = {**defaults["mysql"], **(raw.get("mysql") or {})}
    for key in ("data_dir", "rclone_bin", "fswatch_bin", "exclude_file", "log_file", "alerts_file", "health_state_file", "restore_root", "daily_job_log"):
        if cfg.get(key):
            cfg[key] = os.path.expanduser(str(cfg[key]))
    for src in cfg.get("default_sources", []):
        if src.get("type") in ("local", "volume") and src.get("source"):
            src["source"] = os.path.expanduser(str(src["source"]))
    return cfg


CONFIG = load_config()
CLOUD_REMOTE = CONFIG["cloud_remote"].rstrip(":")
CLOUD_PREFIX = f"{CLOUD_REMOTE}:"
RCLONE_BIN = CONFIG["rclone_bin"]
FSWATCH_BIN = CONFIG["fswatch_bin"]
EXCLUDE_FILE = CONFIG["exclude_file"]
LOG_FILE = CONFIG["log_file"]

DASHBOARD_DATA_DIR = CONFIG["data_dir"]
STATUS_FILE = os.path.join(DASHBOARD_DATA_DIR, "status.json")
HISTORY_FILE = os.path.join(DASHBOARD_DATA_DIR, "history.jsonl")
CONTROL_FILE = os.path.join(DASHBOARD_DATA_DIR, "control.json")
SOURCES_FILE = os.path.join(DASHBOARD_DATA_DIR, "sources.json")
TOKEN_FILE = os.path.join(DASHBOARD_DATA_DIR, ".token")
DAILY_JOB_LOG = CONFIG.get("daily_job_log", "")

API_HOST = CONFIG["api_host"]
API_PORT = int(CONFIG["api_port"])
DEBOUNCE_SECONDS = float(CONFIG["debounce_seconds"])
MAX_WAIT_SECONDS = float(CONFIG["max_wait_seconds"])
MAX_LOG_BYTES = 5 * 1024 * 1024
MAX_HISTORY_LINES = 2500

# Retention policy: ONLY applied to sources with "retention_days" set (>= RETENTION_MIN_DAYS).
# Extra guardrails: only deletes top-level (--max-depth 1) files matching retention_glob.
RETENTION_MIN_DAYS = 7
RETENTION_FILE_GLOB = "*.tar"
RETENTION_TIMEOUT_SEC = 300

# Regenerable dependency/build dirs (dev preset): excluded ONLY if the parent directory
# contains a manifest capable of recreating them; otherwise backed up automatically.
REGENERABLE_DIR_MARKERS = {
    "vendor": ("composer.json",),
    "node_modules": ("package.json",),
    "Pods": ("Podfile",),
    "build": (
        "package.json", "pubspec.yaml", "pyproject.toml", "setup.py", "Package.swift",
        "build.gradle", "build.gradle.kts", "Podfile", "CMakeLists.txt", "build.sh",
        "*.xcodeproj", "*.spec",
    ),
}
REGEN_CACHE_TTL_SEC = 300
REGEN_CACHE_MAX = 20000

TEMP_NAME_PATTERNS = ("*.swp", "*.swx", "*.tmp", "*~", "index.lock")
NORMAL_EXCLUDE_PATTERNS = (
    ".DS_Store",
    "._*",
    "Thumbs.db",
    "desktop.ini",
    "$RECYCLE.BIN/**",
    "System Volume Information/**",
    ".Spotlight-V100/**",
    ".Trashes/**",
    ".fseventsd/**",
)

stop_event = threading.Event()
fswatch_reload_event = threading.Event()
lock = threading.Lock()
sync_lock = threading.Lock()

pending_by_source = {}
source_runtime = {}
sources_list = []

fswatch_proc = None
started_at_iso = datetime.now().astimezone().isoformat()
current_state = "idle"
uploading_files_preview = []
active_sync_source_id = None
active_transfers = []
health_monitor = None
restore_manager = None
API_TOKEN = ""


def ensure_data_dir() -> None:
    os.makedirs(DASHBOARD_DATA_DIR, mode=0o755, exist_ok=True)
    os.makedirs(os.path.dirname(LOG_FILE), mode=0o755, exist_ok=True)
    if not os.path.exists(CONTROL_FILE):
        try:
            with open(CONTROL_FILE, "w", encoding="utf-8") as f:
                json.dump({"paused": False, "updated_at": datetime.now().astimezone().isoformat()}, f)
            os.chmod(CONTROL_FILE, 0o666)
        except OSError:
            pass
    if not os.path.exists(SOURCES_FILE):
        defaults = []
        now_iso = datetime.now().astimezone().isoformat()
        for s in CONFIG.get("default_sources", []):
            item = dict(s)
            item.setdefault("created_at", now_iso)
            defaults.append(item)
        save_sources(defaults)


def init_token() -> str:
    global API_TOKEN
    ensure_data_dir()
    API_TOKEN = secrets.token_hex(24)
    tmp = TOKEN_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(API_TOKEN)
    os.chmod(tmp, 0o644)
    os.replace(tmp, TOKEN_FILE)
    return API_TOKEN


def log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}\n"
    try:
        os.makedirs(os.path.dirname(LOG_FILE), mode=0o755, exist_ok=True)
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > MAX_LOG_BYTES:
            os.replace(LOG_FILE, LOG_FILE + ".1")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass
    sys.stdout.write(line)
    sys.stdout.flush()


def load_sources() -> list:
    global sources_list
    if not os.path.exists(SOURCES_FILE):
        ensure_data_dir()
    try:
        with open(SOURCES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            sources_list = data
            return sources_list
    except (OSError, json.JSONDecodeError):
        pass
    sources_list = []
    return sources_list


def save_sources(items: list) -> None:
    global sources_list
    os.makedirs(DASHBOARD_DATA_DIR, mode=0o755, exist_ok=True)
    sources_list = items
    tmp = SOURCES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o644)
    os.replace(tmp, SOURCES_FILE)


def is_paused() -> bool:
    try:
        if not os.path.exists(CONTROL_FILE):
            return False
        with open(CONTROL_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return bool(data.get("paused", False))
    except (OSError, json.JSONDecodeError, AttributeError):
        return False


def set_paused(paused: bool) -> None:
    ensure_data_dir()
    with open(CONTROL_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {"paused": bool(paused), "updated_at": datetime.now().astimezone().isoformat()},
            f,
            ensure_ascii=False,
        )
    try:
        os.chmod(CONTROL_FILE, 0o666)
    except OSError:
        pass


def load_dev_exclusions():
    excluded_dirs = set()
    excluded_prefixes = ["web/data/"]
    excluded_file_globs = list(TEMP_NAME_PATTERNS)
    src_file = EXCLUDE_FILE if os.path.exists(EXCLUDE_FILE) else os.path.join(REPO_DIR, "exclude.example.txt")
    if os.path.exists(src_file):
        with open(src_file, "r", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.endswith("/**"):
                    core = line[:-3].strip("/")
                    if "/" in core:
                        excluded_prefixes.append(core + "/")
                    else:
                        excluded_dirs.add(core)
                else:
                    excluded_file_globs.append(line)
    return excluded_dirs, excluded_prefixes, excluded_file_globs


DEV_EXCLUDED_DIRS, DEV_EXCLUDED_PREFIXES, DEV_EXCLUDED_FILE_GLOBS = load_dev_exclusions()
NORMAL_EXCLUDED_DIRS = {
    "$RECYCLE.BIN",
    "System Volume Information",
    ".Spotlight-V100",
    ".Trashes",
    ".fseventsd",
}
NORMAL_EXCLUDED_GLOBS = list(TEMP_NAME_PATTERNS) + [".DS_Store", "._*", "Thumbs.db", "desktop.ini"]

DEV_CONDITIONAL_DIRS = frozenset(DEV_EXCLUDED_DIRS & set(REGENERABLE_DIR_MARKERS))
DEV_ALWAYS_EXCLUDED_DIRS = frozenset(DEV_EXCLUDED_DIRS - DEV_CONDITIONAL_DIRS)

_regen_cache = {}
_regen_cache_lock = threading.Lock()


def _has_marker(parent_abs: str, markers: tuple) -> bool:
    names = None
    for marker in markers:
        if "*" in marker:
            if names is None:
                names = os.listdir(parent_abs)
            if any(fnmatch.fnmatch(n, marker) for n in names):
                return True
        elif os.path.exists(os.path.join(parent_abs, marker)):
            return True
    return False


def is_regenerable_dir(parent_abs: str, name: str) -> bool:
    """Returns True if parent_abs/name (e.g. vendor, node_modules) can be recreated from a manifest."""
    key = os.path.join(parent_abs, name)
    now = time.monotonic()
    with _regen_cache_lock:
        hit = _regen_cache.get(key)
        if hit and now - hit[1] < REGEN_CACHE_TTL_SEC:
            return hit[0]
    try:
        result = _has_marker(parent_abs, REGENERABLE_DIR_MARKERS.get(name, ()))
    except OSError:
        result = False
    with _regen_cache_lock:
        if len(_regen_cache) >= REGEN_CACHE_MAX:
            _regen_cache.clear()
        _regen_cache[key] = (result, now)
    return result


def _dev_dir_excluded(parts: list, idx: int, source_root: str) -> bool:
    part = parts[idx]
    if part in DEV_ALWAYS_EXCLUDED_DIRS:
        return True
    if part in DEV_CONDITIONAL_DIRS:
        if not source_root:
            return True
        return is_regenerable_dir(os.path.join(source_root, *parts[:idx]), part)
    return False


def is_excluded(rel_path: str, filter_preset: str = "dev", source_root: str = "") -> bool:
    parts = rel_path.split("/")
    if filter_preset == "dev":
        for pref in DEV_EXCLUDED_PREFIXES:
            if rel_path.startswith(pref) or rel_path == pref.rstrip("/"):
                return True
        if any(_dev_dir_excluded(parts, i, source_root) for i in range(len(parts) - 1)):
            return True
        if parts[-1] in DEV_ALWAYS_EXCLUDED_DIRS:
            return True
        globs = DEV_EXCLUDED_FILE_GLOBS
    else:
        if any(part in NORMAL_EXCLUDED_DIRS for part in parts):
            return True
        globs = NORMAL_EXCLUDED_GLOBS

    name = parts[-1]
    for pat in globs:
        if fnmatch.fnmatch(name, pat):
            return True
    return False


def is_icloud_dataless(path: str) -> bool:
    try:
        st = os.lstat(path)
        flags = getattr(st, "st_flags", 0)
        return bool(flags & 0x40000000)  # macOS SF_DATALESS
    except OSError:
        return False


def folder_has_dataless(path: str, sample_limit: int = 25) -> bool:
    try:
        cnt = 0
        with os.scandir(path) as it:
            for entry in it:
                if is_icloud_dataless(entry.path):
                    return True
                cnt += 1
                if cnt >= sample_limit:
                    break
    except OSError:
        pass
    return False


def read_daily_job_status():
    if not DAILY_JOB_LOG or not os.path.exists(DAILY_JOB_LOG):
        return None
    try:
        with open(DAILY_JOB_LOG, "r", encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        if not lines:
            return None
        status, finished_at, duration_ms = "unknown", None, None
        for ln in reversed(lines[-10:]):
            m = re.match(r"^\[([^\]]+)\]\s+finished:\s+(\w+)\s+\((\d+)\s+ms\)", ln)
            if m:
                finished_at = m.group(1)
                status = m.group(2)
                duration_ms = int(m.group(3))
                break
        return {
            "name": "Scheduled Daily Sync",
            "status": status,
            "finished_at": finished_at,
            "duration_ms": duration_ms,
        }
    except OSError:
        return None


def enrich_sources_status() -> list:
    out = []
    with lock:
        srcs = list(sources_list)
        p_map = {sid: len(info["files"]) for sid, info in pending_by_source.items()}
        rt_map = {sid: dict(v) for sid, v in source_runtime.items()}

    for s in srcs:
        sid = s["id"]
        st_info = dict(s)
        rt = rt_map.get(sid, {})
        mounted = os.path.isdir(s["source"]) if s["type"] in ("local", "volume") else True
        st_info["mounted"] = mounted
        st_info["pending_count"] = p_map.get(sid, 0)
        st_info["syncing"] = active_sync_source_id == sid
        st_info["last_sync_iso"] = rt.get("last_sync_iso")
        st_info["last_sync_epoch"] = rt.get("last_sync_epoch")
        st_info["last_result"] = rt.get("last_result")
        st_info["last_count"] = rt.get("last_count", 0)
        st_info["last_error"] = rt.get("last_error")
        out.append(st_info)
    return out


def write_status(state: str = None, extra_uploading: list = None) -> None:
    global current_state, uploading_files_preview
    if state is not None:
        current_state = state
    if extra_uploading is not None:
        uploading_files_preview = extra_uploading

    ensure_data_dir()
    with lock:
        all_pending = []
        for sid, info in pending_by_source.items():
            for rel in sorted(info["files"]):
                all_pending.append(f"[{sid}] {rel}")

    payload = {
        "pid": os.getpid(),
        "state": current_state,
        "paused": is_paused(),
        "cloud_remote": CLOUD_REMOTE,
        "active_sync_source_id": active_sync_source_id,
        "started_at": started_at_iso,
        "heartbeat": datetime.now().astimezone().isoformat(),
        "heartbeat_epoch": int(time.time()),
        "debounce_seconds": int(DEBOUNCE_SECONDS),
        "pending_count": len(all_pending),
        "pending_preview": all_pending[:10],
        "uploading_preview": uploading_files_preview[:10],
        "transferring": list(active_transfers),
        "health": health_monitor.snapshot() if health_monitor else None,
        "restore_jobs": restore_manager.jobs_snapshot() if restore_manager else [],
        "excluded_dirs": sorted(DEV_EXCLUDED_DIRS),
        "excluded_prefixes": sorted(set(DEV_EXCLUDED_PREFIXES)),
        "daily_job": read_daily_job_status(),
        "sources": enrich_sources_status(),
    }
    tmp = f"{STATUS_FILE}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o644)
        os.replace(tmp, STATUS_FILE)
    except OSError:
        pass


def append_history(records: list) -> None:
    if not records:
        return
    ensure_data_dir()
    try:
        existing_lines = []
        if os.path.exists(HISTORY_FILE):
            with open(HISTORY_FILE, "r", encoding="utf-8", errors="replace") as f:
                existing_lines = f.readlines()
        new_lines = [json.dumps(r, ensure_ascii=False) + "\n" for r in records]
        combined = (existing_lines + new_lines)[-MAX_HISTORY_LINES:]
        tmp = f"{HISTORY_FILE}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(combined)
        os.chmod(tmp, 0o644)
        os.replace(tmp, HISTORY_FILE)
    except OSError:
        pass


def project_for(source_obj: dict, rel: str) -> str:
    if source_obj.get("filter_preset") == "dev" and "/" in rel:
        return rel.split("/")[0]
    return source_obj["name"]


def set_active_transfers(source_obj: dict, transferring: list) -> None:
    global active_transfers
    active_transfers = [
        {
            "source_id": source_obj["id"],
            "source_name": source_obj["name"],
            "project": project_for(source_obj, t["name"]),
            "path": t["name"],
            "size": int(t.get("size") or 0),
            "bytes": int(t.get("bytes") or 0),
            "percentage": int(t.get("percentage") or 0),
        }
        for t in transferring
        if isinstance(t, dict) and t.get("name")
    ]
    write_status()


def drop_active_transfer(rel: str) -> None:
    global active_transfers
    active_transfers = [t for t in active_transfers if t["path"] != rel]


def retention_days_for(source_obj: dict) -> int:
    try:
        days = int(source_obj.get("retention_days", 0) or 0)
    except (TypeError, ValueError):
        return 0
    if days < RETENTION_MIN_DAYS:
        if days > 0:
            log(f"[{source_obj.get('name')}] retention_days={days} is below minimum ({RETENTION_MIN_DAYS}); skipping prune.")
        return 0
    return days


def retention_glob_for(source_obj: dict) -> str:
    pattern = str(source_obj.get("retention_glob") or RETENTION_FILE_GLOB).strip()
    if not pattern or "/" in pattern or pattern.strip("*") == "":
        return ""
    return pattern


def rclone_glob_escape(path: str) -> str:
    return re.sub(r"([\\*?\[\]{}])", r"\\\1", path)


def find_regenerable_dirs(src_root: str) -> list:
    found = []
    prefixes = {p.rstrip("/") for p in DEV_EXCLUDED_PREFIXES}
    for dirpath, dirnames, _files in os.walk(src_root):
        rel_dir = os.path.relpath(dirpath, src_root)
        rel_dir = "" if rel_dir == "." else rel_dir
        keep = []
        for d in dirnames:
            rel = f"{rel_dir}/{d}" if rel_dir else d
            if d in DEV_ALWAYS_EXCLUDED_DIRS or rel in prefixes:
                continue
            if d in DEV_CONDITIONAL_DIRS and is_regenerable_dir(dirpath, d):
                found.append(rel)
                continue
            keep.append(d)
        dirnames[:] = keep
    return sorted(found)


def build_dev_exclude_file(src_root: str) -> str:
    lines = []
    src_file = EXCLUDE_FILE if os.path.exists(EXCLUDE_FILE) else os.path.join(REPO_DIR, "exclude.example.txt")
    if os.path.exists(src_file):
        with open(src_file, "r", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if line.endswith("/**") and line[:-3].strip("/") in DEV_CONDITIONAL_DIRS:
                    continue
                lines.append(raw.rstrip("\n"))
    regen = find_regenerable_dirs(src_root)
    lines.append("# Auto-generated: regenerable directories only")
    lines.extend(f"/{rclone_glob_escape(rel)}/**" for rel in regen)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", prefix="clonedrive-excl-dev-", suffix=".txt", delete=False
    ) as ef:
        ef.write("\n".join(lines) + "\n")
        return ef.name


def apply_retention(source_obj: dict, days: int) -> None:
    sid = source_obj["id"]
    sname = source_obj["name"]
    dst_path = source_obj["dest"]
    if not dst_path.startswith(CLOUD_PREFIX) or dst_path.rstrip("/") in (CLOUD_PREFIX, CLOUD_REMOTE):
        log(f"[{sname}] Retention skipped: unsafe destination '{dst_path}'.")
        return
    file_glob = retention_glob_for(source_obj)
    if not file_glob:
        log(f"[{sname}] Retention skipped: unsafe retention_glob '{source_obj.get('retention_glob')}'.")
        return
    cmd = [
        RCLONE_BIN, "delete", dst_path,
        "--min-age", f"{days}d",
        "--include", file_glob,
        "--max-depth", "1",
        "--log-level", "INFO",
        "--use-json-log",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=RETENTION_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        log(f"[{sname}] Retention cleanup timed out.")
        return
    deleted = []
    for raw_line in (res.stderr or "").splitlines():
        try:
            ev = json.loads(raw_line)
        except json.JSONDecodeError:
            continue
        if ev.get("object") and "Deleted" in ev.get("msg", ""):
            deleted.append(ev["object"])
    if res.returncode != 0:
        log(f"[{sname}] Retention cleanup ERROR (exit={res.returncode}).")
    if deleted:
        now_iso = datetime.now().astimezone().isoformat()
        now_epoch = int(time.time())
        append_history([
            {
                "ts": now_iso,
                "epoch": now_epoch,
                "source_id": sid,
                "source_name": sname,
                "source_type": source_obj["type"],
                "project": sname,
                "path": obj,
                "size": 0,
                "action": "deleted",
                "status": "ok",
                "note": f"Pruned cloud backup older than {days} days",
            }
            for obj in deleted
        ])
        log(f"[{sname}] Pruned {len(deleted)} backup(s) older than {days}d: {', '.join(deleted[:5])}")


def run_rclone_copy(source_obj: dict, specific_files: list = None) -> dict:
    global active_sync_source_id, active_transfers

    sid = source_obj["id"]
    sname = source_obj["name"]
    stype = source_obj["type"]
    src_path = source_obj["source"]
    dst_path = source_obj["dest"]
    preset = source_obj.get("filter_preset", "normal")

    if stype in ("local", "volume") and not os.path.isdir(src_path):
        msg = "Directory or external volume is currently unavailable."
        with lock:
            source_runtime[sid] = {
                "last_sync_iso": datetime.now().astimezone().isoformat(),
                "last_sync_epoch": int(time.time()),
                "last_result": "unmounted",
                "last_count": 0,
                "last_error": msg,
            }
        write_status()
        return {"ok": False, "error": msg}

    if is_paused():
        return {"ok": False, "error": "Backup engine is currently paused."}

    with sync_lock:
        active_sync_source_id = sid
        sizes = {}
        tmp_files_path = None
        tmp_excl_path = None
        start = time.monotonic()
        now_iso = datetime.now().astimezone().isoformat()
        now_epoch = int(time.time())
        records = []

        try:
            cmd = [RCLONE_BIN, "copy", src_path, dst_path]
            existing = []

            if specific_files is not None:
                for rel in sorted(specific_files):
                    full = os.path.join(src_path, rel)
                    try:
                        if not os.path.islink(full) and os.path.isfile(full) and not is_icloud_dataless(full):
                            existing.append(rel)
                            sizes[rel] = os.path.getsize(full)
                    except OSError:
                        continue
                if not existing:
                    return {"ok": True, "transferred": 0}

                preview = [f"[{sname}] {r}" for r in existing[:8]]
                log(f"[{sname}] Uploading ({len(existing)} file(s)): {', '.join(existing[:3])}")
                write_status("uploading", preview)

                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", prefix="clonedrive-files-", suffix=".txt", delete=False
                ) as tf:
                    for rel in existing:
                        tf.write(rel + "\n")
                    tmp_files_path = tf.name

                cmd.extend(["--files-from-raw", tmp_files_path, "--no-traverse"])
            else:
                log(f"[{sname}] Starting full sync: {src_path} -> {dst_path}")
                write_status("uploading", [f"[{sname}] Scanning: {src_path} -> {dst_path}"])
                if preset == "dev":
                    tmp_excl_path = build_dev_exclude_file(src_path)
                    cmd.extend(["--exclude-from", tmp_excl_path])
                else:
                    with tempfile.NamedTemporaryFile(
                        mode="w", encoding="utf-8", prefix="clonedrive-excl-", suffix=".txt", delete=False
                    ) as ef:
                        for pat in NORMAL_EXCLUDE_PATTERNS:
                            ef.write(pat + "\n")
                        tmp_excl_path = ef.name
                    cmd.extend(["--exclude-from", tmp_excl_path])
                if stype in ("local", "volume"):
                    cmd.append("--fast-list")
                retention = retention_days_for(source_obj)
                if retention:
                    cmd.extend(["--max-age", f"{retention}d"])

            cmd.extend([
                "--skip-links",
                "--transfers", "8",
                "--checkers", "16",
                "--drive-chunk-size", "64M",
                "--stats", "2s",
                "--log-level", "INFO",
                "--use-json-log",
            ])

            rclone_proc = subprocess.Popen(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, bufsize=1
            )

            copied_seen = set()
            error_msgs = []
            pending_history = []
            reader_lock = threading.Lock()
            total_target = len(existing) if specific_files is not None else 0

            def drain_stderr():
                assert rclone_proc.stderr is not None
                for raw_line in rclone_proc.stderr:
                    raw_line = raw_line.strip()
                    if not raw_line:
                        continue
                    try:
                        ev = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue
                    msg = ev.get("msg", "")
                    obj = ev.get("object", "")
                    level = ev.get("level", "")
                    stats = ev.get("stats")
                    if isinstance(stats, dict):
                        set_active_transfers(source_obj, stats.get("transferring") or [])
                        continue
                    if obj and "Copied" in msg:
                        drop_active_transfer(obj)
                        action = "new" if "new" in msg.lower() else "updated"
                        sz = sizes.get(obj, 0) or int(ev.get("size") or 0)
                        if sz == 0 and stype in ("local", "volume"):
                            try:
                                sz = os.path.getsize(os.path.join(src_path, obj))
                            except OSError:
                                sz = 0
                        rec = {
                            "ts": ev.get("time") or datetime.now().astimezone().isoformat(),
                            "epoch": int(time.time()),
                            "source_id": sid,
                            "source_name": sname,
                            "source_type": stype,
                            "project": project_for(source_obj, obj),
                            "path": obj,
                            "size": sz,
                            "action": action,
                            "status": "ok",
                            "batch_sec": round(time.monotonic() - start, 2),
                        }
                        with reader_lock:
                            copied_seen.add(obj)
                            pending_history.append(rec)
                            records.append(rec)
                    elif level == "error":
                        with reader_lock:
                            error_msgs.append(f"{obj}: {msg}" if obj else msg)
                            if obj:
                                rec = {
                                    "ts": ev.get("time") or datetime.now().astimezone().isoformat(),
                                    "epoch": int(time.time()),
                                    "source_id": sid,
                                    "source_name": sname,
                                    "source_type": stype,
                                    "project": project_for(source_obj, obj),
                                    "path": obj,
                                    "size": sizes.get(obj, 0),
                                    "action": "error",
                                    "status": "error",
                                    "error": msg,
                                    "batch_sec": round(time.monotonic() - start, 2),
                                }
                                pending_history.append(rec)
                                records.append(rec)

            drain_thread = threading.Thread(target=drain_stderr, daemon=True)
            drain_thread.start()

            aborted_by_pause = False
            last_hb = time.monotonic()
            while rclone_proc.poll() is None:
                if stop_event.is_set() or is_paused():
                    aborted_by_pause = is_paused()
                    rclone_proc.terminate()
                    try:
                        rclone_proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        rclone_proc.kill()
                    break
                now_m = time.monotonic()
                if now_m - start > 7200:
                    rclone_proc.kill()
                    raise subprocess.TimeoutExpired(cmd, 7200)
                if now_m - last_hb >= 4.0:
                    with reader_lock:
                        to_flush = list(pending_history)
                        pending_history.clear()
                        done_cnt = len(copied_seen)
                    if to_flush:
                        append_history(to_flush)
                    prog = (
                        f"[{sname}] {done_cnt} / {total_target} file(s) uploaded..."
                        if total_target > 0
                        else f"[{sname}] Syncing ({done_cnt} file(s) transferred)..."
                    )
                    write_status("uploading", [prog])
                    last_hb = now_m
                time.sleep(0.5)

            drain_thread.join(timeout=5)
            with reader_lock:
                remaining_flush = list(pending_history)
                pending_history.clear()
            if remaining_flush:
                append_history(remaining_flush)

            elapsed = round(time.monotonic() - start, 2)

            if aborted_by_pause:
                log(f"[{sname}] Sync paused by user ({elapsed:.1f}s)")
                return {"ok": False, "error": "Paused"}

            if rclone_proc.returncode == 0:
                log(f"[{sname}] Completed ({len(copied_seen)} file(s) transferred, {elapsed:.1f}s)")
                retention = retention_days_for(source_obj)
                if retention and specific_files is None:
                    apply_retention(source_obj, retention)
                with lock:
                    source_runtime[sid] = {
                        "last_sync_iso": datetime.now().astimezone().isoformat(),
                        "last_sync_epoch": int(time.time()),
                        "last_result": "ok",
                        "last_count": len(copied_seen),
                        "last_error": None,
                    }
            else:
                err_tail = " | ".join(error_msgs[-3:]) if error_msgs else f"exit={rclone_proc.returncode}"
                log(f"[{sname}] ERROR ({elapsed:.1f}s): {err_tail}")
                with lock:
                    source_runtime[sid] = {
                        "last_sync_iso": datetime.now().astimezone().isoformat(),
                        "last_sync_epoch": int(time.time()),
                        "last_result": "error",
                        "last_count": len(copied_seen),
                        "last_error": err_tail,
                    }
                if not records:
                    append_history([
                        {
                            "ts": now_iso,
                            "epoch": now_epoch,
                            "source_id": sid,
                            "source_name": sname,
                            "source_type": stype,
                            "project": sname,
                            "path": src_path,
                            "size": 0,
                            "action": "error",
                            "status": "error",
                            "error": err_tail,
                            "batch_sec": elapsed,
                        }
                    ])

            return {"ok": rclone_proc.returncode == 0, "transferred": len(copied_seen), "elapsed": elapsed}
        except subprocess.TimeoutExpired:
            msg = "rclone timed out"
            log(f"[{sname}] ERROR: {msg}")
            with lock:
                source_runtime[sid] = {
                    "last_sync_iso": datetime.now().astimezone().isoformat(),
                    "last_sync_epoch": int(time.time()),
                    "last_result": "error",
                    "last_count": 0,
                    "last_error": msg,
                }
            return {"ok": False, "error": msg}
        except Exception as e:
            log(f"[{sname}] ERROR: {e}")
            return {"ok": False, "error": str(e)}
        finally:
            if tmp_files_path and os.path.exists(tmp_files_path):
                try:
                    os.unlink(tmp_files_path)
                except OSError:
                    pass
            if tmp_excl_path and os.path.exists(tmp_excl_path):
                try:
                    os.unlink(tmp_excl_path)
                except OSError:
                    pass
            active_transfers = []
            active_sync_source_id = None
            write_status("paused" if is_paused() else "idle", [])


def posix_ere_escape(s: str) -> str:
    return re.sub(r"([.^$*+?()[\]{}|\\])", r"\\\1", s)


def get_realtime_local_sources() -> list:
    with lock:
        srcs = list(sources_list)
    res = [
        s for s in srcs
        if s.get("enabled", True)
        and s.get("type") in ("local", "volume")
        and s.get("mode") == "realtime"
        and os.path.isdir(s["source"])
    ]
    res.sort(key=lambda x: len(x["source"]), reverse=True)
    return res


def fswatch_manager_loop() -> None:
    global fswatch_proc
    while not stop_event.is_set():
        fswatch_reload_event.clear()
        rt_sources = get_realtime_local_sources()
        if not rt_sources:
            fswatch_reload_event.wait(5.0)
            continue

        paths = [s["source"].rstrip("/") for s in rt_sources]
        cmd = [FSWATCH_BIN, "-0", "-E", "--latency", "3", "--recursive"]
        all_dev = all(s.get("filter_preset", "normal") == "dev" for s in rt_sources)
        if all_dev:
            for d in sorted(DEV_ALWAYS_EXCLUDED_DIRS):
                cmd.extend(["--exclude", f"/{posix_ere_escape(d)}(/|$)"])
        for pref in sorted(set(DEV_EXCLUDED_PREFIXES)):
            cmd.extend(["--exclude", f"/{posix_ere_escape(pref.rstrip('/'))}(/|$)"])
        cmd.extend(["--exclude", r"/\.DS_Store$", "--exclude", r"/\._"])
        cmd.extend(paths)

        log(f"fswatch started ({len(paths)} real-time source(s)): {', '.join(paths)}")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        fswatch_proc = proc

        def read_events(p, watched):
            buf = b""
            assert p.stdout is not None
            while not stop_event.is_set() and not fswatch_reload_event.is_set():
                chunk = p.stdout.read(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\x00" in buf:
                    raw_path, buf = buf.split(b"\x00", 1)
                    if not raw_path or is_paused():
                        continue
                    try:
                        fpath = raw_path.decode("utf-8", errors="surrogateescape")
                    except Exception:
                        continue
                    matched_src = None
                    for s in watched:
                        base = s["source"].rstrip("/")
                        if fpath.startswith(base + "/"):
                            matched_src = s
                            break
                    if not matched_src:
                        continue
                    rel = fpath[len(matched_src["source"].rstrip("/")) + 1:]
                    if not rel or is_excluded(
                        rel, matched_src.get("filter_preset", "normal"), matched_src["source"].rstrip("/")
                    ):
                        continue
                    try:
                        if os.path.islink(fpath) or not os.path.isfile(fpath) or is_icloud_dataless(fpath):
                            continue
                    except OSError:
                        continue
                    now = time.monotonic()
                    sid = matched_src["id"]
                    with lock:
                        entry = pending_by_source.get(sid)
                        if entry is None:
                            pending_by_source[sid] = {"files": {rel}, "first": now, "last": now}
                        else:
                            entry["files"].add(rel)
                            entry["last"] = now

        rt_thread = threading.Thread(target=read_events, args=(proc, rt_sources), daemon=True)
        rt_thread.start()

        while not stop_event.is_set() and not fswatch_reload_event.is_set():
            if proc.poll() is not None:
                log(f"fswatch exited unexpectedly (exit={proc.returncode}); restarting in 5s.")
                stop_event.wait(5.0)
                break
            stop_event.wait(1.0)

        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
        fswatch_proc = None


# ---- Helper APIs (Browse, Discover, Remotes, Sources) ----

def browse_local(path: str) -> dict:
    home = os.path.expanduser("~")
    if not path:
        quick = [
            {"name": "Home Directory (~)", "path": home, "kind": "local"},
            {"name": "Projects", "path": os.path.join(home, "Projects"), "kind": "local"},
            {"name": "Downloads", "path": os.path.join(home, "Downloads"), "kind": "local"},
            {"name": "Documents", "path": os.path.join(home, "Documents"), "kind": "local"},
            {"name": "Desktop", "path": os.path.join(home, "Desktop"), "kind": "local"},
            {"name": "Pictures", "path": os.path.join(home, "Pictures"), "kind": "local"},
            {"name": "External & Network Volumes (/Volumes)", "path": "/Volumes", "kind": "volume"},
        ]
        entries = []
        for q in quick:
            if os.path.isdir(q["path"]):
                entries.append({
                    "name": q["name"],
                    "path": q["path"],
                    "kind": q["kind"],
                    "icloud_warning": folder_has_dataless(q["path"]),
                })
        return {"ok": True, "path": "", "parent": "", "entries": entries}

    real = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(real):
        return {"ok": False, "error": f"Directory not found: {real}"}

    entries = []
    try:
        for entry in sorted(os.scandir(real), key=lambda e: e.name.lower()):
            if entry.name.startswith(".") and entry.name not in (".config",):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    if real == "/Volumes" and os.path.islink(entry.path):
                        continue
                    entries.append({
                        "name": entry.name,
                        "path": entry.path,
                        "kind": "volume" if real == "/Volumes" else "local",
                        "icloud_warning": folder_has_dataless(entry.path, sample_limit=10) if real == home else False,
                    })
            except OSError:
                continue
    except PermissionError:
        return {"ok": False, "error": f"Permission denied: {real}"}

    parent = os.path.dirname(real) if real != "/" else ""
    return {
        "ok": True,
        "path": real,
        "parent": parent,
        "icloud_warning": folder_has_dataless(real, sample_limit=15),
        "entries": entries[:200],
    }


def browse_remote(remote_name: str, subpath: str = "") -> dict:
    if not re.match(r"^[A-Za-z0-9_-]+$", remote_name):
        return {"ok": False, "error": "Invalid remote name."}
    clean_sub = subpath.strip("/")
    target = f"{remote_name}:{clean_sub}"
    try:
        res = subprocess.run(
            [RCLONE_BIN, "lsd", target, "--timeout", "10s", "--contimeout", "8s", "--retries", "1"],
            capture_output=True,
            text=True,
            timeout=18,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip().splitlines()
            return {"ok": False, "error": err[-1] if err else "Could not list remote folder."}
        entries = []
        for line in res.stdout.splitlines():
            parts = line.strip().split(None, 4)
            if len(parts) == 5:
                name = parts[4].strip()
                full_sub = f"{clean_sub}/{name}" if clean_sub else name
                entries.append({
                    "name": name,
                    "path": f"{remote_name}:{full_sub}",
                    "subpath": full_sub,
                    "kind": "remote",
                })
        parent = "/".join(clean_sub.split("/")[:-1]) if "/" in clean_sub else ""
        return {
            "ok": True,
            "remote": remote_name,
            "path": target,
            "subpath": clean_sub,
            "parent_subpath": parent,
            "entries": entries[:200],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Connection timed out."}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def list_rclone_remotes() -> list:
    try:
        res = subprocess.run([RCLONE_BIN, "listremotes", "--long"], capture_output=True, text=True, timeout=10)
        remotes = []
        for line in res.stdout.splitlines():
            line = line.strip()
            if not line or ":" not in line:
                continue
            name, rtype = line.split(":", 1)
            remotes.append({"name": name.strip(), "type": rtype.strip()})
        return remotes
    except Exception:
        return []


def discover_network_and_volumes() -> dict:
    volumes = []
    try:
        for entry in sorted(os.scandir("/Volumes"), key=lambda e: e.name.lower()):
            if entry.name.startswith(".") or os.path.islink(entry.path):
                continue
            if entry.is_dir():
                total, used, free = (0, 0, 0)
                try:
                    du = shutil.disk_usage(entry.path)
                    total, used, free = du.total, du.used, du.free
                except OSError:
                    pass
                volumes.append({"name": entry.name, "path": entry.path, "total_bytes": total, "free_bytes": free})
    except OSError:
        pass

    hosts = {}

    def run_dnssd(service_type: str, label: str):
        try:
            p = subprocess.Popen(
                ["dns-sd", "-B", service_type, "local."],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            time.sleep(1.5)
            p.terminate()
            out, _ = p.communicate(timeout=2)
            for line in out.splitlines():
                if " Add " in line:
                    parts = line.split(None, 6)
                    if len(parts) >= 7:
                        inst = parts[6].strip()
                        key = inst.lower()
                        if key not in hosts:
                            clean_host = re.sub(r"[^A-Za-z0-9-]+", "-", inst).strip("-") + ".local"
                            hosts[key] = {"name": inst, "host": clean_host, "services": []}
                        if label not in hosts[key]["services"]:
                            hosts[key]["services"].append(label)
        except Exception:
            pass

    threads = [
        threading.Thread(target=run_dnssd, args=("_smb._tcp", "SMB")),
        threading.Thread(target=run_dnssd, args=("_sftp-ssh._tcp", "SFTP")),
        threading.Thread(target=run_dnssd, args=("_ssh._tcp", "SSH")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    for h in hosts.values():
        try:
            h["ip"] = socket.gethostbyname(h["host"])
        except OSError:
            h["ip"] = ""

    arp_devices = []
    try:
        res = subprocess.run(["arp", "-an"], capture_output=True, text=True, timeout=3)
        known_ips = {h.get("ip") for h in hosts.values() if h.get("ip")}
        for line in res.stdout.splitlines():
            m = re.match(r"^\?\s+\((\d+\.\d+\.\d+\.\d+)\)\s+at\s+([0-9a-f:]+)", line)
            if not m:
                continue
            ip, mac = m.group(1), m.group(2)
            if ip.endswith(".255") or ip.startswith("224.") or ip.startswith("239.") or mac == "ff:ff:ff:ff:ff:ff":
                continue
            if ip in known_ips:
                continue
            arp_devices.append({"name": ip, "ip": ip, "host": ip, "services": ["LAN"]})
    except Exception:
        pass

    return {
        "ok": True,
        "volumes": volumes,
        "network_hosts": list(hosts.values()) + arp_devices[:25],
        "remotes": list_rclone_remotes(),
    }


def create_network_remote(payload: dict) -> dict:
    rtype = str(payload.get("type", "")).strip().lower()
    raw_name = str(payload.get("name", "")).strip()
    host = str(payload.get("host", "")).strip()
    user = str(payload.get("user", "")).strip()
    password = str(payload.get("password", ""))
    port = str(payload.get("port", "")).strip()
    domain = str(payload.get("domain", "")).strip()
    key_file = str(payload.get("key_file", "")).strip()

    if rtype not in ("smb", "sftp"):
        return {"ok": False, "error": "Supported network types: smb or sftp."}
    if not host:
        return {"ok": False, "error": "Host or IP address is required."}

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_name or host).strip("_").lower()
    if not slug:
        slug = f"{rtype}_{int(time.time())}"
    remote_name = f"net_{slug}" if not slug.startswith("net_") else slug

    cmd = [RCLONE_BIN, "config", "create", remote_name, rtype, f"host={host}"]
    if user:
        cmd.append(f"user={user}")
    if password:
        cmd.append(f"pass={password}")
    if port:
        cmd.append(f"port={port}")
    if rtype == "smb" and domain:
        cmd.append(f"domain={domain}")
    if rtype == "sftp" and key_file:
        cmd.append(f"key_file={os.path.expanduser(key_file)}")
    cmd.append("--non-interactive")

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip().splitlines()
            return {"ok": False, "error": err[-1] if err else "Could not create remote."}

        test_sub = "/" if rtype == "sftp" else ""
        test = browse_remote(remote_name, test_sub)
        if not test.get("ok"):
            subprocess.run([RCLONE_BIN, "config", "delete", remote_name], capture_output=True, timeout=10)
            return {"ok": False, "error": f"Connection test failed: {test.get('error')}"}

        log(f"Added network remote: {remote_name} ({rtype}://{host})")
        return {"ok": True, "remote_name": remote_name, "type": rtype, "entries": test.get("entries", [])}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def add_source(payload: dict) -> dict:
    stype = str(payload.get("type", "local")).strip().lower()
    name = str(payload.get("name", "")).strip()
    src = str(payload.get("source", "")).strip()
    dst = str(payload.get("dest", "")).strip()
    mode = str(payload.get("mode", "realtime" if stype in ("local", "volume") else "periodic")).strip()
    interval_min = int(payload.get("interval_min", 30 if mode == "periodic" else 0) or 0)
    filter_preset = str(payload.get("filter_preset", "normal")).strip()
    retention_days = int(payload.get("retention_days", 0) or 0)
    retention_glob = str(payload.get("retention_glob", "")).strip()

    if stype not in ("local", "volume", "smb", "sftp"):
        return {"ok": False, "error": "Invalid source type."}
    if not src:
        return {"ok": False, "error": "Source path cannot be empty."}
    if stype in ("local", "volume"):
        src = os.path.abspath(os.path.expanduser(src))
        if not os.path.isdir(src):
            return {"ok": False, "error": f"Local folder not found: {src}"}
    if not dst:
        clean_folder = re.sub(r"[^a-zA-Z0-9._-]+", "-", name or os.path.basename(src.rstrip("/")) or "backup").strip("-")
        dst = f"{CLOUD_PREFIX}CloneDrive/{clean_folder}"
    elif not dst.startswith(CLOUD_PREFIX):
        dst = CLOUD_PREFIX + dst.lstrip("/")

    if not name:
        name = os.path.basename(src.rstrip("/")) or src

    if stype in ("smb", "sftp"):
        mode = "periodic"
        if interval_min < 5:
            interval_min = 30
    elif mode == "periodic" and interval_min < 5:
        interval_min = 30

    if filter_preset not in ("dev", "normal"):
        filter_preset = "normal"

    if retention_days > 0 and retention_days < RETENTION_MIN_DAYS:
        return {"ok": False, "error": f"Retention must be 0 (disabled) or at least {RETENTION_MIN_DAYS} days."}

    sid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "source"
    with lock:
        existing_ids = {s["id"] for s in sources_list}
        base_sid = sid
        n = 2
        while sid in existing_ids:
            sid = f"{base_sid}-{n}"
            n += 1
        new_src = {
            "id": sid,
            "name": name,
            "type": stype,
            "source": src,
            "dest": dst,
            "mode": mode,
            "interval_min": interval_min,
            "filter_preset": filter_preset,
            "enabled": True,
            "created_at": datetime.now().astimezone().isoformat(),
        }
        if retention_days >= RETENTION_MIN_DAYS:
            new_src["retention_days"] = retention_days
            if retention_glob:
                new_src["retention_glob"] = retention_glob
        save_sources(list(sources_list) + [new_src])

    log(f"Added backup source: {name} ({src} -> {dst}, mode={mode})")
    fswatch_reload_event.set()
    write_status()

    if payload.get("sync_now", True) and not is_paused():
        threading.Thread(target=run_rclone_copy, args=(new_src, None), daemon=True).start()

    return {"ok": True, "source": new_src}


def update_source_toggle(sid: str, enabled: bool) -> dict:
    with lock:
        found = None
        updated = []
        for s in sources_list:
            s2 = dict(s)
            if s2["id"] == sid:
                s2["enabled"] = bool(enabled)
                found = s2
            updated.append(s2)
        if not found:
            return {"ok": False, "error": "Source not found."}
        save_sources(updated)
    fswatch_reload_event.set()
    write_status()
    return {"ok": True, "source": found}


def delete_source(sid: str) -> dict:
    with lock:
        updated = [s for s in sources_list if s["id"] != sid]
        if len(updated) == len(sources_list):
            return {"ok": False, "error": "Source not found."}
        pending_by_source.pop(sid, None)
        source_runtime.pop(sid, None)
        save_sources(updated)
    fswatch_reload_event.set()
    write_status()
    log(f"Deleted source: {sid}")
    return {"ok": True}


def trigger_source_sync(sid: str) -> dict:
    if is_paused():
        return {"ok": False, "error": "Engine is paused. Click 'Resume' first."}
    with lock:
        src = next((dict(s) for s in sources_list if s["id"] == sid), None)
    if not src:
        return {"ok": False, "error": "Source not found."}
    threading.Thread(target=run_rclone_copy, args=(src, None), daemon=True).start()
    return {"ok": True, "message": f"Backup started for {src['name']}."}


# ---- Local Loopback Control HTTP Server ----

class ControlHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, code: int, data: dict):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_auth(self) -> bool:
        tok = self.headers.get("X-Drive-Token", "")
        if not tok or not secrets.compare_digest(tok, API_TOKEN):
            self._send_json(403, {"ok": False, "error": "Unauthorized."})
            return False
        return True

    def _read_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        if not self._check_auth():
            return
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/browse":
            remote = qs.get("remote", [""])[0]
            path = qs.get("path", [""])[0]
            self._send_json(200, browse_remote(remote, path) if remote else browse_local(path))
        elif parsed.path == "/discover":
            self._send_json(200, discover_network_and_volumes())
        elif parsed.path == "/remotes":
            self._send_json(200, {"ok": True, "remotes": list_rclone_remotes()})
        elif parsed.path == "/health":
            self._send_json(200, {"ok": True, "health": health_monitor.snapshot()})
        elif parsed.path == "/restore/list":
            self._send_json(200, restore_manager.list_remote(qs.get("source_id", [""])[0], qs.get("path", [""])[0]))
        elif parsed.path == "/restore/jobs":
            self._send_json(200, {"ok": True, "jobs": restore_manager.jobs_snapshot()})
        else:
            self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        if not self._check_auth():
            return
        parsed = urllib.parse.urlparse(self.path)
        body = self._read_body()

        if parsed.path == "/control":
            cmd = body.get("control")
            if cmd == "pause":
                set_paused(True)
                self._send_json(200, {"ok": True, "paused": True})
            elif cmd == "resume":
                set_paused(False)
                self._send_json(200, {"ok": True, "paused": False})
            else:
                self._send_json(400, {"ok": False, "error": "Invalid control command."})
        elif parsed.path == "/remotes/create":
            self._send_json(200, create_network_remote(body))
        elif parsed.path == "/sources/add":
            self._send_json(200, add_source(body))
        elif parsed.path == "/sources/toggle":
            self._send_json(200, update_source_toggle(str(body.get("id", "")), bool(body.get("enabled", True))))
        elif parsed.path == "/sources/delete":
            self._send_json(200, delete_source(str(body.get("id", ""))))
        elif parsed.path == "/sources/sync":
            self._send_json(200, trigger_source_sync(str(body.get("id", ""))))
        elif parsed.path == "/health/test-notify":
            self._send_json(200, health_monitor.send_test())
        elif parsed.path == "/health/restore-test":
            self._send_json(200, health_monitor.start_restore_test())
        elif parsed.path == "/restore/start":
            self._send_json(200, restore_manager.start(
                str(body.get("source_id", "")), str(body.get("path", "")), bool(body.get("is_dir"))
            ))
        elif parsed.path == "/restore/reveal":
            self._send_json(200, restore_manager.reveal(str(body.get("job_id", ""))))
        elif parsed.path == "/restore/db-list":
            self._send_json(200, restore_manager.db_list(str(body.get("job_id", ""))))
        elif parsed.path == "/restore/db-import":
            self._send_json(200, restore_manager.db_import(str(body.get("job_id", "")), str(body.get("db", ""))))
        else:
            self._send_json(404, {"ok": False, "error": "Not found"})


class ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_api_server():
    server = ReusableTCPServer((API_HOST, API_PORT), ControlHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log(f"Control API listening on http://{API_HOST}:{API_PORT}")
    return server


def handle_signal(signum, _frame):
    log(f"Received stop signal ({signum}), shutting down...")
    stop_event.set()
    fswatch_reload_event.set()
    if fswatch_proc and fswatch_proc.poll() is None:
        try:
            fswatch_proc.terminate()
        except OSError:
            pass


def current_sources() -> list:
    with lock:
        return [dict(s) for s in sources_list]


def current_runtime() -> dict:
    with lock:
        return {k: dict(v) for k, v in source_runtime.items()}


def start_health_and_restore() -> None:
    global health_monitor, restore_manager
    health_monitor = drive_health.HealthMonitor(CONFIG, current_sources, current_runtime, log, HISTORY_FILE)
    restore_manager = drive_restore.RestoreManager(CONFIG, current_sources, log)
    threading.Thread(target=health_monitor.run, args=(stop_event,), daemon=True).start()


def main() -> int:
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    ensure_data_dir()
    init_token()
    load_sources()
    start_health_and_restore()
    api_server = start_api_server()

    log(f"CloneDrive daemon started ({len(sources_list)} source(s), debounce={int(DEBOUNCE_SECONDS)}s)")
    write_status("paused" if is_paused() else "idle", [])

    threading.Thread(target=fswatch_manager_loop, daemon=True).start()
    last_heartbeat = time.monotonic()

    try:
        while not stop_event.is_set():
            if is_paused():
                with lock:
                    pending_by_source.clear()
                if current_state != "paused" or (time.monotonic() - last_heartbeat) >= 10.0:
                    if current_state != "paused":
                        log("Daemon paused via dashboard.")
                    write_status("paused", [])
                    last_heartbeat = time.monotonic()
                stop_event.wait(1.0)
                continue

            if current_state == "paused":
                log("Daemon resumed via dashboard.")
                write_status("idle", [])
                last_heartbeat = time.monotonic()

            batch_sid, batch_files, has_pending = None, None, False
            now_mono = time.monotonic()
            with lock:
                for sid, info in list(pending_by_source.items()):
                    if info["files"]:
                        has_pending = True
                        if (now_mono - info["last"]) >= DEBOUNCE_SECONDS or (now_mono - info["first"]) >= MAX_WAIT_SECONDS:
                            batch_sid = sid
                            batch_files = list(info["files"])
                            del pending_by_source[sid]
                            break

            if batch_sid and batch_files:
                with lock:
                    src_obj = next((dict(s) for s in sources_list if s["id"] == batch_sid), None)
                if src_obj and src_obj.get("enabled", True):
                    run_rclone_copy(src_obj, batch_files)
                last_heartbeat = time.monotonic()
                continue

            now_epoch = time.time()
            due_source = None
            with lock:
                for s in sources_list:
                    if not s.get("enabled", True) or s.get("mode") != "periodic":
                        continue
                    interval_sec = max(300, int(s.get("interval_min", 30)) * 60)
                    last_ep = source_runtime.get(s["id"], {}).get("last_sync_epoch") or 0
                    if now_epoch - last_ep >= interval_sec:
                        due_source = dict(s)
                        break

            if due_source:
                run_rclone_copy(due_source, None)
                last_heartbeat = time.monotonic()
                continue

            desired_state = "uploading" if active_sync_source_id else ("pending" if has_pending else "idle")
            if desired_state != current_state or (now_mono - last_heartbeat) >= 10.0:
                write_status(desired_state)
                last_heartbeat = now_mono
            stop_event.wait(1.0)
    finally:
        api_server.shutdown()
        if fswatch_proc and fswatch_proc.poll() is None:
            fswatch_proc.terminate()
            try:
                fswatch_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                fswatch_proc.kill()
        write_status("stopped", [])
        log("CloneDrive daemon stopped.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
