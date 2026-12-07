"""
CloneDrive Backup Health Monitor (runs inside clonedrive_daemon.py).

- Webhook alerts (e.g. Home Assistant -> mobile push) + macOS Notification Center
- Hourly dead-man's-switch heartbeat signal
- Automated checks: source errors, periodic source freshness, cloud auth/quota,
  database backup freshness & verification (auto catch-up if missed),
  and weekly automated end-to-end restore verification
- Suppresses cloud alerts while offline or waking from sleep.
"""

import json
import os
import socket
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request
from datetime import datetime

FIRST_CHECK_DELAY_SEC = 90
CHECK_INTERVAL_SEC = 600
HEARTBEAT_INTERVAL_SEC = 3600
QUOTA_INTERVAL_SEC = 6 * 3600
QUOTA_WARN_RATIO = 0.90
SOURCE_ERROR_GRACE_SEC = 3600
PERIODIC_STALE_MIN_SEC = 6 * 3600
DB_STALE_SEC = 26 * 3600
DB_STALE_ALERT_EXTRA_SEC = 2 * 3600
DB_CATCHUP_MIN_GAP_SEC = 6 * 3600
DB_SCRIPT_TIMEOUT_SEC = 1800
RESTORE_TEST_INTERVAL_SEC = 7 * 24 * 3600
RESTORE_SAMPLE_FILES = 20
REALERT_SEC = 12 * 3600
HTTP_TIMEOUT_SEC = 8
RCLONE_TIMEOUT_SEC = 900
DUMP_END_MARKER = b"-- Dump completed"


def now_epoch() -> int:
    return int(time.time())


def iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def has_internet() -> bool:
    try:
        socket.getaddrinfo("www.googleapis.com", 443)
        return True
    except OSError:
        return False


def read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    tmp = f"{path}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def verify_dump_archive(path: str) -> dict:
    """Opens a .tar.gz archive and verifies every .sql dump ends with the completion marker."""
    checked, broken = 0, []
    with tarfile.open(path, "r:gz") as tf:
        for member in tf:
            if not member.isfile() or not member.name.endswith(".sql"):
                continue
            fh = tf.extractfile(member)
            tail = b""
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                tail = (tail + chunk)[-512:]
            checked += 1
            if DUMP_END_MARKER not in tail:
                broken.append(os.path.basename(member.name))
    return {"checked": checked, "broken": broken}


class Notifier:
    """HTTP webhook (e.g. Home Assistant / mobile push) + native macOS notification."""

    def __init__(self, alerts_file: str, log):
        self.alerts_file = alerts_file
        self.log = log

    def urls(self) -> list:
        cfg = read_json(self.alerts_file, {})
        return [u for u in cfg.get("webhook_urls", []) if isinstance(u, str) and u.startswith("http")]

    def post(self, payload: dict) -> bool:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        for url in self.urls():
            req = urllib.request.Request(
                url,
                data=body,
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SEC) as res:
                    if 200 <= res.status < 300:
                        return True
            except OSError:
                continue
        return False

    def send(self, title: str, message: str, kind: str = "alert") -> bool:
        if kind != "heartbeat":
            self._mac_notify(title, message)
        ok = self.post({"type": kind, "title": title, "message": message})
        if kind != "heartbeat":
            self.log(f"[Health] Notification {'sent' if ok else 'FAILED'}: {title} — {message}")
        return ok

    @staticmethod
    def _mac_notify(title: str, message: str) -> None:
        script = f"display notification {json.dumps(message)} with title {json.dumps(title)}"
        try:
            subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass


