const { app, BrowserWindow, ipcMain, session, shell } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawn, execFile, execFileSync } = require('child_process');
const crypto = require('crypto');
const {
  normalizeUrl,
  ensureSnapshotsDir,
  loadQueue,
  saveQueue,
  listSavedSnapshots,
  startSnapshotBridge,
} = require('./snapshotter');

const PROJECT_ROOT = path.resolve(__dirname, '..');
const MAIN_PY_PATH = path.join(PROJECT_ROOT, 'main.py');
const AGENT_PY_PATH = path.join(PROJECT_ROOT, 'security_agent', 'agent.py');
const BT_BRIDGE_PY_PATH = path.join(PROJECT_ROOT, 'security_agent', 'bluetooth_bridge.py');
const BT_DAEMON_PORT = 17474;
const TRANSCRIPT_PATH = path.join(PROJECT_ROOT, 'transkrypcja.txt');
const NOTES_PATH = path.join(PROJECT_ROOT, 'notatki.txt');
const SNAPSHOTS_DIR = path.join(PROJECT_ROOT, 'snapshots');
const QUEUE_FILE_PATH = path.join(SNAPSHOTS_DIR, 'queue.json');

let mainWindow = null;
let cachedPythonCmd = null;
let snapshotCaptureInProgress = false;
let btDaemonProcess = null;

function gatherPythonCandidates() {
  const candidates = [];
  const seen = new Set();

  const add = (cmd, args = []) => {
    const key = `${cmd}|${args.join(' ')}`;
    if (!cmd || seen.has(key)) return;
    seen.add(key);
    candidates.push({ cmd, args });
  };

  if (process.env.PYTHON_PATH) {
    add(process.env.PYTHON_PATH);
  }

  // Project virtual environments
  const venvPaths = [
    path.join(PROJECT_ROOT, '.venv', 'Scripts', 'python.exe'),
    path.join(PROJECT_ROOT, 'venv', 'Scripts', 'python.exe'),
    path.join(PROJECT_ROOT, '.venv', 'bin', 'python'),
    path.join(PROJECT_ROOT, 'venv', 'bin', 'python'),
  ];
  for (const vp of venvPaths) {
    if (fs.existsSync(vp)) add(vp);
  }

  // Windows %LOCALAPPDATA%\Programs\Python\Python3*\python.exe (newest first)
  if (process.platform === 'win32' && process.env.LOCALAPPDATA) {
    const pyBase = path.join(process.env.LOCALAPPDATA, 'Programs', 'Python');
    if (fs.existsSync(pyBase)) {
      try {
        const dirs = fs
          .readdirSync(pyBase)
          .filter((d) => /^Python3\d+$/i.test(d))
          .sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
        for (const dir of dirs) {
          const exe = path.join(pyBase, dir, 'python.exe');
          if (fs.existsSync(exe)) add(exe);
        }
      } catch {
        // Ignore directory listing errors
      }
    }
  }

  // Derive python.exe from Scripts folders present in PATH
  if (process.platform === 'win32' && process.env.PATH) {
    for (const segment of process.env.PATH.split(';')) {
      const trimmed = segment.trim().replace(/^"|"$/g, '');
      if (/\\Scripts\\?$/i.test(trimmed)) {
        const parentPy = path.join(path.dirname(trimmed), 'python.exe');
        if (fs.existsSync(parentPy)) add(parentPy);
      }
    }
  }

  // Standard commands on PATH
  add('python');
  add('python3');
  if (process.platform === 'win32') {
    add('py', ['-3']);
    add('py');
  }

  return candidates;
}

function testPythonWithMainPy(candidate) {
  try {
    const out = execFileSync(
      candidate.cmd,
      [...candidate.args, MAIN_PY_PATH, '--check'],
      {
        cwd: PROJECT_ROOT,
        encoding: 'utf-8',
        timeout: 8000,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
      }
    );
    const parsed = JSON.parse(out.trim().split('\n').pop());
    return { candidate, report: parsed };
  } catch {
    return null;
  }
}

