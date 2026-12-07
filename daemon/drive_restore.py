"""
CloneDrive Non-Destructive Restore Manager (runs inside clonedrive_daemon.py).

Safety guarantees:
- Never overwrites any existing local file or folder.
  Downloads always go to <restore_root>/<timestamp>/<name>.
- Never overwrites any existing MySQL/MariaDB database.
  Database imports always stream into a brand-new database (<db>_restored_<timestamp>)
  while stripping CREATE DATABASE / USE statements from the dump.
"""

import json
import os
import re
import subprocess
import tarfile
import threading
import time
import uuid
from datetime import datetime

MAX_JOBS_SHOWN = 20
LIST_TIMEOUT_SEC = 90
COPY_TIMEOUT_SEC = 6 * 3600
IMPORT_TIMEOUT_SEC = 3 * 3600
MYSQL_NAME_MAX = 64
SAFE_DB_NAME = re.compile(r"^[A-Za-z0-9_\-]+$")
SKIP_DUMP_LINE = re.compile(rb"^(CREATE DATABASE |USE `)")


def clean_rel(path: str) -> str:
    """Validates a relative remote path; rejects '..' traversal and null bytes."""
    parts = [p for p in (path or "").replace("\\", "/").split("/") if p not in ("", ".")]
    if any(p == ".." or "\x00" in p for p in parts):
        raise ValueError("Invalid path.")
    return "/".join(parts)


def stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H%M%S")


