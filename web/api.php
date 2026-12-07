<?php
declare(strict_types=1);

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store, no-cache, must-revalidate, max-age=0');

function resolveConfig(): array {
    $dataDir = getenv('CLONEDRIVE_DATA_DIR') ?: (__DIR__ . '/data');
    $port = (int)(getenv('CLONEDRIVE_PORT') ?: 18765);
    $cfgPath = getenv('CLONEDRIVE_CONFIG') ?: (dirname(__DIR__) . '/config.json');
    if (is_file($cfgPath) && is_readable($cfgPath)) {
        $raw = file_get_contents($cfgPath);
        $dec = is_string($raw) ? json_decode($raw, true) : null;
        if (is_array($dec)) {
            if (!empty($dec['api_port'])) {
                $port = (int)$dec['api_port'];
            }
            if (!empty($dec['data_dir']) && is_dir((string)$dec['data_dir'])) {
                $dataDir = (string)$dec['data_dir'];
            }
        }
    }
    return ['data_dir' => rtrim($dataDir, '/'), 'daemon_base' => "http://127.0.0.1:{$port}"];
}

$cfg = resolveConfig();
$dataDir = $cfg['data_dir'];
$daemonBase = $cfg['daemon_base'];

$statusFile = $dataDir . '/status.json';
$historyFile = $dataDir . '/history.jsonl';
$controlFile = $dataDir . '/control.json';
$tokenFile = $dataDir . '/.token';

function requireLocalhost(): void {
    $remote = (string)($_SERVER['REMOTE_ADDR'] ?? '');
    if (!in_array($remote, ['127.0.0.1', '::1', '::ffff:127.0.0.1'], true)) {
        http_response_code(403);
        echo json_encode(['ok' => false, 'error' => 'Localhost access only.'], JSON_UNESCAPED_UNICODE);
        exit;
    }
}

function proxyDaemon(string $method, string $path, ?array $body = null, int $timeout = 25): array {
    global $tokenFile, $daemonBase;
    $token = is_file($tokenFile) ? trim((string)@file_get_contents($tokenFile)) : '';
    if ($token === '') {
        return ['ok' => false, 'error' => 'Background daemon is not ready (missing token).'];
    }

    $url = $daemonBase . $path;
    $headers = ["X-Drive-Token: {$token}"];
    $opts = [
        'http' => [
            'method' => $method,
            'timeout' => $timeout,
            'ignore_errors' => true,
        ],
    ];
    if ($body !== null) {
        $json = json_encode($body, JSON_UNESCAPED_UNICODE);
        $headers[] = 'Content-Type: application/json';
        $opts['http']['content'] = $json;
    }
    $opts['http']['header'] = implode("\r\n", $headers) . "\r\n";

    $ctx = stream_context_create($opts);
    $raw = @file_get_contents($url, false, $ctx);
    if ($raw === false) {
        return ['ok' => false, 'error' => "Could not reach background daemon ({$daemonBase})."];
    }
    $decoded = json_decode($raw, true);
    return is_array($decoded) ? $decoded : ['ok' => false, 'error' => 'Invalid response from daemon.'];
}

$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
$op = trim((string)($_GET['op'] ?? ''));