function resolvePython() {
  if (cachedPythonCmd) {
    const res = testPythonWithMainPy(cachedPythonCmd);
    if (res) return res;
    cachedPythonCmd = null;
  }

  for (const candidate of gatherPythonCandidates()) {
    const res = testPythonWithMainPy(candidate);
    if (res) {
      cachedPythonCmd = candidate;
      return res;
    }
  }
  return null;
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1260,
    height: 835,
    minWidth: 1060,
    minHeight: 720,
    frame: false,
    backgroundColor: '#1b110a',
    autoHideMenuBar: true,
    title: 'DIORA STT-74 — Retro Radio Transkryptor & Agent',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  mainWindow.loadFile(path.join(PROJECT_ROOT, 'renderer', 'index.html'));
}

app.whenReady().then(() => {
  session.defaultSession.setPermissionCheckHandler((_wc, permission) => {
    return permission === 'media' || permission === 'microphone' || permission === 'audioCapture';
  });

  session.defaultSession.setPermissionRequestHandler((_wc, permission, callback) => {
    if (permission === 'media' || permission === 'microphone' || permission === 'audioCapture') {
      callback(true);
    } else {
      callback(false);
    }
  });

  createWindow();
  startBluetoothDaemon();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on('before-quit', () => {
  stopBluetoothDaemon();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

// Window controls
ipcMain.on('window:minimize', () => {
  if (mainWindow) mainWindow.minimize();
});

ipcMain.on('window:close', () => {
  if (mainWindow) mainWindow.close();
});

// Environment health check
ipcMain.handle('radio:check-env', async () => {
  const found = resolvePython();
  if (!found) {
    return {
      ok: false,
      error:
        'Nie znaleziono interpretera Python z biblioteką google-cloud-speech. Upewnij się, że Python 3 i google-cloud-speech są zainstalowane.',
    };
  }
  return {
    ...found.report,
    transcriptPath: TRANSCRIPT_PATH,
  };
});

// Open transkrypcja.txt
ipcMain.handle('radio:open-transcript', async () => {
  if (!fs.existsSync(TRANSCRIPT_PATH)) {
    return { ok: false, error: 'Plik transkrypcja.txt jeszcze nie istnieje.' };
  }
  const errMsg = await shell.openPath(TRANSCRIPT_PATH);
  return errMsg ? { ok: false, error: errMsg } : { ok: true };
});

// Transcribe audio via main.py
ipcMain.handle('radio:transcribe', async (event, payload) => {
  const found = resolvePython();
  if (!found) {
    return {
      ok: false,
      error:
        'Nie znaleziono interpretera Python z pakietem google-cloud-speech (wymaganym przez main.py).',
    };
  }

  const { audioData, extension = 'wav', language = 'pl-PL' } = payload || {};
  if (!audioData || !audioData.byteLength) {
    return { ok: false, error: 'Nagranie jest puste.' };
  }

  const safeExt = extension.replace(/[^a-z0-9]/gi, '') || 'wav';
  const tempInputPath = path.join(
    os.tmpdir(),
    `retro_radio_${Date.now()}_${process.pid}.${safeExt}`
  );

  try {
    fs.writeFileSync(tempInputPath, Buffer.from(audioData));
  } catch (err) {
    return { ok: false, error: `Nie udało się zapisać nagrania tymczasowego: ${err.message}` };
  }

  const sendStatus = (msg) => {
    if (!event.sender.isDestroyed()) {
      event.sender.send('radio:status', msg);
    }
  };

  sendStatus('Uruchamianie main.py...');

  return new Promise((resolve) => {
    const args = [
      ...found.candidate.args,
      MAIN_PY_PATH,
      '--input',
      tempInputPath,
      '--output',
      TRANSCRIPT_PATH,
      '--language',
      language,
      '--json',
    ];

    const child = spawn(found.candidate.cmd, args, {
      cwd: PROJECT_ROOT,
      windowsHide: true,
      env: {
        ...process.env,
        PYTHONUTF8: '1',
        PYTHONIOENCODING: 'utf-8',
      },
    });

    let stdoutBuffer = '';
    let stderrBuffer = '';
    let stderrLineCarry = '';

    child.stdout.setEncoding('utf-8');
    child.stderr.setEncoding('utf-8');

    child.stdout.on('data', (chunk) => {
      stdoutBuffer += chunk;
    });

    child.stderr.on('data', (chunk) => {
      stderrBuffer += chunk;
      stderrLineCarry += chunk;
      const lines = stderrLineCarry.split(/\r?\n/);
      stderrLineCarry = lines.pop() || '';
      for (const line of lines) {
        if (line.startsWith('STATUS:')) {
          sendStatus(line.slice(7).trim());
        }
      }
    });

    child.on('error', (err) => {
      cleanupTempFile(tempInputPath);
      resolve({
        ok: false,
        error: `Nie udało się uruchomić procesu Python: ${err.message}`,
      });
    });

    child.on('close', (code) => {
      cleanupTempFile(tempInputPath);

      const trimmedOut = stdoutBuffer.trim();
      const lastLine = trimmedOut.split(/\r?\n/).pop() || '';
      try {
        const parsed = JSON.parse(lastLine);
        if (parsed && typeof parsed.ok === 'boolean') {
          resolve(parsed);
          return;
        }
      } catch {
        // Fallback below
      }

      if (code === 0 && fs.existsSync(TRANSCRIPT_PATH)) {
        const transcript = fs.readFileSync(TRANSCRIPT_PATH, 'utf-8');
        resolve({
          ok: true,
          transcript,
          segments: transcript ? transcript.split('\n').length : 0,
          outputPath: TRANSCRIPT_PATH,
        });
        return;
      }

      resolve({
        ok: false,
        error:
          stderrBuffer.trim() ||
          trimmedOut ||
          `Proces main.py zakończył się kodem ${code}.`,
      });
    });
  });
});

function cleanupTempFile(filePath) {
  try {
    if (filePath && fs.existsSync(filePath)) {
      fs.unlinkSync(filePath);
    }
  } catch {
    // Ignore cleanup errors
  }
}

// =========================================================
// SECURITY AGENT (Ollama gemma4:e2b) & notatki.txt IPC
// =========================================================
ipcMain.handle('agent:check', async () => {
  const found = resolvePython();
  if (!found) {
    return {
      ok: false,
      error: 'Nie znaleziono interpretera Python do uruchomienia agenta bezpieczeństwa.',
    };
  }
  try {
    const out = execFileSync(
      found.candidate.cmd,
      [...found.candidate.args, AGENT_PY_PATH, '--notes', NOTES_PATH, '--check'],
      {
        cwd: PROJECT_ROOT,
        encoding: 'utf-8',
        timeout: 10000,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
      }
    );
    return JSON.parse(out.trim().split('\n').pop());
  } catch (err) {
    return {
      ok: false,
      error: `Błąd sprawdzania agenta Ollama: ${err.message}`,
    };
  }
});

ipcMain.handle('agent:analyze', async (event, payload) => {
  const found = resolvePython();
  if (!found) {
    return {
      ok: false,
      error: 'Nie znaleziono interpretera Python do uruchomienia agenta bezpieczeństwa.',
    };
  }

  const text = (payload && typeof payload.text === 'string' ? payload.text : '').trim();
  if (!text) {
    return {
      ok: true,
      isSecurityRelevant: false,
      noteAdded: false,
      severity: 'BRAK',
      category: null,
      verdict: 'Brak tekstu transkrypcji do analizy bezpieczeństwa.',
      toolCalls: [],
      steps: 0,
      notesPath: NOTES_PATH,
      notesContent: fs.existsSync(NOTES_PATH) ? fs.readFileSync(NOTES_PATH, 'utf-8') : '',
    };
  }

  const tempTranscriptPath = path.join(
    os.tmpdir(),
    `retro_radio_agent_${Date.now()}_${process.pid}.txt`
  );

  try {
    fs.writeFileSync(tempTranscriptPath, text, 'utf-8');
  } catch (err) {
    return { ok: false, error: `Nie udało się zapisać pliku tymczasowego: ${err.message}` };
  }

  const sendStatus = (msg) => {
    if (!event.sender.isDestroyed()) {
      event.sender.send('agent:status', msg);
    }
  };

  sendStatus('Uruchamianie agenta bezpieczeństwa (gemma4:e2b)...');

  return new Promise((resolve) => {
    const args = [
      ...found.candidate.args,
      AGENT_PY_PATH,
      '--input',
      tempTranscriptPath,
      '--notes',
      NOTES_PATH,
      '--json',
    ];

    const child = spawn(found.candidate.cmd, args, {
      cwd: PROJECT_ROOT,
      windowsHide: true,
      env: {
        ...process.env,
        PYTHONUTF8: '1',
        PYTHONIOENCODING: 'utf-8',
      },
    });

    let stdoutBuffer = '';
    let stderrBuffer = '';
    let stderrLineCarry = '';

    child.stdout.setEncoding('utf-8');
    child.stderr.setEncoding('utf-8');

    child.stdout.on('data', (chunk) => {
      stdoutBuffer += chunk;
    });

    child.stderr.on('data', (chunk) => {
      stderrBuffer += chunk;
      stderrLineCarry += chunk;
      const lines = stderrLineCarry.split(/\r?\n/);
      stderrLineCarry = lines.pop() || '';
      for (const line of lines) {
        if (line.startsWith('STATUS:')) {
          sendStatus(line.slice(7).trim());
        }
      }
    });

    child.on('error', (err) => {
      cleanupTempFile(tempTranscriptPath);
      resolve({
        ok: false,
        error: `Nie udało się uruchomić agenta: ${err.message}`,
      });
    });

    child.on('close', (code) => {
      cleanupTempFile(tempTranscriptPath);
      const trimmedOut = stdoutBuffer.trim();
      const lastLine = trimmedOut.split(/\r?\n/).pop() || '';
      try {
        const parsed = JSON.parse(lastLine);
        if (parsed && typeof parsed.ok === 'boolean') {
          resolve(parsed);
          return;
        }
      } catch {
        // Fallback error below
      }

      resolve({
        ok: false,
        error:
          stderrBuffer.trim() ||
          trimmedOut ||
          `Agent zakończył pracę z kodem ${code}.`,
      });
    });
  });
});

ipcMain.handle('notes:read', async () => {
  try {
    const exists = fs.existsSync(NOTES_PATH);
    const content = exists ? fs.readFileSync(NOTES_PATH, 'utf-8') : '';
    return { ok: true, exists, content, path: NOTES_PATH };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

ipcMain.handle('notes:open', async () => {
  if (!fs.existsSync(NOTES_PATH)) {
    return {
      ok: false,
      error: 'Plik notatki.txt jeszcze nie istnieje (agent nie zapisał jeszcze żadnego alarmu).',
    };
  }
  const errMsg = await shell.openPath(NOTES_PATH);
  return errMsg ? { ok: false, error: errMsg } : { ok: true };
});

// =========================================================
// WI-FI STATUS CHECK (Windows netsh wlan + fallback)
// =========================================================
function parseNetshWlanOutput(stdout) {
  const stateMatch = stdout.match(/^\s*(?:State|Stan)\s*:\s*(.+)$/im);
  const ssidMatch = stdout.match(/^\s*SSID\s*:\s*(.+)$/im);
  const signalMatch = stdout.match(/^\s*(?:Signal|Sygnał)\s*:\s*(.+)$/im);

  const rawState = stateMatch ? stateMatch[1].trim().toLowerCase() : '';
  const connected =
    rawState === 'connected' ||
    rawState.startsWith('połącz') ||
    rawState.startsWith('polacz');

  return {
    connected,
    state: stateMatch ? stateMatch[1].trim() : 'disconnected',
    ssid: ssidMatch ? ssidMatch[1].trim() : null,
    signal: signalMatch ? signalMatch[1].trim() : null,
  };
}

function checkWifiStatus() {
  if (process.platform === 'win32') {
    return new Promise((resolve) => {
      execFile(
        'netsh',
        ['wlan', 'show', 'interfaces'],
        { encoding: 'utf-8', timeout: 3000, windowsHide: true },
        (err, stdout) => {
          if (err || !stdout) {
            resolve({ connected: false, state: 'unavailable', ssid: null, signal: null });
            return;
          }
          resolve(parseNetshWlanOutput(stdout));
        }
      );
    });
  }

  // Fallback for non-Windows platforms
  const nets = os.networkInterfaces();
  for (const [name, addrs] of Object.entries(nets)) {
    if (!/(wi-?fi|wlan|wl|en0)/i.test(name)) continue;
    if ((addrs || []).some((a) => !a.internal && a.family === 'IPv4')) {
      return Promise.resolve({ connected: true, state: 'connected', ssid: name, signal: null });
    }
  }
  return Promise.resolve({ connected: false, state: 'disconnected', ssid: null, signal: null });
}

ipcMain.handle('system:check-wifi', async () => {
  return checkWifiStatus();
});

// =========================================================
// BLUETOOTH BLE DAEMON (OFFLINE ANDROID THREAT ALERTS)
// =========================================================
function startBluetoothDaemon() {
  if (btDaemonProcess && !btDaemonProcess.killed) return;
  const found = resolvePython();
  if (!found || !fs.existsSync(BT_BRIDGE_PY_PATH)) return;

  try {
    btDaemonProcess = spawn(
      found.candidate.cmd,
      [...found.candidate.args, BT_BRIDGE_PY_PATH, '--daemon'],
      {
        cwd: PROJECT_ROOT,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        env: {
          ...process.env,
          PYTHONUTF8: '1',
          PYTHONIOENCODING: 'utf-8',
          RADIO_BT_PORT: String(BT_DAEMON_PORT),
        },
      }
    );
    btDaemonProcess.on('close', () => {
      btDaemonProcess = null;
    });
    btDaemonProcess.on('error', () => {
      btDaemonProcess = null;
    });
  } catch {
    btDaemonProcess = null;
  }
}

function stopBluetoothDaemon() {
  if (btDaemonProcess && !btDaemonProcess.killed) {
    try {
      btDaemonProcess.kill('SIGTERM');
    } catch {
      // Ignore
    }
  }
  btDaemonProcess = null;
}

async function queryBluetoothDaemon(endpoint, method = 'GET', body = null) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const opts = {
      method,
      signal: controller.signal,
      headers: { 'Content-Type': 'application/json' },
    };
    if (body !== null) opts.body = JSON.stringify(body);
    const res = await fetch(`http://127.0.0.1:${BT_DAEMON_PORT}${endpoint}`, opts);
    return await res.json();
  } catch (err) {
    return {
      ok: false,
      daemonRunning: false,
      radio: { available: false, poweredOn: false },
      advertising: false,
      subscribedClients: 0,
      error: `Serwer Bluetooth nie odpowiada: ${err.message}`,
    };
  } finally {
    clearTimeout(timeout);
  }
}

ipcMain.handle('bt:status', async () => {
  if (!btDaemonProcess) startBluetoothDaemon();
  return queryBluetoothDaemon('/status', 'GET');
});

ipcMain.handle('bt:refresh', async () => {
  if (!btDaemonProcess) startBluetoothDaemon();
  return queryBluetoothDaemon('/refresh', 'GET');
});

ipcMain.handle('bt:test-push', async () => {
  if (!btDaemonProcess) startBluetoothDaemon();
  return queryBluetoothDaemon('/notify', 'POST', {
    id: `test-${Date.now()}`,
    sev: 'KRYTYCZNY',
    cat: 'Test Bluetooth',
    msg: 'Testowe powiadomienie zagrożenia z radia DIORA STT-74 (wysłane przez Bluetooth bez internetu).',
    quote: 'Test łączności offline Android BLE',
    ts: new Date().toLocaleString('pl-PL'),
  });
});

// =========================================================
// LINK QUEUE & OFFLINE SNAPSHOTS (via Ollama gemma4:e2b agent)
// =========================================================
ipcMain.handle('links:get-state', async () => {
  ensureSnapshotsDir(SNAPSHOTS_DIR);
  const queue = loadQueue(QUEUE_FILE_PATH);
  let changed = false;
  if (!snapshotCaptureInProgress) {
    for (const item of queue) {
      if (item.status === 'capturing') {
        item.status = 'pending';
        changed = true;
      }
    }
    if (changed) saveQueue(QUEUE_FILE_PATH, queue);
  }
  return {
    ok: true,
    queue,
    snapshots: listSavedSnapshots(SNAPSHOTS_DIR),
    snapshotsDir: SNAPSHOTS_DIR,
  };
});

ipcMain.handle('links:add', async (_event, payload) => {
  const normalized = normalizeUrl(payload && payload.url);
  if (!normalized) {
    return { ok: false, error: 'Podaj poprawny adres strony (np. https://example.com).' };
  }

  const queue = loadQueue(QUEUE_FILE_PATH);
  const existing = queue.find(
    (item) => item.url.toLowerCase() === normalized.toLowerCase() && item.status === 'pending'
  );
  if (existing) {
    return { ok: false, error: 'Ten link znajduje się już w kolejce oczekujących.' };
  }

  const entry = {
    id: crypto.randomUUID(),
    url: normalized,
    status: 'pending',
    addedAt: new Date().toISOString(),
    snapshotPath: null,
    title: null,
    error: null,
  };

  queue.push(entry);
  saveQueue(QUEUE_FILE_PATH, queue);
  return { ok: true, entry, queue };
});

ipcMain.handle('links:remove', async (_event, payload) => {
  const id = payload && payload.id;
  const queue = loadQueue(QUEUE_FILE_PATH).filter((item) => item.id !== id);
  saveQueue(QUEUE_FILE_PATH, queue);
  return { ok: true, queue };
});

ipcMain.handle('snapshots:open-file', async (_event, payload) => {
  const filePath = payload && payload.htmlPath;
  if (!filePath || !fs.existsSync(filePath)) {
    return { ok: false, error: 'Plik snapshotu nie istnieje na dysku.' };
  }
  const errMsg = await shell.openPath(filePath);
  return errMsg ? { ok: false, error: errMsg } : { ok: true };
});

ipcMain.handle('snapshots:open-folder', async () => {
  ensureSnapshotsDir(SNAPSHOTS_DIR);
  const errMsg = await shell.openPath(SNAPSHOTS_DIR);
  return errMsg ? { ok: false, error: errMsg } : { ok: true };
});

ipcMain.handle('links:capture-queue', async (event, payload) => {
  if (snapshotCaptureInProgress) {
    return { ok: false, error: 'Agent już pobiera snapshoty z kolejki.' };
  }

  const found = resolvePython();
  if (!found) {
    return {
      ok: false,
      error: 'Nie znaleziono interpretera Python do uruchomienia agenta snapshotów.',
    };
  }

  const queue = loadQueue(QUEUE_FILE_PATH);
  let repairedStale = false;
  for (const item of queue) {
    if (item.status === 'capturing') {
      item.status = 'pending';
      repairedStale = true;
    }
  }
  if (repairedStale) saveQueue(QUEUE_FILE_PATH, queue);

  const pendingItems = queue.filter((item) => item.status === 'pending' || item.status === 'error');
  if (pendingItems.length === 0) {
    return {
      ok: true,
      skipped: true,
      verdict: 'Brak oczekujących linków w kolejce.',
      queue,
      snapshots: listSavedSnapshots(SNAPSHOTS_DIR),
    };
  }

  const waitSeconds = Math.max(10, Math.min(15, Number(payload && payload.waitSeconds) || 12));
  snapshotCaptureInProgress = true;
  ensureSnapshotsDir(SNAPSHOTS_DIR);

  const sendAgentStatus = (msg) => {
    if (!event.sender.isDestroyed()) {
      event.sender.send('agent:status', msg);
    }
  };
  const sendSnapshotProgress = (update) => {
    if (!event.sender.isDestroyed()) {
      event.sender.send('snapshots:progress', update);
    }
  };

  const tempQueuePath = path.join(
    os.tmpdir(),
    `retro_radio_links_${Date.now()}_${process.pid}.json`
  );
  fs.writeFileSync(
    tempQueuePath,
    JSON.stringify({ urls: pendingItems.map((i) => i.url) }, null, 2),
    'utf-8'
  );

  let bridge = null;
  try {
    bridge = await startSnapshotBridge({
      snapshotsDir: SNAPSHOTS_DIR,
      onUrlStart: (url, waitSec) => {
        const norm = normalizeUrl(url) || url;
        const current = loadQueue(QUEUE_FILE_PATH);
        const item = current.find(
          (q) => (normalizeUrl(q.url) || q.url) === norm && q.status !== 'done'
        );
        if (item) {
          item.status = 'capturing';
          item.error = null;
          saveQueue(QUEUE_FILE_PATH, current);
        }
        sendSnapshotProgress({
          type: 'url-start',
          url: norm,
          waitSeconds: waitSec,
          queue: current,
        });
      },
      onUrlDone: (url, snapshot) => {
        const norm = normalizeUrl(url) || url;
        const current = loadQueue(QUEUE_FILE_PATH);
        const item = current.find(
          (q) => (normalizeUrl(q.url) || q.url) === norm && q.status !== 'done'
        );
        if (item) {
          item.status = 'done';
          item.snapshotPath = snapshot.htmlPath;
          item.title = snapshot.title;
          item.capturedAt = snapshot.capturedAt;
          item.error = null;
          saveQueue(QUEUE_FILE_PATH, current);
        }
        sendSnapshotProgress({
          type: 'url-done',
          url: norm,
          snapshot,
          queue: current,
          snapshots: listSavedSnapshots(SNAPSHOTS_DIR),
        });
      },
      onUrlError: (url, errMsg) => {
        const norm = normalizeUrl(url) || url;
        const current = loadQueue(QUEUE_FILE_PATH);
        const item = current.find(
          (q) => (normalizeUrl(q.url) || q.url) === norm && q.status !== 'done'
        );
        if (item) {
          item.status = 'error';
          item.error = errMsg;
          saveQueue(QUEUE_FILE_PATH, current);
        }
        sendSnapshotProgress({
          type: 'url-error',
          url: norm,
          error: errMsg,
          queue: current,
        });
      },
      onProgress: (msg) => {
        sendAgentStatus(msg);
      },
    });

    sendAgentStatus(`Uruchamianie agenta (gemma4:e2b) do pobrania ${pendingItems.length} snapshotów...`);

    const agentResult = await new Promise((resolve) => {
      const args = [
        ...found.candidate.args,
        AGENT_PY_PATH,
        '--mode',
        'snapshots',
        '--input',
        tempQueuePath,
        '--notes',
        NOTES_PATH,
        '--snapshots-dir',
        SNAPSHOTS_DIR,
        '--wait-seconds',
        String(waitSeconds),
        '--bridge-url',
        bridge.url,
        '--bridge-token',
        bridge.token,
        '--json',
      ];

      const child = spawn(found.candidate.cmd, args, {
        cwd: PROJECT_ROOT,
        windowsHide: true,
        env: {
          ...process.env,
          PYTHONUTF8: '1',
          PYTHONIOENCODING: 'utf-8',
        },
      });

      let stdoutBuffer = '';
      let stderrBuffer = '';
      let stderrCarry = '';
      let settled = false;

      const finish = (res) => {
        if (settled) return;
        settled = true;
        clearTimeout(killTimer);
        resolve(res);
      };

      // Hard safety timeout so a dropped Wi-Fi mid-capture can never freeze future captures
      const maxDurationMs = Math.max(90000, pendingItems.length * (waitSeconds + 60) * 1000 + 45000);
      const killTimer = setTimeout(() => {
        try {
          child.kill('SIGTERM');
        } catch {
          // Ignore
        }
        finish({
          ok: false,
          error: 'Przekroczono maksymalny czas pobierania snapshotów (sprawdź połączenie Wi-Fi).',
        });
      }, maxDurationMs);

      child.stdout.setEncoding('utf-8');
      child.stderr.setEncoding('utf-8');

      child.stdout.on('data', (chunk) => {
        stdoutBuffer += chunk;
      });

      child.stderr.on('data', (chunk) => {
        stderrBuffer += chunk;
        stderrCarry += chunk;
        const lines = stderrCarry.split(/\r?\n/);
        stderrCarry = lines.pop() || '';
        for (const line of lines) {
          if (line.startsWith('STATUS:')) {
            sendAgentStatus(line.slice(7).trim());
          }
        }
      });

      child.on('error', (err) => {
        finish({
          ok: false,
          error: `Nie udało się uruchomić agenta snapshotów: ${err.message}`,
        });
      });

      child.on('close', (code) => {
        const trimmedOut = stdoutBuffer.trim();
        const lastLine = trimmedOut.split(/\r?\n/).pop() || '';
        try {
          const parsed = JSON.parse(lastLine);
          if (parsed && typeof parsed.ok === 'boolean') {
            finish(parsed);
            return;
          }
        } catch {
          // Fallback below
        }
        finish({
          ok: false,
          error:
            stderrBuffer.trim() ||
            trimmedOut ||
            `Agent snapshotów zakończył pracę z kodem ${code}.`,
        });
      });
    });

    return {
      ...agentResult,
      queue: loadQueue(QUEUE_FILE_PATH),
      snapshots: listSavedSnapshots(SNAPSHOTS_DIR),
      snapshotsDir: SNAPSHOTS_DIR,
    };
  } finally {
    snapshotCaptureInProgress = false;
    cleanupTempFile(tempQueuePath);
    if (bridge) {
      await bridge.close().catch(() => {});
    }
  }
});
