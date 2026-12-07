/* CloneDrive Health Panel & Safe Restore UI (uses apiPost, fmtBytes, showToast from index.php) */
(() => {
  'use strict';

  const DB_STALE_SEC = 26 * 3600;
  const QUOTA_WARN = 0.8;
  const QUOTA_BAD = 0.9;

  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const rs = { sourceId: '', path: '', parent: null, sources: [], jobs: [], jobsKey: '', dbLists: {} };

  function ago(epoch) {
    if (!epoch) return 'never';
    const s = Math.max(0, Date.now() / 1000 - epoch);
    if (s < 90) return 'just now';
    if (s < 3600) return Math.round(s / 60) + 'm ago';
    if (s < 86400) return Math.round(s / 3600) + 'h ago';
    return Math.round(s / 86400) + 'd ago';
  }

  function setValue(id, text, kind) {
    const node = $(id);
    node.textContent = text;
    node.className = 'health-value' + (kind ? ' ' + kind : '');
  }

  // ---------- Health ----------
  function renderAlerts(alerts) {
    const box = $('healthAlerts');
    box.textContent = '';
    for (const a of alerts) {
      const card = el('div', 'health-alert');
      card.append(
        el('strong', null, 'Warning: ' + a.title),
        el('div', null, a.message),
        el('div', 'since', 'Active since: ' + ago(a.since))
      );
      box.appendChild(card);
    }
  }

  function renderNotify(h) {
    if (!h.notify_configured) {
      setValue('hNotify', 'Not configured', 'warn');
      $('hNotifySub').textContent = 'Add webhook URLs in alerts.json';
      return;
    }
    setValue('hNotify', h.internet ? 'Connected' : 'Offline', h.internet ? 'ok' : 'warn');
    $('hNotifySub').textContent = 'Last heartbeat: ' + ago(h.last_heartbeat);
  }

  function renderQuota(q) {
    const bar = $('hQuotaBar');
    if (!q || !q.total) {
      setValue('hQuota', '—');
      $('hQuotaSub').textContent = 'Not checked yet';
      return;
    }
    const kind = q.ratio >= QUOTA_BAD ? 'bad' : q.ratio >= QUOTA_WARN ? 'warn' : 'ok';
    setValue('hQuota', Math.round(q.ratio * 100) + '% used', kind);
    bar.style.width = Math.min(100, q.ratio * 100) + '%';
    bar.parentElement.className = 'quota-bar ' + kind;
    $('hQuotaSub').textContent = fmtBytes(q.used) + ' / ' + fmtBytes(q.total) + ' · ' + fmtBytes(q.free) + ' free';
  }

  function renderDb(h) {
    const db = h.db_backup;
    if (!h.db_enabled) {
      setValue('hDb', 'Disabled');
      $('hDbSub').textContent = 'Enable MySQL in config.json';
      return;
    }
    if (!db || !db.file) {
      setValue('hDb', 'None', 'bad');
      $('hDbSub').textContent = 'No database dump found yet';
      return;
    }
    const st = db.status && db.status.file === db.file ? db.status : null;
    const stale = Date.now() / 1000 - db.epoch > DB_STALE_SEC;
    const broken = st && (!st.verified || (st.failed || []).length);
    setValue('hDb', ago(db.epoch), broken ? 'bad' : stale ? 'warn' : 'ok');
    $('hDbSub').textContent = st
      ? (broken ? 'Verification failed' : 'Verified') + ' · ' + st.db_count + ' databases'
      : db.file + ' · pending next verification';
  }

  function renderTest(h) {
    const rt = h.restore_test;
    if (h.restore_test_running) setValue('hTest', 'Running…', 'warn');
    else if (!rt) setValue('hTest', 'Not run yet', 'warn');
    else setValue('hTest', rt.ok ? 'Passed' : 'Failed', rt.ok ? 'ok' : 'bad');
    $('hRestoreTestBtn').disabled = Boolean(h.restore_test_running);
    if (!rt) {
      $('hTestSub').textContent = 'Runs automatically once a week';
      return;
    }
    const db = rt.db || {};
    const files = rt.files || {};
    $('hTestSub').textContent =
      ago(rt.epoch) + ' · ' + (db.checked || 0) + ' DB dumps, ' + (files.checked || 0) + ' files verified from cloud';
  }

  function renderHealth(h, online) {
    if (!h || !online) {
      $('healthSummary').textContent = online ? 'Waiting…' : 'Daemon offline';
      return;
    }
    const alerts = h.alerts || [];
    $('healthSummary').textContent = alerts.length ? alerts.length + ' active alert(s)' : 'All systems healthy';
    renderAlerts(alerts);
    renderNotify(h);
    renderQuota(h.quota);
    renderDb(h);
    renderTest(h);
  }

  // ---------- Restore: browser ----------
  async function loadList(path) {
    const list = $('restoreList');
    list.textContent = '';
    list.appendChild(el('div', 'restore-empty', 'Listing cloud directory…'));
    const q = new URLSearchParams({ op: 'restore_list', source_id: rs.sourceId, path: path || '' });
    let res;
    try {
      res = await fetch('api.php?' + q.toString(), { cache: 'no-store' }).then((r) => r.json());
    } catch (e) {
      res = { ok: false, error: 'Could not reach dashboard API.' };
    }
    list.textContent = '';
    if (!res.ok) {
      list.appendChild(el('div', 'restore-empty', 'Error: ' + res.error));
      return;
    }
    rs.path = res.path;
    rs.parent = res.parent;
    $('restorePath').textContent = res.source_name + ' / ' + (res.path || '');
    $('restoreUpBtn').disabled = res.parent === null;
    if (!res.entries.length) list.appendChild(el('div', 'restore-empty', 'This folder is empty.'));
    for (const entry of res.entries) list.appendChild(buildRow(entry));
  }

  function buildRow(entry) {
    const row = el('div', 'restore-row');
    const name = el('span', 'restore-name' + (entry.is_dir ? ' dir' : ''), (entry.is_dir ? '📁 ' : '📄 ') + entry.name);
    if (entry.is_dir) name.addEventListener('click', () => loadList(entry.path));
    const size = el('span', 'restore-meta', entry.is_dir ? '' : fmtBytes(entry.size));
    const when = el('span', 'restore-meta', entry.modtime ? new Date(entry.modtime).toLocaleString() : '');
    const btn = el('button', 'btn sm', 'Restore');
    btn.type = 'button';
    btn.addEventListener('click', () => startRestore(entry, btn));
    row.append(name, size, when, btn);
    return row;
  }

  async function startRestore(entry, btn) {
    const what = entry.is_dir ? 'the entire "' + entry.name + '" folder' : '"' + entry.name + '"';
    if (!confirm('Download ' + what + ' from cloud into your Restored folder? Existing local files will never be overwritten.')) return;
    btn.disabled = true;
    const res = await apiPost({ op: 'restore_start', source_id: rs.sourceId, path: entry.path, is_dir: entry.is_dir });
    btn.disabled = false;
    showToast(res.ok ? 'Restore job started.' : 'Error: ' + res.error);
  }

  // ---------- Restore: jobs ----------
  function jobState(job) {
    if (job.state === 'running') {
      const wrap = el('span', 'act-cell');
      const spin = el('span', 'upload-spin');
      spin.title = 'Running';
      wrap.append(el('span', 'badge updated', 'Running'), spin);
      return wrap;
    }
    const done = job.state === 'done';
    return el('span', 'badge ' + (done ? 'new' : 'error'), done ? 'Done ✓' : 'Error');
  }

  function buildJob(job) {
    const box = el('div', 'restore-job');
    const head = el('div', 'restore-job-head');
    const isImport = job.kind === 'db_import';
    const label = isImport ? 'Database import: ' + job.remote_path : (job.remote_path || job.source_name);
    head.append(jobState(job), el('strong', null, label), el('span', 'restore-meta', ago(job.started)));
    box.appendChild(head);
    box.appendChild(el('div', 'restore-job-target', isImport ? 'New database: ' + job.target : job.target));
    if (job.error) box.appendChild(el('div', 'restore-err', job.error));
    if (job.kind === 'restore' && job.state === 'done') box.appendChild(buildJobActions(job));
    return box;
  }

  function buildJobActions(job) {
    const actions = el('div', 'restore-job-actions');
    const reveal = el('button', 'btn sm', 'Reveal in Finder');
    reveal.type = 'button';
    reveal.addEventListener('click', async () => {
      const res = await apiPost({ op: 'restore_reveal', job_id: job.id });
      if (!res.ok) showToast('Error: ' + res.error);
    });
    actions.appendChild(reveal);
    if (job.is_db_archive) actions.append(...buildDbControls(job));
    return actions;
  }

  function buildDbControls(job) {
    const cached = rs.dbLists[job.id];
    if (!cached) {
      const listBtn = el('button', 'btn sm', 'List databases');
      listBtn.type = 'button';
      listBtn.addEventListener('click', async () => {
        listBtn.disabled = true;
        const res = await apiPost({ op: 'restore_db_list', job_id: job.id });
        listBtn.disabled = false;
        if (!res.ok) {
          showToast('Error: ' + res.error);
          return;
        }
        rs.dbLists = { ...rs.dbLists, [job.id]: { names: res.databases, selected: res.databases[0] || '' } };
        rs.jobsKey = '';
        renderJobs(rs.jobs);
      });
      return [listBtn];
    }
    const select = el('select');
    for (const name of cached.names) {
      const opt = el('option', null, name);
      opt.value = name;
      select.appendChild(opt);
    }
    select.value = cached.selected;
    select.addEventListener('change', () => {
      rs.dbLists = { ...rs.dbLists, [job.id]: { ...cached, selected: select.value } };
    });
    const importBtn = el('button', 'btn sm primary', 'Import as new DB');
    importBtn.type = 'button';
    importBtn.addEventListener('click', () => importDb(job, rs.dbLists[job.id].selected, importBtn));
    return [select, importBtn];
  }

  async function importDb(job, db, btn) {
    if (!db) return;
    if (!confirm('Import "' + db + '" into a NEW database (' + db + '_restored_…)? Existing databases will not be modified.')) return;
    btn.disabled = true;
    const res = await apiPost({ op: 'restore_db_import', job_id: job.id, db });
    btn.disabled = false;
    showToast(res.ok ? 'Importing into: ' + res.new_database : 'Error: ' + res.error);
  }

  function renderJobs(jobs) {
    rs.jobs = jobs;
    const key = JSON.stringify(jobs.map((j) => [j.id, j.state, j.error]));
    if (key === rs.jobsKey) return;
    rs.jobsKey = key;
    const box = $('restoreJobs');
    box.textContent = '';
    if (!jobs.length) box.appendChild(el('div', 'restore-empty', 'No restore jobs yet.'));
    for (const job of jobs) box.appendChild(buildJob(job));
  }

  // ---------- Modal ----------
  function fillSources() {
    const select = $('restoreSource');
    select.textContent = '';
    for (const s of rs.sources) {
      const opt = el('option', null, s.name);
      opt.value = s.id;
      select.appendChild(opt);
    }
    if (!rs.sources.some((s) => s.id === rs.sourceId)) rs.sourceId = (rs.sources[0] || {}).id || '';
    select.value = rs.sourceId;
  }

  function openModal() {
    fillSources();
    $('restoreModal').classList.add('open');
    if (rs.sourceId) loadList('');
  }

  function closeModal() {
    $('restoreModal').classList.remove('open');
  }

  function bind() {
    $('openRestoreBtn').addEventListener('click', openModal);
    $('closeRestoreBtn').addEventListener('click', closeModal);
    $('restoreModal').addEventListener('click', (e) => {
      if (e.target.id === 'restoreModal') closeModal();
    });
    $('restoreSource').addEventListener('change', (e) => {
      rs.sourceId = e.target.value;
      loadList('');
    });
    $('restoreUpBtn').addEventListener('click', () => {
      if (rs.parent !== null) loadList(rs.parent);
    });
    $('hTestNotifyBtn').addEventListener('click', async () => {
      const res = await apiPost({ op: 'health_test_notify' });
      showToast(res.ok ? 'Test notification sent.' : 'Error: ' + res.error);
    });
    $('hRestoreTestBtn').addEventListener('click', async () => {
      const res = await apiPost({ op: 'health_restore_test' });
      showToast(res.ok ? 'Restore verification test started (1-2 min).' : 'Error: ' + res.error);
    });
  }

  window.DriveExtras = {
    update(status, online, sources) {
      const prefix = ((status && status.cloud_remote) || 'gdrive') + ':';
      rs.sources = (sources || []).filter((s) => String(s.dest || '').startsWith(prefix));
      renderHealth(status && status.health, online);
      renderJobs((status && status.restore_jobs) || []);
    },
  };

  bind();
})();