if ($method === 'GET' && $op === 'browse') {
    requireLocalhost();
    $q = http_build_query([
        'path' => (string)($_GET['path'] ?? ''),
        'remote' => (string)($_GET['remote'] ?? ''),
    ]);
    echo json_encode(proxyDaemon('GET', '/browse?' . $q, null, 20), JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

if ($method === 'GET' && $op === 'discover') {
    requireLocalhost();
    echo json_encode(proxyDaemon('GET', '/discover', null, 15), JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

if ($method === 'GET' && $op === 'restore_list') {
    requireLocalhost();
    $q = http_build_query([
        'source_id' => (string)($_GET['source_id'] ?? ''),
        'path' => (string)($_GET['path'] ?? ''),
    ]);
    echo json_encode(proxyDaemon('GET', '/restore/list?' . $q, null, 100), JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

if ($method === 'GET' && ($op === 'restore_jobs' || $op === 'health')) {
    requireLocalhost();
    $path = $op === 'health' ? '/health' : '/restore/jobs';
    echo json_encode(proxyDaemon('GET', $path, null, 15), JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

if ($method === 'POST') {
    requireLocalhost();
    $rawBody = file_get_contents('php://input');
    $req = is_string($rawBody) ? json_decode($rawBody, true) : null;
    if (!is_array($req)) {
        http_response_code(400);
        echo json_encode(['ok' => false, 'error' => 'Invalid JSON payload.'], JSON_UNESCAPED_UNICODE);
        exit;
    }

    $postOp = (string)($req['op'] ?? (isset($req['control']) ? 'control' : ''));

    $routeMap = [
        'control' => '/control',
        'remote_create' => '/remotes/create',
        'source_add' => '/sources/add',
        'source_toggle' => '/sources/toggle',
        'source_delete' => '/sources/delete',
        'source_sync' => '/sources/sync',
        'health_test_notify' => '/health/test-notify',
        'health_restore_test' => '/health/restore-test',
        'restore_start' => '/restore/start',
        'restore_reveal' => '/restore/reveal',
        'restore_db_list' => '/restore/db-list',
        'restore_db_import' => '/restore/db-import',
    ];

    if (!isset($routeMap[$postOp])) {
        http_response_code(400);
        echo json_encode(['ok' => false, 'error' => 'Unknown operation: ' . $postOp], JSON_UNESCAPED_UNICODE);
        exit;
    }

    $res = proxyDaemon('POST', $routeMap[$postOp], $req, 30);
    echo json_encode($res, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

// Default GET: dashboard status, sources, and transfer history
$status = null;
if (is_file($statusFile) && is_readable($statusFile)) {
    $raw = file_get_contents($statusFile);
    if ($raw !== false) {
        $decoded = json_decode($raw, true);
        if (is_array($decoded)) {
            $status = $decoded;
        }
    }
}

$controlPaused = false;
if (is_file($controlFile) && is_readable($controlFile)) {
    $cRaw = file_get_contents($controlFile);
    if ($cRaw !== false) {
        $cDec = json_decode($cRaw, true);
        if (is_array($cDec)) {
            $controlPaused = (bool)($cDec['paused'] ?? false);
        }
    }
}

$now = time();
$isOnline = false;
$heartbeatAge = null;
if ($status !== null && isset($status['heartbeat_epoch'])) {
    $heartbeatAge = max(0, $now - (int)$status['heartbeat_epoch']);
    $isOnline = ($status['state'] ?? '') !== 'stopped' && $heartbeatAge <= 35;
}

$records = [];
if (is_file($historyFile) && is_readable($historyFile)) {
    $lines = file($historyFile, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES);
    if (is_array($lines)) {
        for ($i = count($lines) - 1; $i >= 0; $i--) {
            $item = json_decode($lines[$i], true);
            if (is_array($item)) {
                $records[] = $item;
            }
        }
    }
}

$todayStart = strtotime('today');
$todayCount = 0;
$todayBytes = 0;
$totalOk = 0;
$totalBytes = 0;
$totalErrors = 0;
$totalDeleted = 0;
$projects = [];

foreach ($records as $r) {
    $proj = (string)($r['project'] ?? $r['source_name'] ?? '(root)');
    $projects[$proj] = ($projects[$proj] ?? 0) + 1;
    $st = (string)($r['status'] ?? 'ok');
    $act = (string)($r['action'] ?? 'new');
    $sz = (int)($r['size'] ?? 0);
    $ep = (int)($r['epoch'] ?? 0);

    if ($st === 'error' || $act === 'error') {
        $totalErrors++;
    } elseif ($act === 'deleted') {
        $totalDeleted++;
    } else {
        $totalOk++;
        $totalBytes += $sz;
        if ($ep >= $todayStart) {
            $todayCount++;
            $todayBytes += $sz;
        }
    }
}

arsort($projects);

$filterProject = trim((string)($_GET['project'] ?? ''));
$filterSource = trim((string)($_GET['source_id'] ?? ''));
$filterAction = trim((string)($_GET['action'] ?? ''));
$filterQuery = trim((string)($_GET['q'] ?? ''));
$limit = (int)($_GET['limit'] ?? 200);
if ($limit < 10) {
    $limit = 10;
}
if ($limit > 1000) {
    $limit = 1000;
}

$filtered = [];
foreach ($records as $r) {
    $projVal = (string)($r['project'] ?? $r['source_name'] ?? '');
    if ($filterProject !== '' && $projVal !== $filterProject) {
        continue;
    }
    if ($filterSource !== '' && ($r['source_id'] ?? '') !== $filterSource) {
        continue;
    }
    if ($filterAction !== '' && ($r['action'] ?? '') !== $filterAction) {
        continue;
    }
    if ($filterQuery !== '') {
        $haystack = strtolower(
            (string)($r['path'] ?? '') . ' ' . $projVal . ' ' . (string)($r['source_name'] ?? '') . ' ' . (string)($r['error'] ?? '') . ' ' . (string)($r['note'] ?? '')
        );
        if (strpos($haystack, strtolower($filterQuery)) === false) {
            continue;
        }
    }
    $filtered[] = $r;
    if (count($filtered) >= $limit) {
        break;
    }
}

echo json_encode([
    'server_time' => $now,
    'online' => $isOnline,
    'paused' => $controlPaused,
    'heartbeat_age' => $heartbeatAge,
    'status' => $status,
    'sources' => $status['sources'] ?? [],
    'summary' => [
        'today_count' => $todayCount,
        'today_bytes' => $todayBytes,
        'total_ok' => $totalOk,
        'total_bytes' => $totalBytes,
        'total_errors' => $totalErrors,
        'total_deleted' => $totalDeleted,
        'last_upload' => $records[0] ?? null,
    ],
    'projects' => $projects,
    'total_matched' => count($filtered),
    'items' => $filtered,
], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