class HealthMonitor:
    def __init__(self, config: dict, get_sources, get_runtime, log, history_file: str):
        self.config = config
        self.get_sources = get_sources
        self.get_runtime = get_runtime
        self.rclone = config["rclone_bin"]
        self.cloud_remote = config["cloud_remote"].rstrip(":")
        self.state_file = config["health_state_file"]
        self.alerts_file = config["alerts_file"]
        self.mysql_cfg = config.get("mysql") or {}
        self.log = log
        self.history_file = history_file
        self.notifier = Notifier(self.alerts_file, log)
        self.lock = threading.RLock()
        self.restore_test_running = False
        self.internet = True
        self.state = read_json(self.state_file, {})
        for key, empty in (("alerts", {}), ("source_errors", {}), ("last_ok", {})):
            self.state.setdefault(key, empty)

    def _mysql_enabled(self) -> bool:
        return bool(self.mysql_cfg.get("enabled")) or bool(self._source("mysql"))

    def _mysql_running(self) -> bool:
        bin_dir = os.path.expanduser(self.mysql_cfg.get("bin_dir", "/opt/homebrew/bin"))
        mysqladmin = os.path.join(bin_dir, "mysqladmin")
        user = self.mysql_cfg.get("user", "root")
        sock = os.path.expanduser(self.mysql_cfg.get("socket", ""))
        cmd = [mysqladmin]
        if sock:
            cmd.append(f"--socket={sock}")
        cmd.extend(["-u", user, "ping"])
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=10)
            return res.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _newest_db_backup(self) -> tuple:
        mysql_dir = os.path.expanduser(self.mysql_cfg.get("backup_dir", "~/Backups/mysql"))
        try:
            names = [n for n in os.listdir(mysql_dir) if n.startswith("mysql-") and n.endswith(".tar.gz")]
        except OSError:
            return "", 0
        if not names:
            return "", 0
        best = max(names, key=lambda n: os.path.getmtime(os.path.join(mysql_dir, n)))
        return best, int(os.path.getmtime(os.path.join(mysql_dir, best)))

    # ---- state ----
    def save(self) -> None:
        with self.lock:
            try:
                write_json(self.state_file, self.state)
            except OSError as e:
                self.log(f"[Health] Failed to save state: {e}")

    def snapshot(self) -> dict:
        with self.lock:
            alerts = [dict(v, key=k) for k, v in self.state["alerts"].items()]
            name, mtime = self._newest_db_backup() if self._mysql_enabled() else ("", 0)
            mysql_status_path = os.path.expanduser(
                self.mysql_cfg.get("status_file", "~/.config/clonedrive/mysql-backup-status.json")
            )
            return {
                "alerts": sorted(alerts, key=lambda a: a.get("since", 0)),
                "internet": self.internet,
                "notify_configured": bool(self.notifier.urls()),
                "last_heartbeat": self.state.get("last_heartbeat", 0),
                "quota": self.state.get("quota"),
                "db_enabled": self._mysql_enabled(),
                "db_backup": {
                    "file": name,
                    "epoch": mtime,
                    "status": read_json(mysql_status_path, None) if self._mysql_enabled() else None,
                },
                "restore_test": self.state.get("restore_test"),
                "restore_test_running": self.restore_test_running,
            }

    # ---- alerts ----
    def raise_alert(self, key: str, title: str, message: str) -> None:
        now = now_epoch()
        with self.lock:
            alert = self.state["alerts"].get(key) or {"since": now, "last_sent": 0}
            alert = {**alert, "title": title, "message": message}
            self.state["alerts"][key] = alert
            due = now - alert["last_sent"] >= REALERT_SEC
        if due and self.notifier.send(f"Warning: {title}", message):
            with self.lock:
                self.state["alerts"][key] = {**self.state["alerts"][key], "last_sent": now}

    def clear_alert(self, key: str, ok_message: str = "") -> None:
        with self.lock:
            alert = self.state["alerts"].pop(key, None)
        if alert and alert.get("last_sent"):
            self.notifier.send(f"Resolved: {alert['title']}", ok_message or "Issue resolved.")

    def send_test(self) -> dict:
        ok = self.notifier.send(
            "CloneDrive: Test Notification",
            "Backup health alerts will be delivered like this.",
            "test",
        )
        return {"ok": ok, "error": None if ok else "Webhook unreachable (check alerts.json)."}

    # ---- main loop ----
    def run(self, stop_event) -> None:
        stop_event.wait(FIRST_CHECK_DELAY_SEC)
        while not stop_event.is_set():
            try:
                self.tick()
            except Exception as e:
                self.log(f"[Health] Check error: {e}")
            stop_event.wait(CHECK_INTERVAL_SEC)

    def tick(self) -> None:
        self.internet = has_internet()
        if self.internet:
            self._heartbeat()
            self._check_quota()
        self._check_sources()
        if self._mysql_enabled():
            self._check_db_backup()
        if self.internet:
            self._restore_test_if_due()
        self.save()

    def _heartbeat(self) -> None:
        if now_epoch() - self.state.get("last_heartbeat", 0) < HEARTBEAT_INTERVAL_SEC:
            return
        if self.notifier.send("heartbeat", "", "heartbeat"):
            self.state["last_heartbeat"] = now_epoch()

    def _check_sources(self) -> None:
        runtime = self.get_runtime()
        now = now_epoch()
        for src in self.get_sources():
            if not src.get("enabled", True):
                continue
            sid, name = src["id"], src["name"]
            rt = runtime.get(sid) or {}
            result = rt.get("last_result")
            if result == "ok":
                self.state["last_ok"][sid] = rt.get("last_sync_epoch") or now
                self.state["source_errors"].pop(sid, None)
                self.clear_alert(f"source:{sid}", f"{name} is syncing to cloud again.")
            elif result == "error" and self.internet:
                first = self.state["source_errors"].setdefault(sid, now)
                if now - first >= SOURCE_ERROR_GRACE_SEC:
                    err = (rt.get("last_error") or "")[:180]
                    self.raise_alert(
                        f"source:{sid}",
                        f"Backup failure: {name}",
                        f"{name} has been failing for over 1 hour. Last error: {err}",
                    )
            self._check_periodic_stale(src, now)

    def _check_periodic_stale(self, src: dict, now: int) -> None:
        if src.get("mode") != "periodic":
            return
        sid, name = src["id"], src["name"]
        last_ok = self.state["last_ok"].get(sid)
        limit = max(PERIODIC_STALE_MIN_SEC, 3 * 60 * int(src.get("interval_min", 30)))
        if last_ok and self.internet and now - last_ok > limit:
            hours = (now - last_ok) // 3600
            self.raise_alert(
                f"stale:{sid}",
                f"Backup overdue: {name}",
                f"{name} has not completed a backup in {hours} hours.",
            )
        elif last_ok and now - last_ok <= limit:
            self.clear_alert(f"stale:{sid}", f"{name} backup is back on schedule.")

    def _check_quota(self) -> None:
        if now_epoch() - self.state.get("quota_checked", 0) < QUOTA_INTERVAL_SEC:
            return
        self.state["quota_checked"] = now_epoch()
        try:
            res = subprocess.run(
                [self.rclone, "about", f"{self.cloud_remote}:", "--json"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            info = json.loads(res.stdout) if res.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            info = None
        if not info or not info.get("total"):
            self.raise_alert(
                "drive_auth",
                "Cloud storage disconnected",
                "Cannot reach Google Drive; OAuth session may have expired. Check the dashboard.",
            )
            return
        self.clear_alert("drive_auth", "Cloud storage connection restored.")
        ratio = info.get("used", 0) / info["total"]
        self.state["quota"] = {
            **{k: info.get(k) for k in ("total", "used", "free", "trashed")},
            "ratio": round(ratio, 4),
            "ts": iso_now(),
        }
        if ratio >= QUOTA_WARN_RATIO:
            self.raise_alert(
                "drive_quota",
                "Cloud storage nearly full",
                f"Cloud storage is {round(ratio * 100)}% full. Backups will fail if space runs out.",
            )
        else:
            self.clear_alert("drive_quota", "Cloud storage has sufficient free space again.")

    def _check_db_backup(self) -> None:
        name, mtime = self._newest_db_backup()
        mysql_status_path = os.path.expanduser(
            self.mysql_cfg.get("status_file", "~/.config/clonedrive/mysql-backup-status.json")
        )
        status = read_json(mysql_status_path, None)
        if status and status.get("file") == name and (status.get("failed") or not status.get("verified")):
            self.raise_alert(
                "db_verify",
                "Database backup integrity failure",
                f"{name}: {len(status.get('failed', []))} database(s) failed, "
                f"archive check={'ok' if status.get('verified') else 'FAILED'}.",
            )
        elif status and status.get("file") == name:
            self.clear_alert("db_verify", f"Latest database backup ({name}) verified successfully.")
        self._check_db_fresh(mtime)

    def _check_db_fresh(self, mtime: int) -> None:
        age = now_epoch() - mtime if mtime else 10 ** 9
        if age <= DB_STALE_SEC:
            self.clear_alert("db_stale", "Database backup is up to date.")
            return
        running = self._mysql_running()
        script_path = os.path.expanduser(self.mysql_cfg.get("script_path", ""))
        if running and script_path and os.path.isfile(script_path) and now_epoch() - self.state.get("last_catchup", 0) >= DB_CATCHUP_MIN_GAP_SEC:
            self.state["last_catchup"] = now_epoch()
            self.log("[Health] Triggering catch-up database backup...")
            threading.Thread(target=self._run_db_script, args=(script_path,), daemon=True).start()
            return
        if age > DB_STALE_SEC + DB_STALE_ALERT_EXTRA_SEC:
            why = "MySQL server is not running." if not running else "Catch-up backup attempt also failed."
            hours = "never" if not mtime else f"{age // 3600} hours ago"
            self.raise_alert(
                "db_stale",
                "Database backup overdue",
                f"Last database backup: {hours}. {why}",
            )

    def _run_db_script(self, script_path: str) -> None:
        try:
            res = subprocess.run(["/bin/bash", script_path], capture_output=True, timeout=DB_SCRIPT_TIMEOUT_SEC)
            self.log(f"[Health] Catch-up database backup finished (exit={res.returncode}).")
        except (OSError, subprocess.TimeoutExpired) as e:
            self.log(f"[Health] Catch-up database backup error: {e}")

    # ---- weekly restore verification ----
    def _restore_test_if_due(self) -> None:
        last = (self.state.get("restore_test") or {}).get("epoch", 0)
        if now_epoch() - last >= RESTORE_TEST_INTERVAL_SEC:
            self.start_restore_test()

    def start_restore_test(self) -> dict:
        with self.lock:
            if self.restore_test_running:
                return {"ok": False, "error": "Restore test is already running."}
            self.restore_test_running = True
        threading.Thread(target=self._restore_test, daemon=True).start()
        return {"ok": True, "message": "Restore verification test started."}

    def _restore_test(self) -> None:
        self.log("[Health] Restore test started (downloading and verifying cloud backups).")
        result = {"epoch": now_epoch(), "ts": iso_now()}
        try:
            with tempfile.TemporaryDirectory(prefix="clonedrive-restore-test-") as tmp:
                result["db"] = self._test_db_restore(tmp)
                result["files"] = self._test_file_restore(tmp)
            result["ok"] = result["db"].get("ok", False) and result["files"].get("ok", False)
        except Exception as e:
            result.update(ok=False, error=str(e))
        with self.lock:
            self.state["restore_test"] = result
            self.restore_test_running = False
        self._report_restore_test(result)
        self.save()

    def _report_restore_test(self, result: dict) -> None:
        self.log(f"[Health] Restore test: {'PASSED' if result.get('ok') else 'FAILED'} {result}")
        if result.get("ok"):
            self.clear_alert("restore_test", "Automated restore verification passed.")
            return
        detail = result.get("error") or result.get("db", {}).get("error") or result.get("files", {}).get("error")
        self.raise_alert(
            "restore_test",
            "Restore verification failed",
            f"Cloud backup could not be restored or verified: {detail}",
        )

    def _source(self, sid: str):
        return next((s for s in self.get_sources() if s.get("id") == sid), None)

    def _first_local_source(self):
        return next((s for s in self.get_sources() if s.get("type") == "local" and s.get("id") != "mysql"), None)

    def _test_db_restore(self, tmp: str) -> dict:
        src = self._source("mysql")
        if not src:
            return {"ok": True, "skipped": "No MySQL source configured"}
        listing = self._rclone_json(["lsjson", src["dest"], "--files-only", "--include", "mysql-*.tar.gz"])
        if not listing:
            return {"ok": False, "error": "No database archive found in cloud."}
        newest = max(listing, key=lambda e: e.get("ModTime", ""))
        local = os.path.join(tmp, newest["Name"])
        res = subprocess.run(
            [self.rclone, "copyto", f"{src['dest']}/{newest['Name']}", local],
            capture_output=True,
            text=True,
            timeout=RCLONE_TIMEOUT_SEC,
        )
        if res.returncode != 0:
            return {"ok": False, "error": f"Download failed: {res.stderr[-200:]}"}
        check = verify_dump_archive(local)
        ok = check["checked"] > 0 and not check["broken"]
        extra = {} if ok else {"error": f"Corrupt dumps: {', '.join(check['broken'][:5]) or 'empty archive'}"}
        return {"ok": ok, "file": newest["Name"], "size": newest.get("Size"), **check, **extra}

    def _test_file_restore(self, tmp: str) -> dict:
        src = self._first_local_source()
        if not src:
            return {"ok": True, "skipped": "No local source configured"}
        sample = self._sample_unchanged_files(src)
        if not sample:
            return {"ok": True, "skipped": "No unchanged files available to verify yet"}
        list_path = os.path.join(tmp, "files.txt")
        with open(list_path, "w", encoding="utf-8") as f:
            f.write("\n".join(sample) + "\n")
        res = subprocess.run(
            [self.rclone, "check", src["source"], src["dest"], "--files-from-raw", list_path, "--download", "--one-way"],
            capture_output=True,
            text=True,
            timeout=RCLONE_TIMEOUT_SEC,
        )
        ok = res.returncode == 0
        extra = {} if ok else {"error": f"Byte mismatch detected among {len(sample)} sampled files."}
        return {"ok": ok, "checked": len(sample), **extra}

    def _sample_unchanged_files(self, src: dict) -> list:
        """Selects recently uploaded files that have not been modified locally since upload."""
        picked, seen = [], set()
        try:
            with open(self.history_file, "r", encoding="utf-8") as f:
                lines = f.readlines()[-3000:]
        except OSError:
            return []
        for raw in reversed(lines):
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            rel = rec.get("path", "")
            if rec.get("source_id") != src["id"] or rec.get("status") != "ok" or rec.get("action") == "deleted":
                continue
            if not rel or rel in seen:
                continue
            seen.add(rel)
            full = os.path.join(src["source"], rel)
            try:
                if os.path.isfile(full) and os.path.getmtime(full) <= rec.get("epoch", 0) - 2:
                    picked.append(rel)
            except OSError:
                continue
            if len(picked) >= RESTORE_SAMPLE_FILES:
                break
        return picked

    def _rclone_json(self, args: list):
        try:
            res = subprocess.run([self.rclone, *args], capture_output=True, text=True, timeout=120)
            return json.loads(res.stdout) if res.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            return None
