const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');

const PROJECT_ROOT = path.resolve(__dirname, '..');
const AGENT_DIR = path.join(PROJECT_ROOT, 'security_agent');
const ACP_SERVER_PATH = path.join(AGENT_DIR, 'acp_server.py');
const MCP_SERVER_PATH = path.join(AGENT_DIR, 'mcp_server.py');

const ROOT_ACP_PATH = path.join(PROJECT_ROOT, 'acp.json');
const INTERNAL_ACP_PATH = path.join(AGENT_DIR, 'acp.json');
const INTERNAL_MCP_PATH = path.join(AGENT_DIR, 'mcp.json');
const JETBRAINS_ACP_PATH = path.join(os.homedir(), '.jetbrains', 'acp.json');

const AGENT_DISPLAY_NAME = 'Radio Security Agent (gemma4:e2b)';
const MODEL_NAME = process.env.OLLAMA_MODEL || 'gemma4:e2b';

function gatherPythonCandidates() {
  const list = [];
  const seen = new Set();
  const add = (p) => {
    if (!p) return;
    const norm = path.normalize(p);
    if (seen.has(norm.toLowerCase())) return;
    seen.add(norm.toLowerCase());
    list.push(norm);
  };

  if (process.env.PYTHON_PATH) add(process.env.PYTHON_PATH);

  // Project virtual environments first
  add(path.join(PROJECT_ROOT, '.venv', 'Scripts', 'python.exe'));
  add(path.join(PROJECT_ROOT, 'venv', 'Scripts', 'python.exe'));
  add(path.join(PROJECT_ROOT, '.venv', 'bin', 'python'));
  add(path.join(PROJECT_ROOT, 'venv', 'bin', 'python'));

  // Standard Windows Python installs (%LOCALAPPDATA%\Programs\Python\Python3*\python.exe)
  if (process.platform === 'win32' && process.env.LOCALAPPDATA) {
    const pyBase = path.join(process.env.LOCALAPPDATA, 'Programs', 'Python');
    if (fs.existsSync(pyBase)) {
      try {
        const dirs = fs
          .readdirSync(pyBase)
          .filter((d) => /^Python3\d+$/i.test(d))
          .sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
        for (const d of dirs) {
          add(path.join(pyBase, d, 'python.exe'));
        }
      } catch {
        // Ignore
      }
    }
  }

  // Derive python.exe from Scripts directories present in PATH
  if (process.platform === 'win32' && process.env.PATH) {
    for (const seg of process.env.PATH.split(';')) {
      const cleaned = seg.trim().replace(/^"|"$/g, '');
      if (/\\Scripts\\?$/i.test(cleaned)) {
        add(path.join(path.dirname(cleaned), 'python.exe'));
      }
    }
  }

  // Check executables on PATH via where/which
  for (const bin of ['python', 'python3']) {
    try {
      const cmd = process.platform === 'win32' ? 'where.exe' : 'which';
      const out = execFileSync(cmd, [bin], {
        encoding: 'utf-8',
        stdio: ['ignore', 'pipe', 'ignore'],
        timeout: 3000,
      });
      for (const line of out.split(/\r?\n/)) {
        const trimmed = line.trim();
        if (trimmed && !/WindowsApps\\python/i.test(trimmed)) {
          add(trimmed);
        }
      }
    } catch {
      // Ignore
    }
  }

  return list.filter((p) => fs.existsSync(p));
}

function testPython(pyExe, requireModules) {
  try {
    const checkCode = requireModules
      ? 'import ollama, mcp; print("OK")'
      : 'import sys; print(sys.executable)';
    const out = execFileSync(pyExe, ['-c', checkCode], {
      encoding: 'utf-8',
      stdio: ['ignore', 'pipe', 'ignore'],
      timeout: 5000,
      windowsHide: true,
    });
    return out.trim().length > 0;
  } catch {
    return false;
  }
}

