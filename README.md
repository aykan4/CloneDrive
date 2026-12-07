# CloneDrive

**CloneDrive** is a lightweight, self-hosted macOS cloud backup and disaster-recovery center built on top of **[rclone](https://rclone.org/)** and native **macOS FSEvents (`fswatch`)**.

It replaces heavy desktop sync clients (which frequently freeze or consume gigabytes of RAM on developer workspaces containing hundreds of thousands of small files) with a ~15 MB idle-RAM event-driven daemon, a live web control panel, automated health monitoring, and one-click non-destructive restores.

![CloneDrive Dashboard](docs/screenshot-dashboard.png)

---

## Why CloneDrive?

Traditional cloud desktop clients struggle on developer machines:
- **No smart folder exclusions:** Indexing `node_modules`, `vendor`, `Pods`, `.dart_tool`, and `build` across dozens of projects causes high CPU, ballooning RAM, and sync deadlocks.
- **iCloud conflicts:** Syncing macOS `Documents` or `Desktop` folders containing iCloud-evicted (`SF_DATALESS`) files causes endless checksum read timeouts.
- **Zero restore confidence:** Most backup setups never verify whether cloud backups are intact or actually restorable.
- **Single-machine silos:** Backing up local folders, external USB drives, LAN NAS/PCs, remote Linux servers, and MySQL databases usually requires five different tools.

CloneDrive unifies all of them behind one clean local dashboard.

---

## Key Features

- **Multi-Source Backup Engine**
  - **Local macOS Folders (`local`):** Real-time change detection via macOS native FSEvents (`fswatch`) with configurable debounce batching (default 15s quiet window / 90s max wait). Uploads *only* changed files via `rclone copy --files-from-raw --no-traverse` in seconds without re-scanning your entire cloud tree.
  - **External Drives (`volume`):** Gracefully handles unplugged USB/Thunderbolt drives under `/Volumes` with zero false errors and automatic resume on reconnect.
  - **LAN Computers & NAS (`smb`):** Built-in local network discovery (Bonjour/mDNS `_smb._tcp`, `_sftp-ssh._tcp`, `_ssh._tcp` + fast numeric ARP scan). Connects via rclone's native SMB backend and streams directly to cloud storage.
  - **Remote Servers (`sftp`):** Connects over SSH (password or key file), browses remote directories visually, and runs periodic backups.
- **Context-Aware Smart Exclusions (`dev` preset)**
  - Never blindly skips `vendor/`, `node_modules/`, `Pods/`, or `build/`.
  - Inspects the parent directory for a regeneration manifest (`composer.json`, `package.json`, `Podfile`, `pubspec.yaml`, `build.gradle`, `*.xcodeproj`, `CMakeLists.txt`, etc.).
  - Regenerable dependencies are excluded; **manually vendored libraries without a manifest are automatically backed up**.
  - Detects macOS `SF_DATALESS` (iCloud cloud-only) placeholders and safely skips them.
- **Live Transfer Tracking & Controls**
  - Streams live `rclone --stats 2s` transfer progress bars directly into the dashboard table.
  - Per-source **Sync Now**, **Pause/Resume**, and **Remove** controls, plus a global **Pause/Resume** emergency stop that cleanly terminates in-flight uploads.
- **Cloud Retention Guardrails**
  - Optional per-source `retention_days` (minimum 7 days) + `retention_glob` (e.g., `*.tar`, `mysql-*.tar.gz`).
  - Only prunes top-level files (`--max-depth 1`) matching the exact pattern and aligns uploads with `--max-age` so pruned archives are never re-uploaded.
- **Automated MySQL / MariaDB Backup & Verification**
  - Nightly per-database `mysqldump` (`--single-transaction --routines --triggers --events --hex-blob --default-character-set=utf8mb4`).
  - Verifies every `.sql` file ends with `-- Dump completed` and checks archive integrity via `gzip -t` and `tar -tzf` before atomic placement.
  - Automatically triggers a catch-up backup if the Mac was asleep during the scheduled window.
- **Health Monitoring, Webhook Alerts & Weekly Restore Tests**
  - Sends push alerts via HTTP webhooks (e.g., Home Assistant → iPhone/Android) + native macOS Notification Center, with 12-hour re-alert throttling and automatic recovery notifications.
  - Emits an hourly dead-man's-switch heartbeat signal.
  - Suppresses cloud alerts while the Mac is offline or asleep.
  - Monitors cloud OAuth status and storage quota (warns at ≥90%).
  - Runs an **automated weekly restore test** that downloads the latest MySQL archive to verify every `.sql` dump and runs a byte-for-byte `rclone check --download` on 20 sampled workspace files.
- **Non-Destructive Restore Center**
  - Browse any cloud backup source from the web UI.
  - **File/Folder Restore:** Always downloads to a timestamped staging path (`~/Backups/Restored/<timestamp>/<name>`) with a **Reveal in Finder** button — never overwrites local files.
  - **Safe Database Import:** Lists databases inside any restored `mysql-*.tar.gz` and streams the chosen database into a **brand-new database name** (`<db>_restored_YYYYMMDD_HHMM`) while stripping `CREATE DATABASE` / `USE` statements.

---

## Architecture

```mermaid
flowchart LR
    subgraph Mac["macOS Host"]
        FS["fswatch (FSEvents)"] --> Daemon["clonedrive_daemon.py<br/>(Python 3 LaunchAgent)"]
        Cron["mysql-backup.sh<br/>(Nightly LaunchAgent)"] --> Daemon
        Daemon --> Health["drive_health.py<br/>(Alerts, Quota, Restore Test)"]
        Daemon --> Restore["drive_restore.py<br/>(Safe Staging & DB Import)"]
        Daemon <-->|"127.0.0.1:18765<br/>X-Drive-Token"| API["web/api.php"]
        API <--> UI["web/index.php<br/>(Zero-build Web UI)"]
    end

    LAN["LAN PC / NAS / Server<br/>(SMB & SFTP)"] --> Daemon
    USB["External Drives<br/>(/Volumes/...)"] --> Daemon
    Daemon -->|"rclone copy / check / delete"| Cloud["Google Drive<br/>(or any rclone remote)"]
    Health -->|"Webhook POST"| HA["Home Assistant / Webhook<br/>(Mobile Push)"]
```

---

## Requirements

- **macOS 13+** (Apple Silicon or Intel)
- **[Homebrew](https://brew.sh/)**
- `rclone`, `fswatch`, `python3`, and `php` (8.0+)

```bash
brew install rclone fswatch php
```

---

## Quick Start

### 1. Clone and Run the Installer

```bash
git clone https://github.com/aykan4/CloneDrive.git
cd CloneDrive
chmod +x install.sh
./install.sh
```

The installer:
- Copies `config.example.json` → `~/.config/clonedrive/config.json` (never overwrites existing config)
- Copies `exclude.example.txt` → `~/.config/clonedrive/exclude.txt`
- Installs and starts the macOS `com.clonedrive.daemon` LaunchAgent

### 2. Connect Your Cloud Remote in `rclone`

```bash
rclone config create gdrive drive scope=drive
```

> **Strongly Recommended for Google Drive:** Create your own free Google Cloud OAuth **Desktop app** `client_id` and `client_secret` (with Google Drive API enabled) and add them to your `gdrive` remote via `rclone config`. Using rclone's shared default Client ID is heavily rate-limited by Google (up to 40x slower). See [rclone's guide](https://rclone.org/drive/#making-your-own-client-id).

### 3. Open the Web Dashboard

**Option A — Built-in PHP server (no Apache/XAMPP required):**
```bash
CLONEDRIVE_CONFIG="$HOME/.config/clonedrive/config.json" php -S 127.0.0.1:8080 -t web
```
Open **http://127.0.0.1:8080/** in your browser.

**Option B — Apache / XAMPP / Nginx:**
Point a virtual host or alias to `web/` (or symlink `web/` into your web root). `web/data/.htaccess` blocks direct web access to runtime state and tokens.

---

## Optional Integrations

### Nightly MySQL / MariaDB Backups

1. Edit the `"mysql"` block in `~/.config/clonedrive/config.json`:
   ```json
   "mysql": {
     "enabled": true,
     "bin_dir": "/opt/homebrew/bin",
     "socket": "",
     "user": "root",
     "backup_dir": "~/Backups/mysql",
     "keep_days": 30
   }
   ```
   *(For XAMPP users, set `"bin_dir": "/Applications/XAMPP/xamppfiles/bin"` and `"socket": "/Applications/XAMPP/xamppfiles/var/mysql/mysql.sock"`.)*
2. Add a backup source in the CloneDrive UI pointing `~/Backups/mysql` → `gdrive:Database-Backups/mysql` (periodic 60m, retention 30 days, pattern `mysql-*.tar.gz`, ID `mysql`).
3. Enable the nightly LaunchAgent:
   ```bash
   cp ~/.config/clonedrive/com.clonedrive.mysql-backup.plist ~/Library/LaunchAgents/
   launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.clonedrive.mysql-backup.plist
   ```

### Mobile Push Alerts (Home Assistant / Webhook)

Copy `alerts.example.json` to `~/.config/clonedrive/alerts.json` with `0600` permissions:

```bash
cp alerts.example.json ~/.config/clonedrive/alerts.json
chmod 600 ~/.config/clonedrive/alerts.json
```

CloneDrive sends JSON POST payloads to each URL in `webhook_urls`:
```json
{
  "type": "alert | test | heartbeat",
  "title": "Warning: Backup failure: Local Projects",
  "message": "..."
}
```
Click **Send test notification** in the Health & Safety panel to verify delivery.

---

## Security Model

- **Loopback-only API:** The Python control API binds strictly to `127.0.0.1` and authenticates every request against a per-startup random 48-character hex token (`X-Drive-Token`).
- **Localhost-only Web Proxy:** `web/api.php` rejects non-loopback `REMOTE_ADDR` requests on all control, browse, discovery, and restore endpoints.
- **No Plaintext Credentials in Repo or Dashboard:** OAuth tokens and SMB/SFTP passwords are stored exclusively by `rclone` inside `~/.config/rclone/rclone.conf` (`0600`, password-obscured).
- **Non-Destructive by Default:** Uses `rclone copy` (never `rclone sync`), so accidental local deletions never wipe cloud backups. Restores always write to a new timestamped directory or new database name.
- **No Direct Data Exposure:** `web/data/.htaccess` denies direct HTTP access to `.token`, `status.json`, `sources.json`, and `history.jsonl`.

---

## Managing the Daemon

```bash
# View live daemon logs
tail -f ~/.config/clonedrive/daemon.log

# Restart daemon
launchctl kickstart -k "gui/$(id -u)/com.clonedrive.daemon"

# Stop daemon
launchctl bootout "gui/$(id -u)" ~/Library/LaunchAgents/com.clonedrive.daemon.plist

# Start daemon
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.clonedrive.daemon.plist
```

---

## License

[MIT](LICENSE)
