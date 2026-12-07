<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>CloneDrive — Cloud Backup Center</title>
  <style>
    :root {
      --bg: #0b0d12;
      --surface: #131720;
      --surface-2: #1a202c;
      --border: #242c3d;
      --text: #eef2f8;
      --muted: #8b95a9;
      --accent: #3b82f6;
      --accent-bg: rgba(59, 130, 246, 0.14);
      --green: #22c55e;
      --green-bg: rgba(34, 197, 94, 0.12);
      --blue: #38bdf8;
      --blue-bg: rgba(56, 189, 248, 0.12);
      --amber: #f59e0b;
      --amber-bg: rgba(245, 158, 11, 0.12);
      --red: #ef4444;
      --red-bg: rgba(239, 68, 68, 0.12);
      --purple: #a78bfa;
      --purple-bg: rgba(167, 139, 250, 0.14);
      --radius: 12px;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
    }

    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: var(--sans);
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }

    .container { max-width: 1260px; margin: 0 auto; padding: 24px 20px 56px; }

    header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 22px;
    }

    .title-wrap { display: flex; align-items: center; gap: 14px; }

    .logo {
      width: 44px;
      height: 44px;
      border-radius: 12px;
      background: linear-gradient(135deg, #2563eb, #0ea5e9);
      display: grid;
      place-items: center;
      font-size: 21px;
      box-shadow: 0 6px 22px rgba(37, 99, 235, 0.28);
    }

    h1 { margin: 0; font-size: 20px; font-weight: 650; letter-spacing: -0.02em; }
    .subtitle { font-size: 12.5px; color: var(--muted); }
    .header-actions { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }

    .pill {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 550;
      border: 1px solid var(--border);
      background: var(--surface);
    }

    .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
    .dot.online { background: var(--green); box-shadow: 0 0 8px var(--green); }
    .dot.uploading { background: var(--blue); box-shadow: 0 0 8px var(--blue); animation: pulse 1s infinite; }
    .dot.pending { background: var(--amber); box-shadow: 0 0 8px var(--amber); animation: pulse 1.2s infinite; }
    .dot.paused { background: var(--amber); }
    .dot.offline { background: var(--red); }

    @keyframes pulse {
      0%, 100% { opacity: 1; transform: scale(1); }
      50% { opacity: 0.45; transform: scale(0.85); }
    }

    .btn {
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      padding: 7px 13px;
      border-radius: 9px;
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
      text-decoration: none;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: background 0.15s, border-color 0.15s;
    }
    .btn:hover { background: var(--surface-2); border-color: #364157; }
    .btn.primary { background: #2563eb; border-color: #3b82f6; color: #fff; font-weight: 600; }
    .btn.primary:hover { background: #1d4ed8; }
    .btn.active { border-color: var(--accent); background: var(--accent-bg); color: #93c5fd; }
    .btn.danger { border-color: rgba(239, 68, 68, 0.45); background: var(--red-bg); color: #fca5a5; }
    .btn.danger:hover { background: rgba(239, 68, 68, 0.22); border-color: var(--red); }
    .btn.success { border-color: rgba(34, 197, 94, 0.45); background: var(--green-bg); color: #86efac; }
    .btn.success:hover { background: rgba(34, 197, 94, 0.22); border-color: var(--green); }
    .btn.sm { padding: 5px 10px; font-size: 12px; border-radius: 7px; }
    .btn:disabled { opacity: 0.5; cursor: wait; }

    .live-banner {
      display: none;
      margin-bottom: 18px;
      padding: 12px 16px;
      border-radius: var(--radius);
      border: 1px solid rgba(56, 189, 248, 0.35);
      background: rgba(56, 189, 248, 0.08);
      font-size: 13px;
    }
    .live-banner.show { display: block; }
    .live-banner.pending {
      border-color: rgba(245, 158, 11, 0.35);
      background: rgba(245, 158, 11, 0.08);
    }
    .live-banner strong { display: block; margin-bottom: 4px; }
    .live-files { font-family: var(--mono); font-size: 12px; color: var(--muted); word-break: break-all; }

    .cards {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 14px;
      margin-bottom: 24px;
    }

    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 16px 18px;
    }

    .card-label {
      font-size: 11.5px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--muted);
      margin-bottom: 8px;
    }

    .card-value { font-size: 23px; font-weight: 700; letter-spacing: -0.02em; }
    .card-sub { margin-top: 4px; font-size: 12.5px; color: var(--muted); }

    .section-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin: 26px 0 12px;
    }
    .section-head h2 { margin: 0; font-size: 16px; font-weight: 650; letter-spacing: -0.01em; }

    .sources-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
      gap: 14px;
      margin-bottom: 26px;
    }

    .source-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 15px 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .source-card.disabled { opacity: 0.62; }
    .source-card.syncing { border-color: rgba(56, 189, 248, 0.55); box-shadow: 0 0 0 1px rgba(56, 189, 248, 0.2); }

    .source-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
    .source-title { font-size: 14.5px; font-weight: 650; display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }

    .type-chip {
      font-size: 11px;
      font-weight: 600;
      padding: 2px 7px;
      border-radius: 6px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: var(--muted);
    }
    .type-chip.local { color: #93c5fd; background: var(--accent-bg); border-color: rgba(59, 130, 246, 0.3); }
    .type-chip.volume { color: #fcd34d; background: var(--amber-bg); border-color: rgba(245, 158, 11, 0.3); }
    .type-chip.smb { color: #c4b5fd; background: var(--purple-bg); border-color: rgba(167, 139, 250, 0.3); }
    .type-chip.sftp { color: #86efac; background: var(--green-bg); border-color: rgba(34, 197, 94, 0.3); }

    .source-paths {
      font-family: var(--mono);
      font-size: 11.8px;
      color: var(--muted);
      background: var(--bg);
      border: 1px solid rgba(36, 44, 61, 0.7);
      border-radius: 8px;
      padding: 8px 10px;
      word-break: break-all;
    }
    .source-paths .arrow { color: var(--blue); margin: 2px 0; display: block; }

    .source-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; color: var(--muted); }
    .source-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: auto; padding-top: 4px; }

    .panel { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; }
    .toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 14px 16px;
      border-bottom: 1px solid var(--border);
    }
    .toolbar-left { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; flex: 1; }

    input[type="search"], input[type="text"], input[type="password"], input[type="number"], select {
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 11px;
      font-size: 13px;
      outline: none;
      font-family: inherit;
    }
    input[type="search"] { min-width: 200px; flex: 1; max-width: 340px; }
    input:focus, select:focus { border-color: var(--accent); }

    .seg { display: inline-flex; background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 2px; }
    .seg button {
      background: transparent;
      color: var(--muted);
      border: none;
      padding: 6px 10px;
      font-size: 12.5px;
      border-radius: 6px;
      cursor: pointer;
      font-weight: 500;
    }
    .seg button.active { background: var(--surface-2); color: var(--text); }

    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    thead th {
      text-align: left;
      padding: 11px 16px;
      font-size: 11.5px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--muted);
      border-bottom: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.015);
      white-space: nowrap;
    }
    tbody td { padding: 11px 16px; border-bottom: 1px solid rgba(36, 44, 61, 0.65); vertical-align: middle; }
    tbody tr:last-child td { border-bottom: none; }
    tbody tr:hover { background: rgba(255, 255, 255, 0.02); }

    .col-time { white-space: nowrap; color: var(--muted); font-variant-numeric: tabular-nums; }
    .col-time .exact { display: block; font-size: 11.5px; opacity: 0.75; }

    .proj-tag {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 6px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      font-size: 12px;
      font-weight: 550;
      white-space: nowrap;
    }

    .path-cell { font-family: var(--mono); font-size: 12.5px; word-break: break-all; color: #dbe4f3; }
    .err-msg { display: block; margin-top: 3px; font-size: 11.5px; color: #fca5a5; }
    .note-msg { display: block; margin-top: 3px; font-size: 11.5px; color: var(--muted); }
    .col-size { white-space: nowrap; font-family: var(--mono); font-size: 12.5px; color: var(--muted); text-align: right; }

    .badge {
      display: inline-flex;
      align-items: center;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 600;
      white-space: nowrap;
    }
    .badge.new { background: var(--green-bg); color: var(--green); }
    .badge.updated { background: var(--blue-bg); color: var(--blue); }
    .badge.error { background: var(--red-bg); color: var(--red); }
    .badge.warn { background: var(--amber-bg); color: var(--amber); }
    .badge.deleted { background: rgba(139, 149, 169, 0.16); color: var(--muted); }

    .act-cell { display: inline-flex; align-items: center; gap: 8px; }
    .upload-done { width: 16px; height: 16px; color: var(--green); flex: none; }
    .upload-spin {
      width: 14px; height: 14px; flex: none;
      border: 2px solid var(--blue-bg); border-top-color: var(--blue);
      border-radius: 50%; animation: spin 0.8s linear infinite;
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    @media (prefers-reduced-motion: reduce) { .upload-spin { animation-duration: 2.4s; } }
    tr.live-row td { background: rgba(56, 189, 248, 0.05); }
    .progress { display: block; height: 3px; margin-top: 6px; border-radius: 2px; background: var(--blue-bg); overflow: hidden; }
    .progress > span { display: block; height: 100%; background: var(--blue); transition: width 0.6s ease; }

    .empty { padding: 44px 20px; text-align: center; color: var(--muted); }

    details {
      margin-top: 18px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 12px 16px;
      font-size: 13px;
    }
    summary { cursor: pointer; font-weight: 550; color: var(--muted); }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
    .chip {
      font-family: var(--mono);
      font-size: 12px;
      padding: 3px 8px;
      border-radius: 6px;
      background: var(--bg);
      border: 1px solid var(--border);
      color: var(--muted);
    }
    .footer-meta { margin-top: 12px; font-size: 12px; color: var(--muted); display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }

    /* Modal */
    .modal-backdrop {
      display: none;
      position: fixed;
      inset: 0;
      background: rgba(0, 0, 0, 0.72);
      backdrop-filter: blur(4px);
      z-index: 50;
      align-items: center;
      justify-content: center;
      padding: 18px;
    }
    .modal-backdrop.open { display: flex; }

    .modal {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      width: 100%;
      max-width: 760px;
      max-height: 90vh;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.6);
    }

    .modal-header { padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; }
    .modal-header h3 { margin: 0; font-size: 17px; }

    .modal-tabs {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 6px;
      padding: 12px 20px;
      background: rgba(0, 0, 0, 0.2);
      border-bottom: 1px solid var(--border);
    }
    .modal-tabs button {
      background: var(--surface);
      color: var(--muted);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 9px 8px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
    }
    .modal-tabs button.active { background: var(--accent-bg); border-color: var(--accent); color: #93c5fd; }

    .modal-body { padding: 18px 20px; overflow-y: auto; display: flex; flex-direction: column; gap: 14px; }
    .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
    .field { display: flex; flex-direction: column; gap: 5px; }
    .field label { font-size: 12px; color: var(--muted); font-weight: 550; }
    .field input, .field select { width: 100%; }

    .browser-box { background: var(--bg); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
    .browser-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 8px 12px;
      border-bottom: 1px solid var(--border);
      font-family: var(--mono);
      font-size: 12px;
      color: var(--muted);
    }
    .browser-list { max-height: 210px; overflow-y: auto; }
    .browser-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 8px 12px;
      border-bottom: 1px solid rgba(36, 44, 61, 0.5);
      cursor: pointer;
      font-size: 13px;
    }
    .browser-item:last-child { border-bottom: none; }
    .browser-item:hover { background: var(--surface-2); }
    .browser-item .name { display: flex; align-items: center; gap: 8px; }

    .info-box {
      padding: 10px 12px;
      border-radius: 9px;
      font-size: 12.5px;
      border: 1px solid rgba(245, 158, 11, 0.35);
      background: var(--amber-bg);
      color: #fde68a;
    }
    .info-box.ok { border-color: rgba(34, 197, 94, 0.35); background: var(--green-bg); color: #bbf7d0; }
    .info-box.err { border-color: rgba(239, 68, 68, 0.35); background: var(--red-bg); color: #fecaca; }

    .discovered-list { display: flex; flex-wrap: wrap; gap: 8px; }
    .host-pill {
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 6px 10px;
      font-size: 12.5px;
      cursor: pointer;
      color: var(--text);
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .host-pill:hover { border-color: var(--accent); background: var(--accent-bg); }

    .modal-footer {
      padding: 14px 20px;
      border-top: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      background: rgba(0, 0, 0, 0.15);
    }

    .toast {
      position: fixed;
      bottom: 20px;
      right: 20px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 10px 16px;
      border-radius: 10px;
      font-size: 13px;
      box-shadow: 0 12px 30px rgba(0, 0, 0, 0.45);
      z-index: 90;
      display: none;
    }
    .toast.show { display: block; }
  </style>
  <link rel="stylesheet" href="assets/health-restore.css">
</head>
<body>
  <div class="container">
    <header>
      <div class="title-wrap">
        <div class="logo" aria-hidden="true">☁️</div>
        <div>
          <h1>CloneDrive</h1>
          <div class="subtitle">Local Mac Folders + External Drives + LAN Computers (SMB &amp; SFTP) → Cloud</div>
        </div>
      </div>

      <div class="header-actions">
        <div class="pill" id="statusPill">
          <span class="dot" id="statusDot"></span>
          <span id="statusText">Checking...</span>
        </div>
        <button class="btn primary" id="openAddModalBtn" type="button">+ Add Source</button>
        <button class="btn danger" id="toggleWatcherBtn" type="button">⏸ Pause</button>
        <button class="btn active" id="autoRefreshBtn" type="button">Live: On (5s)</button>
        <button class="btn" id="refreshBtn" type="button">Refresh</button>
        <button class="btn" id="openRestoreBtn" type="button">⟲ Restore</button>
        <a class="btn" href="https://drive.google.com/drive/my-drive" target="_blank" rel="noopener">Drive ↗</a>
      </div>
    </header>

    <div class="live-banner" id="liveBanner">
      <strong id="liveBannerTitle"></strong>
      <div class="live-files" id="liveBannerFiles"></div>
    </div>

    <section class="cards">
      <div class="card">
        <div class="card-label">Uploaded Today</div>
        <div class="card-value" id="todayCount">—</div>
        <div class="card-sub" id="todayBytes">—</div>
      </div>
      <div class="card">
        <div class="card-label">Backup Sources</div>
        <div class="card-value" id="sourceCount">—</div>
        <div class="card-sub" id="sourceSub">—</div>
      </div>
      <div class="card">
        <div class="card-label">Real-Time Queue</div>
        <div class="card-value" id="queueCount">—</div>
        <div class="card-sub" id="queueSub">—</div>
      </div>
      <div class="card">
        <div class="card-label">Daily Scheduled Job</div>
        <div class="card-value" id="dailyStatus">—</div>
        <div class="card-sub" id="dailySub">—</div>
      </div>
    </section>

    <div class="section-head">
      <h2>Health &amp; Safety</h2>
      <span class="subtitle" id="healthSummary">—</span>
    </div>
    <section class="health-panel" id="healthPanel">
      <div class="health-alerts" id="healthAlerts"></div>
      <div class="health-grid">
        <div class="card health-item">
          <div class="card-label">Webhook Alerts</div>
          <div class="health-value" id="hNotify">—</div>
          <div class="card-sub" id="hNotifySub">Home Assistant / HTTP webhook</div>
          <button class="btn sm" id="hTestNotifyBtn" type="button">Send test notification</button>
        </div>
        <div class="card health-item">
          <div class="card-label">Cloud Storage</div>
          <div class="health-value" id="hQuota">—</div>
          <span class="quota-bar"><span id="hQuotaBar"></span></span>
          <div class="card-sub" id="hQuotaSub">—</div>
        </div>
        <div class="card health-item">
          <div class="card-label">Latest DB Backup</div>
          <div class="health-value" id="hDb">—</div>
          <div class="card-sub" id="hDbSub">Nightly at 23:00</div>
        </div>
        <div class="card health-item">
          <div class="card-label">Restore Verification</div>
          <div class="health-value" id="hTest">—</div>
          <div class="card-sub" id="hTestSub">Automated weekly test</div>
          <button class="btn sm" id="hRestoreTestBtn" type="button">Run test now</button>
        </div>
      </div>
    </section>

    <div class="section-head">
      <h2>Backup Sources</h2>
      <button class="btn sm" id="openAddModalBtn2" type="button">+ Add Folder / Drive / Network</button>
    </div>
    <section class="sources-grid" id="sourcesGrid"></section>

    <div class="section-head">
      <h2>Recent Cloud Transfers</h2>
      <span class="subtitle" id="historyTotalLabel">—</span>
    </div>
    <section class="panel">
      <div class="toolbar">
        <div class="toolbar-left">
          <input type="search" id="searchInput" placeholder="Search file path or project...">
          <select id="sourceSelect">
            <option value="">All Sources</option>
          </select>
          <select id="projectSelect">
            <option value="">All Projects</option>
          </select>
        </div>
        <div class="seg" id="actionFilter">
          <button type="button" data-action="" class="active">All</button>
          <button type="button" data-action="new">New</button>
          <button type="button" data-action="updated">Updated</button>
          <button type="button" data-action="deleted">Deleted</button>
          <button type="button" data-action="error">Error</button>
        </div>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Time</th>
              <th>Source / Project</th>
              <th>File Path</th>
              <th style="text-align:right">Size</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody id="historyBody">
            <tr><td colspan="5" class="empty">Loading...</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <details>
      <summary>Excluded directories (Dev preset) &amp; daemon diagnostics</summary>
      <div class="chips" id="excludeChips"></div>
      <div class="footer-meta">
        <span id="metaHeartbeat">Last heartbeat: —</span>
        <span id="metaStarted">Daemon started: —</span>
      </div>
    </details>
  </div>

  <!-- Safe Cloud Restore Modal -->
  <div class="modal-backdrop" id="restoreModal">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="restoreTitle">
      <div class="modal-header">
        <h3 id="restoreTitle">Restore from Cloud</h3>
        <button class="btn sm" id="closeRestoreBtn" type="button">✕ Close</button>
      </div>
      <div class="modal-body">
        <p class="restore-note">Selected files/folders are downloaded to <code>~/Backups/Restored/</code> — existing local files are never overwritten. Database archives import into a new database name (<code>_restored_</code>).</p>
        <div class="restore-bar">
          <select id="restoreSource"></select>
          <button class="btn sm" id="restoreUpBtn" type="button">↑ Up</button>
          <span class="restore-path" id="restorePath"></span>
        </div>
        <div class="restore-list" id="restoreList"></div>
        <h4 class="restore-sub">Restore Jobs</h4>
        <div class="restore-jobs" id="restoreJobs"></div>
      </div>
    </div>
  </div>

  <!-- Add Backup Source Modal -->
  <div class="modal-backdrop" id="addModal">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
      <div class="modal-header">
        <h3 id="modalTitle">Add Backup Source</h3>
        <button class="btn sm" id="closeModalBtn" type="button">✕ Close</button>
      </div>

      <div class="modal-tabs" id="modalTabs">
        <button type="button" data-tab="local" class="active">💻 This Mac</button>
        <button type="button" data-tab="volume">💾 External Drive</button>
        <button type="button" data-tab="smb">🖥️ Network (SMB/NAS)</button>
        <button type="button" data-tab="sftp">🐧 Server (SFTP)</button>
      </div>

      <div class="modal-body">
        <div id="networkDiscoverSection" style="display:none">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;">
            <span style="font-size:12.5px;color:var(--muted)" id="discoverLabel">Discovered hosts &amp; saved remotes:</span>
            <button class="btn sm" id="scanNetworkBtn" type="button">🔍 Scan Network / Drives</button>
          </div>
          <div class="discovered-list" id="discoveredList"></div>
        </div>

        <div id="remoteConnectBox" style="display:none;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px;">
          <div style="font-size:13px;font-weight:600;margin-bottom:10px;" id="remoteFormTitle">New Network Connection</div>
          <div class="form-grid">
            <div class="field">
              <label>Connection Name</label>
              <input type="text" id="remName" placeholder="e.g. home_nas or office_pc">
            </div>
            <div class="field">
              <label>Host or IP Address</label>
              <input type="text" id="remHost" placeholder="192.168.1.50 or server.local">
            </div>
            <div class="field">
              <label>Username</label>
              <input type="text" id="remUser" placeholder="username">
            </div>
            <div class="field">
              <label>Password <span style="opacity:.65">(obscured by rclone)</span></label>
              <input type="password" id="remPass" placeholder="••••••••">
            </div>
            <div class="field">
              <label>Port (optional)</label>
              <input type="text" id="remPort" placeholder="SMB: 445 / SFTP: 22">
            </div>
            <div class="field" id="remExtraField">
              <label id="remExtraLabel">Domain (optional)</label>
              <input type="text" id="remExtra" placeholder="WORKGROUP">
            </div>
          </div>
          <div style="margin-top:10px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <button class="btn primary sm" id="connectRemoteBtn" type="button">Connect &amp; Browse Folders</button>
            <span style="font-size:12px;color:var(--muted)" id="remoteConnectMsg"></span>
          </div>
        </div>

        <div id="browserSection">
          <div class="browser-box">
            <div class="browser-bar">
              <span id="browserCurrentPath">Quick Locations</span>
              <div style="display:flex;gap:6px;">
                <button class="btn sm" id="browserUpBtn" type="button">⬆ Up</button>
                <button class="btn primary sm" id="browserSelectCurrentBtn" type="button">✓ Select This Folder</button>
              </div>
            </div>
            <div class="browser-list" id="browserList">
              <div class="empty" style="padding:20px">Loading...</div>
            </div>
          </div>
        </div>

        <div id="modalWarning" class="info-box" style="display:none"></div>

        <div class="form-grid">
          <div class="field">
            <label>Display Name</label>
            <input type="text" id="srcName" placeholder="e.g. Downloads or NAS Backups">
          </div>
          <div class="field">
            <label>Source Path</label>
            <input type="text" id="srcPath" placeholder="/Users/... or net_nas:Backups">
          </div>
          <div class="field">
            <label>Cloud Destination</label>
            <input type="text" id="srcDest" placeholder="gdrive:CloneDrive/FolderName">
          </div>
          <div class="field">
            <label>Sync Mode</label>
            <select id="srcMode">
              <option value="realtime">⚡ Real-Time (~15s debounce)</option>
              <option value="periodic_15">⏱ Every 15 minutes</option>
              <option value="periodic_30">⏱ Every 30 minutes</option>
              <option value="periodic_60">⏱ Every hour</option>
              <option value="periodic_360">⏱ Every 6 hours</option>
              <option value="periodic_1440">⏱ Once a day</option>
            </select>
          </div>
          <div class="field">
            <label>Exclusion Filter</label>
            <select id="srcFilter">
              <option value="normal">Standard (OS junk files only)</option>
              <option value="dev">Developer Workspace (smart node_modules/vendor/build)</option>
            </select>
          </div>
          <div class="field">
            <label>Cloud Retention Days (0 = keep forever, min 7)</label>
            <input type="number" id="srcRetention" min="0" value="0" placeholder="0">
          </div>
          <div class="field">
            <label>Retention File Pattern (if retention &gt; 0)</label>
            <input type="text" id="srcRetentionGlob" placeholder="e.g. *.tar or mysql-*.tar.gz">
          </div>
          <div class="field" style="justify-content:flex-end;">
            <label style="display:flex;align-items:center;gap:8px;cursor:pointer;color:var(--text);padding-bottom:8px;">
              <input type="checkbox" id="srcSyncNow" checked style="width:auto;">
              Start initial sync immediately after saving
            </label>
          </div>
        </div>
      </div>

      <div class="modal-footer">
        <span style="font-size:12px;color:var(--muted)" id="modalStatusMsg"></span>
        <div style="display:flex;gap:8px;">
          <button class="btn" id="cancelModalBtn" type="button">Cancel</button>
          <button class="btn primary" id="saveSourceBtn" type="button">Add Source</button>
        </div>
      </div>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    const state = {
      autoRefresh: true,
      paused: false,
      cloudRemote: 'gdrive',
      action: '',
      project: '',
      sourceId: '',
      q: '',
      timer: null,
      tab: 'local',
      browsePath: '',
      browseParent: '',
      browseRemote: '',
      browseRemoteParent: '',
      discovered: null,
    };

    const els = {
      statusDot: document.getElementById('statusDot'),
      statusText: document.getElementById('statusText'),
      toggleWatcherBtn: document.getElementById('toggleWatcherBtn'),
      autoRefreshBtn: document.getElementById('autoRefreshBtn'),
      refreshBtn: document.getElementById('refreshBtn'),
      liveBanner: document.getElementById('liveBanner'),
      liveBannerTitle: document.getElementById('liveBannerTitle'),
      liveBannerFiles: document.getElementById('liveBannerFiles'),
      todayCount: document.getElementById('todayCount'),
      todayBytes: document.getElementById('todayBytes'),
      sourceCount: document.getElementById('sourceCount'),
      sourceSub: document.getElementById('sourceSub'),
      queueCount: document.getElementById('queueCount'),
      queueSub: document.getElementById('queueSub'),
      dailyStatus: document.getElementById('dailyStatus'),
      dailySub: document.getElementById('dailySub'),
      sourcesGrid: document.getElementById('sourcesGrid'),
      historyTotalLabel: document.getElementById('historyTotalLabel'),
      searchInput: document.getElementById('searchInput'),
      sourceSelect: document.getElementById('sourceSelect'),
      projectSelect: document.getElementById('projectSelect'),
      actionFilter: document.getElementById('actionFilter'),
      historyBody: document.getElementById('historyBody'),
      excludeChips: document.getElementById('excludeChips'),
      metaHeartbeat: document.getElementById('metaHeartbeat'),
      metaStarted: document.getElementById('metaStarted'),
      addModal: document.getElementById('addModal'),
      modalTabs: document.getElementById('modalTabs'),
      networkDiscoverSection: document.getElementById('networkDiscoverSection'),
      discoverLabel: document.getElementById('discoverLabel'),
      scanNetworkBtn: document.getElementById('scanNetworkBtn'),
      discoveredList: document.getElementById('discoveredList'),
      remoteConnectBox: document.getElementById('remoteConnectBox'),
      remoteFormTitle: document.getElementById('remoteFormTitle'),
      remName: document.getElementById('remName'),
      remHost: document.getElementById('remHost'),
      remUser: document.getElementById('remUser'),
      remPass: document.getElementById('remPass'),
      remPort: document.getElementById('remPort'),
      remExtraLabel: document.getElementById('remExtraLabel'),
      remExtra: document.getElementById('remExtra'),
      connectRemoteBtn: document.getElementById('connectRemoteBtn'),
      remoteConnectMsg: document.getElementById('remoteConnectMsg'),
      browserSection: document.getElementById('browserSection'),
      browserCurrentPath: document.getElementById('browserCurrentPath'),
      browserUpBtn: document.getElementById('browserUpBtn'),
      browserSelectCurrentBtn: document.getElementById('browserSelectCurrentBtn'),
      browserList: document.getElementById('browserList'),
      modalWarning: document.getElementById('modalWarning'),
      srcName: document.getElementById('srcName'),
      srcPath: document.getElementById('srcPath'),
      srcDest: document.getElementById('srcDest'),
      srcMode: document.getElementById('srcMode'),
      srcFilter: document.getElementById('srcFilter'),
      srcRetention: document.getElementById('srcRetention'),
      srcRetentionGlob: document.getElementById('srcRetentionGlob'),
      srcSyncNow: document.getElementById('srcSyncNow'),
      modalStatusMsg: document.getElementById('modalStatusMsg'),
      saveSourceBtn: document.getElementById('saveSourceBtn'),
      toast: document.getElementById('toast'),
    };

    function showToast(msg) {
      els.toast.textContent = msg;
      els.toast.classList.add('show');
      setTimeout(() => els.toast.classList.remove('show'), 3200);
    }

    function fmtBytes(b) {
      if (!b || b <= 0) return '0 B';
      const units = ['B', 'KB', 'MB', 'GB', 'TB'];
      let i = 0, val = b;
      while (val >= 1024 && i < units.length - 1) { val /= 1024; i++; }
      return (val >= 100 || i === 0 ? val.toFixed(0) : val.toFixed(1)) + ' ' + units[i];
    }

    function fmtRel(epoch, nowSec) {
      if (!epoch) return '—';
      const diff = Math.max(0, nowSec - epoch);
      if (diff < 10) return 'just now';
      if (diff < 60) return diff + 's ago';
      if (diff < 3600) return Math.floor(diff / 60) + 'm ago';
      if (diff < 86400) return Math.floor(diff / 3600) + 'h ago';
      return Math.floor(diff / 86400) + 'd ago';
    }

    function fmtDateTime(iso) {
      if (!iso) return '—';
      const d = new Date(iso);
      if (isNaN(d.getTime())) return iso;
      return d.toLocaleString();
    }

    function fmtDuration(ms) {
      if (!ms) return '';
      const sec = Math.round(ms / 1000);
      if (sec < 60) return sec + 's';
      return Math.floor(sec / 60) + 'm ' + (sec % 60) + 's';
    }

    function typeLabel(t) {
      if (t === 'volume') return '💾 USB Drive';
      if (t === 'smb') return '🖥️ SMB';
      if (t === 'sftp') return '🐧 SFTP';
      return '💻 Local';
    }

    function modeLabel(s) {
      if (s.mode === 'realtime') return '⚡ Real-time (15s)';
      const m = s.interval_min || 30;
      if (m >= 1440) return '⏱ Daily';
      if (m >= 60) return '⏱ Every ' + Math.round(m / 60) + 'h';
      return '⏱ Every ' + m + 'm';
    }

    async function apiPost(payload) {
      const res = await fetch('api.php', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      return res.json();
    }

    function renderSources(sources, nowSec) {
      els.sourcesGrid.textContent = '';
      if (!sources || !sources.length) {
        const div = document.createElement('div');
        div.className = 'card empty';
        div.textContent = 'No backup sources configured yet. Click "+ Add Source" to get started.';
        els.sourcesGrid.appendChild(div);
        return;
      }

      const frag = document.createDocumentFragment();
      for (const s of sources) {
        const card = document.createElement('div');
        card.className = 'source-card' + (!s.enabled ? ' disabled' : '') + (s.syncing ? ' syncing' : '');

        const top = document.createElement('div');
        top.className = 'source-top';

        const title = document.createElement('div');
        title.className = 'source-title';
        const nameSpan = document.createElement('span');
        nameSpan.textContent = s.name;
        const tChip = document.createElement('span');
        tChip.className = 'type-chip ' + (s.type || 'local');
        tChip.textContent = typeLabel(s.type);
        title.append(nameSpan, tChip);

        const stBadge = document.createElement('span');
        if (s.syncing) {
          stBadge.className = 'badge updated';
          stBadge.textContent = 'Syncing...';
        } else if (!s.enabled) {
          stBadge.className = 'badge warn';
          stBadge.textContent = 'Paused';
        } else if (!s.mounted) {
          stBadge.className = 'badge warn';
          stBadge.textContent = 'Unmounted';
        } else if (s.last_result === 'error') {
          stBadge.className = 'badge error';
          stBadge.textContent = 'Error';
        } else {
          stBadge.className = 'badge new';
          stBadge.textContent = 'Active';
        }

        top.append(title, stBadge);

        const paths = document.createElement('div');
        paths.className = 'source-paths';
        const p1 = document.createElement('div');
        p1.textContent = s.source;
        const p2 = document.createElement('span');
        p2.className = 'arrow';
        p2.textContent = '↳ ' + s.dest;
        paths.append(p1, p2);

        const meta = document.createElement('div');
        meta.className = 'source-meta';
        const m1 = document.createElement('span');
        m1.textContent = modeLabel(s);
        const m2 = document.createElement('span');
        m2.textContent = '• ' + (s.filter_preset === 'dev' ? 'Dev filter' : 'Standard filter');
        meta.append(m1, m2);
        if (s.retention_days >= 7) {
          const mRet = document.createElement('span');
          mRet.textContent = '• ' + s.retention_days + 'd retention';
          meta.appendChild(mRet);
        }
        if (s.last_sync_epoch) {
          const m3 = document.createElement('span');
          m3.textContent = '• Last: ' + fmtRel(s.last_sync_epoch, nowSec) + ' (' + (s.last_count || 0) + ' files)';
          meta.appendChild(m3);
        }
        if (s.last_error) {
          const err = document.createElement('div');
          err.className = 'err-msg';
          err.textContent = s.last_error;
          meta.appendChild(err);
        }

        const actions = document.createElement('div');
        actions.className = 'source-actions';

        const syncBtn = document.createElement('button');
        syncBtn.type = 'button';
        syncBtn.className = 'btn sm';
        syncBtn.textContent = '↻ Sync Now';
        syncBtn.disabled = s.syncing || state.paused;
        syncBtn.addEventListener('click', async () => {
          syncBtn.disabled = true;
          const res = await apiPost({ op: 'source_sync', id: s.id });
          showToast(res.ok ? (res.message || 'Backup started.') : ('Error: ' + res.error));
          fetchData();
        });

        const togBtn = document.createElement('button');
        togBtn.type = 'button';
        togBtn.className = 'btn sm ' + (s.enabled ? '' : 'success');
        togBtn.textContent = s.enabled ? '⏸ Pause' : '▶ Resume';
        togBtn.addEventListener('click', async () => {
          const res = await apiPost({ op: 'source_toggle', id: s.id, enabled: !s.enabled });
          if (res.ok) {
            showToast(s.name + (s.enabled ? ' paused.' : ' resumed.'));
            fetchData();
          } else {
            showToast('Error: ' + res.error);
          }
        });

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'btn sm danger';
        delBtn.textContent = 'Remove';
        delBtn.addEventListener('click', async () => {
          if (!confirm('Remove "' + s.name + '" from backup sources? Existing files in cloud storage will NOT be deleted.')) return;
          const res = await apiPost({ op: 'source_delete', id: s.id });
          if (res.ok) {
            showToast('Source removed.');
            fetchData();
          } else {
            showToast('Error: ' + res.error);
          }
        });

        actions.append(syncBtn, togBtn, delBtn);
        card.append(top, paths, meta, actions);
        frag.appendChild(card);
      }
      els.sourcesGrid.appendChild(frag);
    }

    function checkIcon() {
      const NS = 'http://www.w3.org/2000/svg';
      const svg = document.createElementNS(NS, 'svg');
      svg.setAttribute('viewBox', '0 0 16 16');
      svg.setAttribute('class', 'upload-done');
      svg.setAttribute('role', 'img');
      svg.setAttribute('aria-label', 'Uploaded to cloud');
      const title = document.createElementNS(NS, 'title');
      title.textContent = 'Uploaded to cloud';
      const circle = document.createElementNS(NS, 'circle');
      circle.setAttribute('cx', '8'); circle.setAttribute('cy', '8'); circle.setAttribute('r', '7.25');
      circle.setAttribute('fill', 'none'); circle.setAttribute('stroke', 'currentColor'); circle.setAttribute('stroke-width', '1.5');
      const path = document.createElementNS(NS, 'path');
      path.setAttribute('d', 'M4.75 8.25l2.25 2.25 4.25-4.75');
      path.setAttribute('fill', 'none'); path.setAttribute('stroke', 'currentColor');
      path.setAttribute('stroke-width', '1.75'); path.setAttribute('stroke-linecap', 'round'); path.setAttribute('stroke-linejoin', 'round');
      svg.append(title, circle, path);
      return svg;
    }

    function spinnerIcon() {
      const sp = document.createElement('span');
      sp.className = 'upload-spin';
      sp.setAttribute('role', 'img');
      sp.setAttribute('aria-label', 'Uploading to cloud');
      sp.title = 'Uploading to cloud';
      return sp;
    }

    function filterLive(transferring) {
      if (state.action) return [];
      const q = (state.q || '').toLowerCase();
      return (transferring || []).filter(t =>
        (!state.sourceId || t.source_id === state.sourceId) &&
        (!state.project || t.project === state.project) &&
        (!q || (t.path || '').toLowerCase().includes(q) || (t.project || '').toLowerCase().includes(q))
      );
    }

    function buildLiveRow(t) {
      const tr = document.createElement('tr');
      tr.className = 'live-row';

      const tdTime = document.createElement('td');
      tdTime.className = 'col-time';
      tdTime.textContent = 'Now';
      const exact = document.createElement('span');
      exact.className = 'exact';
      exact.textContent = 'uploading';
      tdTime.appendChild(exact);

      const tdProj = document.createElement('td');
      const tag = document.createElement('span');
      tag.className = 'proj-tag';
      tag.textContent = t.project || t.source_name || '(root)';
      tdProj.appendChild(tag);

      const pct = Math.max(0, Math.min(100, Number(t.percentage) || 0));
      const tdPath = document.createElement('td');
      tdPath.className = 'path-cell';
      tdPath.textContent = t.path || '';
      const bar = document.createElement('span');
      bar.className = 'progress';
      const fill = document.createElement('span');
      fill.style.width = pct + '%';
      bar.appendChild(fill);
      tdPath.appendChild(bar);

      const tdSize = document.createElement('td');
      tdSize.className = 'col-size';
      tdSize.textContent = fmtBytes(t.bytes) + ' / ' + fmtBytes(t.size);

      const tdAct = document.createElement('td');
      const wrap = document.createElement('span');
      wrap.className = 'act-cell';
      const badge = document.createElement('span');
      badge.className = 'badge updated';
      badge.textContent = 'Uploading ' + pct + '%';
      wrap.append(badge, spinnerIcon());
      tdAct.appendChild(wrap);

      tr.append(tdTime, tdProj, tdPath, tdSize, tdAct);
      return tr;
    }

    function renderTable(items, nowSec, transferring) {
      els.historyBody.textContent = '';
      const live = filterLive(transferring);
      if (live.length) {
        const liveFrag = document.createDocumentFragment();
        for (const t of live) liveFrag.appendChild(buildLiveRow(t));
        els.historyBody.appendChild(liveFrag);
      }
      if (!items.length) {
        if (live.length) return;
        const tr = document.createElement('tr');
        const td = document.createElement('td');
        td.colSpan = 5;
        td.className = 'empty';
        td.textContent = state.q || state.project || state.sourceId || state.action
          ? 'No transfer records match your current filters.'
          : 'No file transfers recorded yet.';
        tr.appendChild(td);
        els.historyBody.appendChild(tr);
        return;
      }

      const frag = document.createDocumentFragment();
      for (const item of items) {
        const tr = document.createElement('tr');

        const tdTime = document.createElement('td');
        tdTime.className = 'col-time';
        tdTime.textContent = fmtRel(item.epoch, nowSec);
        const exact = document.createElement('span');
        exact.className = 'exact';
        exact.textContent = fmtDateTime(item.ts);
        tdTime.appendChild(exact);

        const tdProj = document.createElement('td');
        const tag = document.createElement('span');
        tag.className = 'proj-tag';
        tag.textContent = item.project || item.source_name || '(root)';
        tdProj.appendChild(tag);

        const tdPath = document.createElement('td');
        tdPath.className = 'path-cell';
        tdPath.textContent = item.path || '';
        if (item.error) {
          const err = document.createElement('span');
          err.className = 'err-msg';
          err.textContent = item.error;
          tdPath.appendChild(err);
        } else if (item.note) {
          const note = document.createElement('span');
          note.className = 'note-msg';
          note.textContent = item.note;
          tdPath.appendChild(note);
        }

        const tdSize = document.createElement('td');
        tdSize.className = 'col-size';
        tdSize.textContent = item.action === 'deleted' ? '—' : fmtBytes(item.size);

        const tdAct = document.createElement('td');
        const wrap = document.createElement('span');
        wrap.className = 'act-cell';
        const badge = document.createElement('span');
        const act = item.action || 'new';
        if (act === 'error') {
          badge.className = 'badge error';
          badge.textContent = 'Error';
        } else if (act === 'deleted') {
          badge.className = 'badge deleted';
          badge.textContent = 'Deleted';
        } else if (act === 'updated') {
          badge.className = 'badge updated';
          badge.textContent = 'Updated';
        } else {
          badge.className = 'badge new';
          badge.textContent = 'New';
        }
        wrap.appendChild(badge);
        if (act === 'new' || act === 'updated') wrap.appendChild(checkIcon());
        tdAct.appendChild(wrap);

        tr.append(tdTime, tdProj, tdPath, tdSize, tdAct);
        frag.appendChild(tr);
      }
      els.historyBody.appendChild(frag);
    }

    function renderSelects(sources, projects) {
      const curS = els.sourceSelect.value;
      els.sourceSelect.textContent = '';
      const allS = document.createElement('option');
      allS.value = '';
      allS.textContent = 'All Sources';
      els.sourceSelect.appendChild(allS);
      for (const s of (sources || [])) {
        const opt = document.createElement('option');
        opt.value = s.id;
        opt.textContent = s.name;
        els.sourceSelect.appendChild(opt);
      }
      els.sourceSelect.value = curS;

      const curP = els.projectSelect.value;
      els.projectSelect.textContent = '';
      const allP = document.createElement('option');
      allP.value = '';
      allP.textContent = 'All Projects';
      els.projectSelect.appendChild(allP);
      for (const [name, count] of Object.entries(projects || {})) {
        const opt = document.createElement('option');
        opt.value = name;
        opt.textContent = name + ' (' + count + ')';
        els.projectSelect.appendChild(opt);
      }
      els.projectSelect.value = curP;
    }

    async function fetchData() {
      const params = new URLSearchParams();
      if (state.project) params.set('project', state.project);
      if (state.sourceId) params.set('source_id', state.sourceId);
      if (state.action) params.set('action', state.action);
      if (state.q) params.set('q', state.q);
      params.set('limit', '200');

      try {
        const res = await fetch('api.php?' + params.toString(), { cache: 'no-store' });
        const data = await res.json();
        const st = data.status || {};
        const sum = data.summary || {};
        const sources = data.sources || [];

        if (st.cloud_remote) state.cloudRemote = st.cloud_remote;

        const isPaused = Boolean(data.paused || st.state === 'paused');
        state.paused = isPaused;
        els.toggleWatcherBtn.disabled = false;
        if (isPaused) {
          els.toggleWatcherBtn.className = 'btn success';
          els.toggleWatcherBtn.textContent = '▶ Resume';
        } else {
          els.toggleWatcherBtn.className = 'btn danger';
          els.toggleWatcherBtn.textContent = '⏸ Pause';
        }

        els.statusDot.className = 'dot';
        if (!data.online) {
          els.statusDot.classList.add('offline');
          els.statusText.textContent = 'Daemon Offline';
        } else if (isPaused) {
          els.statusDot.classList.add('paused');
          els.statusText.textContent = 'Paused';
        } else if (st.state === 'uploading') {
          els.statusDot.classList.add('uploading');
          els.statusText.textContent = 'Uploading to Cloud...';
        } else if (st.state === 'pending') {
          els.statusDot.classList.add('pending');
          els.statusText.textContent = 'Queued (' + (st.pending_count || 0) + ' files)';
        } else {
          els.statusDot.classList.add('online');
          els.statusText.textContent = 'Active — Watching';
        }

        if (data.online && isPaused) {
          els.liveBanner.className = 'live-banner show pending';
          els.liveBannerTitle.textContent = 'All automatic backups are paused.';
          els.liveBannerFiles.textContent = 'File changes will not be uploaded until you click "Resume".';
        } else if (data.online && st.state === 'uploading' && st.uploading_preview && st.uploading_preview.length) {
          els.liveBanner.className = 'live-banner show';
          els.liveBannerTitle.textContent = 'Currently uploading to cloud:';
          els.liveBannerFiles.textContent = st.uploading_preview.join('  •  ');
        } else if (data.online && st.state === 'pending' && st.pending_preview && st.pending_preview.length) {
          els.liveBanner.className = 'live-banner show pending';
          els.liveBannerTitle.textContent = 'Changes detected — uploading after ' + (st.debounce_seconds || 15) + 's quiet window (' + st.pending_count + ' files):';
          els.liveBannerFiles.textContent = st.pending_preview.join('  •  ');
        } else {
          els.liveBanner.className = 'live-banner';
        }

        els.todayCount.textContent = (sum.today_count || 0).toLocaleString() + ' files';
        els.todayBytes.textContent = 'Total ' + fmtBytes(sum.today_bytes || 0);

        const activeSources = sources.filter(s => s.enabled).length;
        els.sourceCount.textContent = activeSources + ' / ' + sources.length + ' active';
        const netCnt = sources.filter(s => s.type === 'smb' || s.type === 'sftp').length;
        const volCnt = sources.filter(s => s.type === 'volume').length;
        els.sourceSub.textContent = (sources.length - netCnt - volCnt) + ' local • ' + volCnt + ' drive • ' + netCnt + ' network';

        els.queueCount.textContent = (st.pending_count || 0) > 0 ? st.pending_count + ' pending' : 'Clear';
        els.queueSub.textContent = sum.last_upload
          ? 'Last upload: ' + fmtRel(sum.last_upload.epoch, data.server_time)
          : 'Recorded: ' + (sum.total_ok || 0) + ' files';

        if (st.daily_job) {
          els.dailyStatus.textContent = st.daily_job.status === 'success' ? 'Success' : st.daily_job.status;
          const dur = fmtDuration(st.daily_job.duration_ms);
          els.dailySub.textContent = fmtDateTime(st.daily_job.finished_at) + (dur ? ' (' + dur + ')' : '');
        } else {
          els.dailyStatus.textContent = 'Optional';
          els.dailySub.textContent = 'No external daily log linked';
        }

        els.historyTotalLabel.textContent =
          'Total ' + (sum.total_ok || 0).toLocaleString() + ' uploaded (' + fmtBytes(sum.total_bytes || 0) + ')' +
          (sum.total_deleted ? ' • ' + sum.total_deleted + ' pruned' : '') +
          (sum.total_errors ? ' • ' + sum.total_errors + ' errors' : '');

        els.excludeChips.textContent = '';
        for (const d of [...(st.excluded_dirs || []), ...(st.excluded_prefixes || [])]) {
          const sp = document.createElement('span');
          sp.className = 'chip';
          sp.textContent = d;
          els.excludeChips.appendChild(sp);
        }
        els.metaHeartbeat.textContent = 'Last heartbeat: ' + (data.heartbeat_age !== null ? data.heartbeat_age + 's ago (PID ' + (st.pid || '—') + ')' : '—');
        els.metaStarted.textContent = 'Daemon started: ' + fmtDateTime(st.started_at);

        renderSources(sources, data.server_time);
        if (window.DriveExtras) DriveExtras.update(st, data.online, sources);
        renderSelects(sources, data.projects);
        renderTable(data.items || [], data.server_time, data.online ? st.transferring : []);
      } catch (err) {
        els.statusDot.className = 'dot offline';
        els.statusText.textContent = 'Connection Error';
      }
    }

    // ---- Modal, Folder Browser & Network Discovery ----
    function slugify(str) {
      return (str || 'backup').replace(/[^a-zA-Z0-9._-]+/g, '-').replace(/^-+|-+$/g, '') || 'backup';
    }

    function selectSourcePath(path, displayName, isCloudWarn) {
      els.srcPath.value = path;
      if (!els.srcName.value.trim() || els.srcName.dataset.auto === '1') {
        els.srcName.value = displayName || path.split('/').filter(Boolean).pop() || 'Backup';
        els.srcName.dataset.auto = '1';
      }
      const remotePrefix = state.cloudRemote + ':';
      const folderGroup = (state.tab === 'smb' || state.tab === 'sftp')
        ? 'Network-Backups/'
        : (state.tab === 'volume' ? 'Drive-Backups/' : 'Mac-Backups/');
      els.srcDest.value = remotePrefix + folderGroup + slugify(els.srcName.value);

      if (isCloudWarn) {
        els.modalWarning.style.display = 'block';
        els.modalWarning.className = 'info-box';
        els.modalWarning.textContent = 'Warning: This folder contains iCloud cloud-only (dataless) files. CloneDrive safely skips unmaterialized iCloud placeholders to prevent read timeouts.';
      } else if (state.tab === 'volume') {
        els.modalWarning.style.display = 'block';
        els.modalWarning.className = 'info-box ok';
        els.modalWarning.textContent = 'External volumes are handled gracefully: unplugging the drive will not raise errors, and syncing resumes automatically when reconnected.';
      } else {
        els.modalWarning.style.display = 'none';
      }
    }

    async function loadBrowser(path = '', remote = '') {
      state.browsePath = path;
      state.browseRemote = remote;
      els.browserList.textContent = '';
      const loading = document.createElement('div');
      loading.className = 'empty';
      loading.style.padding = '18px';
      loading.textContent = 'Listing folders...';
      els.browserList.appendChild(loading);

      const q = new URLSearchParams();
      if (remote) q.set('remote', remote);
      if (path) q.set('path', path);

      const res = await fetch('api.php?op=browse&' + q.toString(), { cache: 'no-store' }).then(r => r.json());
      els.browserList.textContent = '';
      if (!res.ok) {
        const err = document.createElement('div');
        err.className = 'empty';
        err.style.padding = '18px';
        err.style.color = '#fca5a5';
        err.textContent = res.error || 'Could not list directory.';
        els.browserList.appendChild(err);
        return;
      }

      if (remote) {
        state.browseRemoteParent = res.parent_subpath || '';
        els.browserCurrentPath.textContent = res.path || (remote + ':');
        els.browserUpBtn.disabled = !res.subpath;
        els.browserSelectCurrentBtn.disabled = false;
      } else {
        state.browseParent = res.parent || '';
        els.browserCurrentPath.textContent = res.path || 'Quick Locations';
        els.browserUpBtn.disabled = !res.path;
        els.browserSelectCurrentBtn.disabled = !res.path;
      }

      const entries = res.entries || [];
      if (!entries.length) {
        const em = document.createElement('div');
        em.className = 'empty';
        em.style.padding = '18px';
        em.textContent = 'No subfolders — click "Select This Folder" above to use the current folder.';
        els.browserList.appendChild(em);
        return;
      }

      for (const entry of entries) {
        const row = document.createElement('div');
        row.className = 'browser-item';

        const left = document.createElement('div');
        left.className = 'name';
        const icon = entry.kind === 'volume' ? '💾' : (entry.kind === 'remote' ? '🗂️' : '📁');
        left.textContent = icon + ' ' + entry.name + (entry.icloud_warning ? '  ⚠️ iCloud' : '');

        const right = document.createElement('div');
        right.style.display = 'flex';
        right.style.gap = '6px';

        const openBtn = document.createElement('button');
        openBtn.type = 'button';
        openBtn.className = 'btn sm';
        openBtn.textContent = 'Open';
        openBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (remote) loadBrowser(entry.subpath, remote);
          else loadBrowser(entry.path, '');
        });

        const pickBtn = document.createElement('button');
        pickBtn.type = 'button';
        pickBtn.className = 'btn primary sm';
        pickBtn.textContent = 'Select';
        pickBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          selectSourcePath(entry.path, entry.name, Boolean(entry.icloud_warning));
          showToast('Selected: ' + entry.path);
        });

        row.addEventListener('click', () => {
          if (remote) loadBrowser(entry.subpath, remote);
          else loadBrowser(entry.path, '');
        });

        right.append(openBtn, pickBtn);
        row.append(left, right);
        els.browserList.appendChild(row);
      }
    }

    async function runDiscovery() {
      els.scanNetworkBtn.disabled = true;
      els.scanNetworkBtn.textContent = 'Scanning...';
      els.discoveredList.textContent = '';
      const waitSpan = document.createElement('span');
      waitSpan.style.fontSize = '12px';
      waitSpan.style.color = 'var(--muted)';
      waitSpan.textContent = 'Scanning local network and mounted volumes (~2s)...';
      els.discoveredList.appendChild(waitSpan);

      try {
        const res = await fetch('api.php?op=discover', { cache: 'no-store' }).then(r => r.json());
        state.discovered = res;
        renderDiscoveredForTab();
      } catch (e) {
        els.discoveredList.textContent = 'Scan failed.';
      } finally {
        els.scanNetworkBtn.disabled = false;
        els.scanNetworkBtn.textContent = '🔍 Scan Network / Drives';
      }
    }

    function renderDiscoveredForTab() {
      els.discoveredList.textContent = '';
      const d = state.discovered;
      if (!d || !d.ok) return;

      if (state.tab === 'volume') {
        const vols = d.volumes || [];
        if (!vols.length) {
          const sp = document.createElement('span');
          sp.style.fontSize = '12.5px';
          sp.style.color = 'var(--muted)';
          sp.textContent = 'No external drives currently mounted under /Volumes.';
          els.discoveredList.appendChild(sp);
          return;
        }
        for (const v of vols) {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'host-pill';
          btn.textContent = '💾 ' + v.name + (v.total_bytes ? ' (' + fmtBytes(v.free_bytes) + ' free)' : '');
          btn.addEventListener('click', () => {
            loadBrowser(v.path, '');
            selectSourcePath(v.path, v.name, false);
          });
          els.discoveredList.appendChild(btn);
        }
        return;
      }

      const wantType = state.tab;
      const existingRemotes = (d.remotes || []).filter(r => r.type === wantType);
      for (const r of existingRemotes) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'host-pill';
        btn.style.borderColor = 'rgba(34,197,94,0.45)';
        btn.textContent = '✓ Saved: ' + r.name + ':';
        btn.addEventListener('click', () => {
          els.browserSection.style.display = 'block';
          loadBrowser(wantType === 'sftp' ? '/' : '', r.name);
        });
        els.discoveredList.appendChild(btn);
      }

      const hosts = d.network_hosts || [];
      if (!hosts.length && !existingRemotes.length) {
        const sp = document.createElement('span');
        sp.style.fontSize = '12.5px';
        sp.style.color = 'var(--muted)';
        sp.textContent = 'No LAN devices discovered automatically — enter an IP address below.';
        els.discoveredList.appendChild(sp);
        return;
      }

      for (const h of hosts) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'host-pill';
        const svc = (h.services || []).join('/');
        btn.textContent = '🖥️ ' + h.name + (h.ip && h.ip !== h.name ? ' (' + h.ip + ')' : '') + (svc ? ' [' + svc + ']' : '');
        btn.addEventListener('click', () => {
          els.remHost.value = h.ip || h.host;
          els.remName.value = slugify(h.name).toLowerCase().slice(0, 18);
        });
        els.discoveredList.appendChild(btn);
      }
    }

    function switchModalTab(tab) {
      state.tab = tab;
      for (const b of els.modalTabs.querySelectorAll('button')) {
        b.classList.toggle('active', b.dataset.tab === tab);
      }
      els.modalWarning.style.display = 'none';
      els.remoteConnectMsg.textContent = '';
      els.modalStatusMsg.textContent = '';
      els.srcName.value = '';
      els.srcName.dataset.auto = '1';
      els.srcPath.value = '';
      els.srcDest.value = '';
      els.srcRetention.value = '0';
      els.srcRetentionGlob.value = '';

      const realtimeOpt = els.srcMode.querySelector('option[value="realtime"]');
      if (tab === 'local') {
        els.networkDiscoverSection.style.display = 'none';
        els.remoteConnectBox.style.display = 'none';
        els.browserSection.style.display = 'block';
        realtimeOpt.disabled = false;
        els.srcMode.value = 'realtime';
        loadBrowser('', '');
      } else if (tab === 'volume') {
        els.networkDiscoverSection.style.display = 'block';
        els.discoverLabel.textContent = 'Mounted External / Network Volumes (/Volumes):';
        els.remoteConnectBox.style.display = 'none';
        els.browserSection.style.display = 'block';
        realtimeOpt.disabled = false;
        els.srcMode.value = 'realtime';
        loadBrowser('/Volumes', '');
        runDiscovery();
      } else if (tab === 'smb') {
        els.networkDiscoverSection.style.display = 'block';
        els.discoverLabel.textContent = 'Discovered LAN devices or saved SMB remotes (click to pre-fill):';
        els.remoteConnectBox.style.display = 'block';
        els.remoteFormTitle.textContent = 'Connect to Windows / macOS / NAS Share (SMB)';
        els.remPort.placeholder = '445 (default)';
        els.remExtraLabel.textContent = 'Domain / Workgroup (optional)';
        els.remExtra.placeholder = 'WORKGROUP';
        els.browserSection.style.display = 'none';
        realtimeOpt.disabled = true;
        els.srcMode.value = 'periodic_30';
        runDiscovery();
      } else if (tab === 'sftp') {
        els.networkDiscoverSection.style.display = 'block';
        els.discoverLabel.textContent = 'Discovered SSH/SFTP servers or saved SFTP remotes:';
        els.remoteConnectBox.style.display = 'block';
        els.remoteFormTitle.textContent = 'Connect to Linux / macOS Server (SFTP / SSH)';
        els.remPort.placeholder = '22 (default)';
        els.remExtraLabel.textContent = 'SSH Key File (optional, instead of password)';
        els.remExtra.placeholder = '~/.ssh/id_ed25519';
        els.browserSection.style.display = 'none';
        realtimeOpt.disabled = true;
        els.srcMode.value = 'periodic_30';
        runDiscovery();
      }
    }

    function openAddModal() {
      els.addModal.classList.add('open');
      switchModalTab('local');
    }
    function closeAddModal() {
      els.addModal.classList.remove('open');
    }

    document.getElementById('openAddModalBtn').addEventListener('click', openAddModal);
    document.getElementById('openAddModalBtn2').addEventListener('click', openAddModal);
    document.getElementById('closeModalBtn').addEventListener('click', closeAddModal);
    document.getElementById('cancelModalBtn').addEventListener('click', closeAddModal);
    els.addModal.addEventListener('click', (e) => { if (e.target === els.addModal) closeAddModal(); });

    els.modalTabs.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-tab]');
      if (btn) switchModalTab(btn.dataset.tab);
    });

    els.scanNetworkBtn.addEventListener('click', runDiscovery);

    els.browserUpBtn.addEventListener('click', () => {
      if (state.browseRemote) loadBrowser(state.browseRemoteParent, state.browseRemote);
      else loadBrowser(state.browseParent, '');
    });

    els.browserSelectCurrentBtn.addEventListener('click', () => {
      if (state.browseRemote) {
        const p = state.browseRemote + ':' + state.browsePath;
        const n = state.browsePath.split('/').filter(Boolean).pop() || state.browseRemote;
        selectSourcePath(p, n, false);
        showToast('Selected: ' + p);
      } else if (state.browsePath) {
        const n = state.browsePath.split('/').filter(Boolean).pop() || 'Folder';
        selectSourcePath(state.browsePath, n, false);
        showToast('Selected: ' + state.browsePath);
      }
    });

    els.srcName.addEventListener('input', () => { els.srcName.dataset.auto = '0'; });

    els.connectRemoteBtn.addEventListener('click', async () => {
      els.connectRemoteBtn.disabled = true;
      els.remoteConnectMsg.style.color = 'var(--muted)';
      els.remoteConnectMsg.textContent = 'Testing connection...';

      const payload = {
        op: 'remote_create',
        type: state.tab,
        name: els.remName.value.trim(),
        host: els.remHost.value.trim(),
        user: els.remUser.value.trim(),
        password: els.remPass.value,
        port: els.remPort.value.trim(),
      };
      if (state.tab === 'smb') payload.domain = els.remExtra.value.trim();
      if (state.tab === 'sftp') payload.key_file = els.remExtra.value.trim();

      try {
        const res = await apiPost(payload);
        if (!res.ok) {
          els.remoteConnectMsg.style.color = '#fca5a5';
          els.remoteConnectMsg.textContent = 'Error: ' + (res.error || 'Connection failed');
          return;
        }
        els.remoteConnectMsg.style.color = '#86efac';
        els.remoteConnectMsg.textContent = '✓ Connected (' + res.remote_name + ':) — pick a folder below.';
        els.remPass.value = '';
        els.browserSection.style.display = 'block';
        loadBrowser(state.tab === 'sftp' ? '/' : '', res.remote_name);
      } catch (e) {
        els.remoteConnectMsg.style.color = '#fca5a5';
        els.remoteConnectMsg.textContent = 'Server error.';
      } finally {
        els.connectRemoteBtn.disabled = false;
      }
    });

    els.saveSourceBtn.addEventListener('click', async () => {
      const modeVal = els.srcMode.value;
      let mode = 'realtime', intervalMin = 0;
      if (modeVal.startsWith('periodic_')) {
        mode = 'periodic';
        intervalMin = parseInt(modeVal.split('_')[1], 10) || 30;
      }

      els.saveSourceBtn.disabled = true;
      els.modalStatusMsg.textContent = 'Saving...';
      try {
        const res = await apiPost({
          op: 'source_add',
          type: state.tab,
          name: els.srcName.value.trim(),
          source: els.srcPath.value.trim(),
          dest: els.srcDest.value.trim(),
          mode,
          interval_min: intervalMin,
          filter_preset: els.srcFilter.value,
          retention_days: parseInt(els.srcRetention.value || '0', 10) || 0,
          retention_glob: els.srcRetentionGlob.value.trim(),
          sync_now: els.srcSyncNow.checked,
        });
        if (!res.ok) {
          els.modalStatusMsg.style.color = '#fca5a5';
          els.modalStatusMsg.textContent = res.error || 'Could not save source.';
          return;
        }
        closeAddModal();
        showToast('✓ Source added: ' + res.source.name);
        fetchData();
      } catch (e) {
        els.modalStatusMsg.style.color = '#fca5a5';
        els.modalStatusMsg.textContent = 'Connection error.';
      } finally {
        els.saveSourceBtn.disabled = false;
      }
    });

    function scheduleRefresh() {
      if (state.timer) clearInterval(state.timer);
      if (state.autoRefresh) state.timer = setInterval(fetchData, 5000);
    }

    els.toggleWatcherBtn.addEventListener('click', async () => {
      const cmd = state.paused ? 'resume' : 'pause';
      els.toggleWatcherBtn.disabled = true;
      els.toggleWatcherBtn.textContent = cmd === 'pause' ? 'Pausing...' : 'Resuming...';
      try {
        const out = await apiPost({ op: 'control', control: cmd });
        if (!out.ok) showToast('Error: ' + (out.error || 'Action failed.'));
      } catch (err) {
        showToast('Could not reach server.');
      } finally {
        await fetchData();
      }
    });

    els.autoRefreshBtn.addEventListener('click', () => {
      state.autoRefresh = !state.autoRefresh;
      els.autoRefreshBtn.classList.toggle('active', state.autoRefresh);
      els.autoRefreshBtn.textContent = state.autoRefresh ? 'Live: On (5s)' : 'Live: Off';
      scheduleRefresh();
    });

    els.refreshBtn.addEventListener('click', fetchData);

    let searchTimer = null;
    els.searchInput.addEventListener('input', () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => { state.q = els.searchInput.value.trim(); fetchData(); }, 200);
    });

    els.sourceSelect.addEventListener('change', () => { state.sourceId = els.sourceSelect.value; fetchData(); });
    els.projectSelect.addEventListener('change', () => { state.project = els.projectSelect.value; fetchData(); });

    els.actionFilter.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-action]');
      if (!btn) return;
      state.action = btn.dataset.action;
      for (const b of els.actionFilter.querySelectorAll('button')) b.classList.toggle('active', b === btn);
      fetchData();
    });

    fetchData();
    scheduleRefresh();
  </script>
  <script src="assets/health-restore.js"></script>
</body>
</html>