function detectPythonExecutable() {
  const candidates = gatherPythonCandidates();
  for (const exe of candidates) {
    if (testPython(exe, true)) {
      return { executable: exe, hasModules: true };
    }
  }
  for (const exe of candidates) {
    if (testPython(exe, false)) {
      return { executable: exe, hasModules: false };
    }
  }
  return {
    executable:
      process.platform === 'win32'
        ? path.join(PROJECT_ROOT, '.venv', 'Scripts', 'python.exe')
        : path.join(PROJECT_ROOT, '.venv', 'bin', 'python'),
    hasModules: false,
  };
}

function buildConfigs(pythonExecutable) {
  const sharedEnv = {
    PYTHONUTF8: '1',
    PYTHONIOENCODING: 'utf-8',
    RADIO_PROJECT_DIR: PROJECT_ROOT,
    OLLAMA_MODEL: MODEL_NAME,
  };

  const mcpServerDef = {
    command: pythonExecutable,
    args: [MCP_SERVER_PATH],
    env: sharedEnv,
  };

  const agentServerDef = {
    command: pythonExecutable,
    args: [ACP_SERVER_PATH],
    env: sharedEnv,
    mcpServers: {
      'radio-security-agent': mcpServerDef,
    },
  };

  const acpConfig = {
    default_mcp_settings: {
      use_custom_mcp: true,
      use_idea_mcp: true,
    },
    agent_servers: {
      [AGENT_DISPLAY_NAME]: agentServerDef,
    },
  };

  const mcpConfig = {
    mcpServers: {
      'radio-security-agent': mcpServerDef,
    },
  };

  return { acpConfig, mcpConfig, agentServerDef };
}

function writeJson(filePath, data) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, JSON.stringify(data, null, 2) + '\n', 'utf-8');
}

function mergeIntoJetBrainsGlobal(agentServerDef) {
  let existing = {
    default_mcp_settings: {
      use_custom_mcp: true,
      use_idea_mcp: true,
    },
    agent_servers: {},
  };

  if (fs.existsSync(JETBRAINS_ACP_PATH)) {
    try {
      const parsed = JSON.parse(fs.readFileSync(JETBRAINS_ACP_PATH, 'utf-8'));
      if (parsed && typeof parsed === 'object') {
        existing = {
          ...parsed,
          default_mcp_settings: {
            use_custom_mcp: true,
            use_idea_mcp: true,
            ...(parsed.default_mcp_settings || {}),
          },
          agent_servers: {
            ...(parsed.agent_servers || {}),
          },
        };
      }
    } catch (err) {
      console.warn(`Uwaga: nie udało się odczytać istniejącego ${JETBRAINS_ACP_PATH}: ${err.message}`);
    }
  }

  existing.agent_servers[AGENT_DISPLAY_NAME] = agentServerDef;
  writeJson(JETBRAINS_ACP_PATH, existing);
}

function main() {
  const args = new Set(process.argv.slice(2));
  const shouldInstallGlobal = args.has('--install');

  const { executable, hasModules } = detectPythonExecutable();
  const { acpConfig, mcpConfig, agentServerDef } = buildConfigs(executable);

  writeJson(ROOT_ACP_PATH, acpConfig);
  writeJson(INTERNAL_ACP_PATH, acpConfig);
  writeJson(INTERNAL_MCP_PATH, mcpConfig);

  console.log(`Wykryty folder projektu : ${PROJECT_ROOT}`);
  console.log(`Wykryty Python          : ${executable}${hasModules ? ' (ollama + mcp OK)' : ' (uwaga: sprawdź instalację pakietów ollama i mcp)'}`);
  console.log(`Zaktualizowano          : ${ROOT_ACP_PATH}`);
  console.log(`Zaktualizowano          : ${INTERNAL_ACP_PATH}`);
  console.log(`Zaktualizowano          : ${INTERNAL_MCP_PATH}`);

  if (shouldInstallGlobal) {
    mergeIntoJetBrainsGlobal(agentServerDef);
    console.log(`Zainstalowano globalnie : ${JETBRAINS_ACP_PATH}`);
  } else {
    console.log(`\nAby skopiować/scalić automatycznie do globalnego JetBrains (~/.jetbrains/acp.json), uruchom:`);
    console.log(`  npm run setup:acp:install`);
  }
}

main();