class RestoreManager:
    def __init__(self, config: dict, get_sources, log):
        self.config = config
        self.get_sources = get_sources
        self.rclone = config["rclone_bin"]
        self.cloud_prefix = config["cloud_remote"].rstrip(":") + ":"
        self.restore_root = os.path.expanduser(config.get("restore_root", "~/Backups/Restored"))
        self.mysql_cfg = config.get("mysql") or {}
        self.log = log
        self.lock = threading.Lock()
        self.jobs = {}

    def _mysql_cmd(self, *args: str) -> list:
        bin_dir = os.path.expanduser(self.mysql_cfg.get("bin_dir", "/opt/homebrew/bin"))
        mysql_bin = os.path.join(bin_dir, "mysql")
        sock = os.path.expanduser(self.mysql_cfg.get("socket", ""))
        user = self.mysql_cfg.get("user", "root")
        cmd = [mysql_bin]
        if sock:
            cmd.append(f"--socket={sock}")
        cmd.extend(["-u", user, *args])
        return cmd

    # ---- helpers ----
    def _source(self, sid: str) -> dict:
        src = next((s for s in self.get_sources() if s.get("id") == sid), None)
        if not src:
            raise ValueError("Source not found.")
        if not str(src.get("dest", "")).startswith(self.cloud_prefix):
            raise ValueError("This source has no cloud destination.")
        return src

    def _remote(self, src: dict, rel: str) -> str:
        base = src["dest"].rstrip("/")
        return f"{base}/{rel}" if rel else base

    def _update(self, job_id: str, **fields) -> None:
        with self.lock:
            self.jobs[job_id] = {**self.jobs[job_id], **fields}

    def _new_job(self, **fields) -> str:
        job_id = uuid.uuid4().hex[:12]
        with self.lock:
            self.jobs[job_id] = {
                "id": job_id,
                "state": "running",
                "started": int(time.time()),
                "finished": None,
                "error": None,
                **fields,
            }
        return job_id

    def _job(self, job_id: str) -> dict:
        with self.lock:
            job = self.jobs.get(job_id)
        if not job:
            raise ValueError("Restore job not found.")
        return dict(job)

    def jobs_snapshot(self) -> list:
        with self.lock:
            items = sorted(self.jobs.values(), key=lambda j: j["started"], reverse=True)
        return [dict(j) for j in items[:MAX_JOBS_SHOWN]]

    # ---- browsing ----
    def list_remote(self, sid: str, rel: str) -> dict:
        try:
            src = self._source(sid)
            rel = clean_rel(rel)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        try:
            res = subprocess.run(
                [self.rclone, "lsjson", self._remote(src, rel), "--max-depth", "1"],
                capture_output=True,
                text=True,
                timeout=LIST_TIMEOUT_SEC,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Cloud listing timed out."}
        if res.returncode != 0:
            return {"ok": False, "error": (res.stderr.strip().splitlines() or ["Listing failed."])[-1][:300]}
        entries = [
            {
                "name": e["Name"],
                "path": f"{rel}/{e['Name']}" if rel else e["Name"],
                "is_dir": bool(e.get("IsDir")),
                "size": e.get("Size", -1),
                "modtime": e.get("ModTime", ""),
            }
            for e in json.loads(res.stdout or "[]")
        ]
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
        parent = "/".join(rel.split("/")[:-1]) if rel else None
        return {
            "ok": True,
            "source_id": sid,
            "source_name": src["name"],
            "path": rel,
            "parent": parent,
            "entries": entries,
        }

    # ---- file/folder restore ----
    def start(self, sid: str, rel: str, is_dir: bool) -> dict:
        try:
            src = self._source(sid)
            rel = clean_rel(rel)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        name = rel.split("/")[-1] if rel else src["name"]
        target = os.path.join(self.restore_root, stamp(), name)
        job_id = self._new_job(
            kind="restore",
            source_id=sid,
            source_name=src["name"],
            remote_path=rel,
            is_dir=bool(is_dir),
            target=target,
            is_db_archive=bool(re.match(r"^mysql-.*\.tar\.gz$", name)),
        )
        threading.Thread(
            target=self._run_copy,
            args=(job_id, self._remote(src, rel), target, is_dir),
            daemon=True,
        ).start()
        return {"ok": True, "job_id": job_id, "target": target}

    def _run_copy(self, job_id: str, remote: str, target: str, is_dir: bool) -> None:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        verb = "copy" if is_dir else "copyto"
        self.log(f"[Restore] Started: {remote} -> {target}")
        try:
            res = subprocess.run(
                [self.rclone, verb, remote, target],
                capture_output=True,
                text=True,
                timeout=COPY_TIMEOUT_SEC,
            )
            ok = res.returncode == 0
            err = None if ok else (res.stderr.strip().splitlines() or ["Unknown error"])[-1][:300]
        except Exception as e:
            ok, err = False, ("Timed out." if isinstance(e, subprocess.TimeoutExpired) else str(e)[:300])
        self._update(job_id, state="done" if ok else "error", error=err, finished=int(time.time()))
        self.log(f"[Restore] {'Completed' if ok else 'ERROR'}: {target} {err or ''}")

    def reveal(self, job_id: str) -> dict:
        try:
            job = self._job(job_id)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if not os.path.exists(job["target"]):
            return {"ok": False, "error": "Restored file not found on disk."}
        subprocess.run(["/usr/bin/open", "-R", job["target"]], capture_output=True, timeout=10)
        return {"ok": True}

    # ---- database import ----
    def db_list(self, job_id: str) -> dict:
        try:
            job = self._job(job_id)
            if not job.get("is_db_archive") or job["state"] != "done":
                raise ValueError("Restore a database archive (mysql-*.tar.gz) first.")
            with tarfile.open(job["target"], "r:gz") as tf:
                names = sorted(os.path.basename(m.name)[:-4] for m in tf if m.isfile() and m.name.endswith(".sql"))
        except (ValueError, OSError, tarfile.TarError) as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "databases": names}

    def db_import(self, job_id: str, db: str) -> dict:
        try:
            job = self._job(job_id)
            if db not in self.db_list(job_id).get("databases", []):
                raise ValueError("Database not found inside archive.")
            new_name = f"{db}_restored_{datetime.now().strftime('%Y%m%d_%H%M')}"[:MYSQL_NAME_MAX]
            if not SAFE_DB_NAME.match(new_name):
                raise ValueError("Database name contains unsupported characters; import the .sql manually.")
            if new_name in self._existing_databases():
                raise ValueError(f"{new_name} already exists; try again in one minute.")
        except (ValueError, OSError, subprocess.SubprocessError) as e:
            return {"ok": False, "error": str(e)}
        imp_id = self._new_job(
            kind="db_import",
            source_name="Database",
            remote_path=db,
            target=new_name,
            archive=job["target"],
        )
        threading.Thread(
            target=self._run_import,
            args=(imp_id, job["target"], db, new_name),
            daemon=True,
        ).start()
        return {"ok": True, "job_id": imp_id, "new_database": new_name}

    def _existing_databases(self) -> set:
        res = subprocess.run(
            self._mysql_cmd("-N", "-B", "-e", "SHOW DATABASES"),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode != 0:
            raise ValueError("MySQL server is not reachable.")
        return set(res.stdout.split())

    def _run_import(self, job_id: str, archive: str, db: str, new_name: str) -> None:
        self.log(f"[Restore] Importing database: {db} -> {new_name}")
        try:
            create = subprocess.run(
                self._mysql_cmd("-e", f"CREATE DATABASE `{new_name}` CHARACTER SET utf8mb4"),
                capture_output=True,
                text=True,
                timeout=60,
            )
            if create.returncode != 0:
                raise RuntimeError(create.stderr.strip()[:300])
            self._stream_dump(archive, db, new_name)
            self._update(job_id, state="done", finished=int(time.time()))
            self.log(f"[Restore] Database ready: {new_name}")
        except Exception as e:
            self._update(job_id, state="error", error=str(e)[:300] or type(e).__name__, finished=int(time.time()))
            self.log(f"[Restore] Database import ERROR ({new_name}): {e!r}")

    def _stream_dump(self, archive: str, db: str, new_name: str) -> None:
        """Streams the .sql member from tar.gz into mysql while stripping CREATE DATABASE/USE."""
        proc = subprocess.Popen(
            self._mysql_cmd(new_name),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            with tarfile.open(archive, "r:gz") as tf:
                member = next(m for m in tf if m.isfile() and os.path.basename(m.name) == f"{db}.sql")
                for line in tf.extractfile(member):
                    if not SKIP_DUMP_LINE.match(line):
                        proc.stdin.write(line)
            proc.stdin.close()
            err = proc.stderr.read()
            proc.wait(timeout=IMPORT_TIMEOUT_SEC)
        except BaseException:
            proc.kill()
            raise
        if proc.returncode != 0:
            raise RuntimeError(err.decode("utf-8", "replace").strip()[:300])
