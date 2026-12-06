const { BrowserWindow } = require('electron');
const http = require('http');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const DESKTOP_USER_AGENT =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36';

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function withTimeout(promise, ms, label = 'Timeout') {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`${label} (${ms}ms)`)), ms);
    Promise.resolve(promise).then(
      (val) => {
        clearTimeout(timer);
        resolve(val);
      },
      (err) => {
        clearTimeout(timer);
        reject(err);
      }
    );
  });
}

function formatTimestampForFolder(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  return [
    date.getFullYear(),
    '-',
    pad(date.getMonth() + 1),
    '-',
    pad(date.getDate()),
    '_',
    pad(date.getHours()),
    '-',
    pad(date.getMinutes()),
    '-',
    pad(date.getSeconds()),
  ].join('');
}

function formatTimestampReadable(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function slugifyUrl(rawUrl) {
  try {
    const u = new URL(rawUrl);
    const host = u.hostname.replace(/^www\./i, '');
    const p = u.pathname.replace(/^\/+|\/+$/g, '').replace(/\//g, '_');
    const combined = p ? `${host}_${p}` : host;
    return (
      combined
        .replace(/[^a-zA-Z0-9_-]+/g, '-')
        .replace(/^-+|-+$/g, '')
        .slice(0, 56)
        .toLowerCase() || 'strona'
    );
  } catch {
    return 'strona';
  }
}

function normalizeUrl(rawUrl) {
  const trimmed = String(rawUrl || '').trim();
  if (!trimmed) return null;
  const withProto = /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  try {
    const parsed = new URL(withProto);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return null;
    }
    return parsed.href;
  } catch {
    return null;
  }
}

function ensureSnapshotsDir(snapshotsDir) {
  fs.mkdirSync(snapshotsDir, { recursive: true });
}

function loadQueue(queueFilePath) {
  try {
    if (!fs.existsSync(queueFilePath)) return [];
    const data = JSON.parse(fs.readFileSync(queueFilePath, 'utf-8'));
    return Array.isArray(data) ? data : [];
  } catch {
    return [];
  }
}

function saveQueue(queueFilePath, queue) {
  fs.mkdirSync(path.dirname(queueFilePath), { recursive: true });
  fs.writeFileSync(queueFilePath, JSON.stringify(queue, null, 2), 'utf-8');
}

function listSavedSnapshots(snapshotsDir) {
  if (!fs.existsSync(snapshotsDir)) return [];
  const results = [];
  let entries = [];
  try {
    entries = fs.readdirSync(snapshotsDir, { withFileTypes: true });
  } catch {
    return [];
  }

  for (const ent of entries) {
    if (!ent.isDirectory()) continue;
    const metaPath = path.join(snapshotsDir, ent.name, 'meta.json');
    if (!fs.existsSync(metaPath)) continue;
    try {
      const meta = JSON.parse(fs.readFileSync(metaPath, 'utf-8'));
      if (meta && meta.htmlPath && fs.existsSync(meta.htmlPath)) {
        results.push(meta);
      }
    } catch {
      // Ignore corrupt meta files
    }
  }

  results.sort((a, b) => String(b.capturedAt || '').localeCompare(String(a.capturedAt || '')));
  return results;
}

function guessScriptFileName(rawUrl, index) {
  let base = 'script';
  try {
    const parsed = new URL(rawUrl);
    const rawBase = path.basename(parsed.pathname, path.extname(parsed.pathname));
    const cleaned = rawBase.replace(/[^a-zA-Z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 32);
    if (cleaned) base = cleaned;
  } catch {
    // Ignore
  }
  return `js_${String(index).padStart(3, '0')}_${base}.js`;
}

function guessExtensionFromContentType(contentType, rawUrl) {
  const ct = String(contentType || '').toLowerCase();
  if (ct.includes('image/webp')) return '.webp';
  if (ct.includes('image/png')) return '.png';
  if (ct.includes('image/jpeg') || ct.includes('image/jpg')) return '.jpg';
  if (ct.includes('image/gif')) return '.gif';
  if (ct.includes('image/svg')) return '.svg';
  if (ct.includes('image/avif')) return '.avif';
  if (ct.includes('image/x-icon') || ct.includes('image/vnd.microsoft.icon')) return '.ico';
  try {
    const ext = path.extname(new URL(rawUrl).pathname).toLowerCase();
    if (/^\.(png|jpe?g|webp|gif|svg|avif|ico)$/i.test(ext)) return ext;
  } catch {
    // Ignore
  }
  return '.bin';
}

function rewriteCssUrls(cssText, cssBaseUrl) {
  if (!cssText) return '';
  return cssText.replace(/url\(\s*(['"]?)([^'")]+)\1\s*\)/gi, (full, quote, assetRef) => {
    const ref = String(assetRef || '').trim();
    if (!ref || ref.startsWith('data:') || ref.startsWith('#') || ref.startsWith('blob:')) {
      return full;
    }
    try {
      const abs = new URL(ref, cssBaseUrl).href;
      return `url("${abs}")`;
    } catch {
      return full;
    }
  });
}

async function fetchWithTimeout(url, timeoutMs = 4500, referer = undefined) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const headers = {
      'User-Agent': DESKTOP_USER_AGENT,
      Accept: '*/*',
    };
    if (referer) headers.Referer = referer;
    const res = await fetch(url, {
      signal: controller.signal,
      redirect: 'follow',
      headers,
    });
    if (!res.ok) return null;
    return res;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

async function runPool(items, concurrency, worker, deadlineMs) {
  const results = [];
  let idx = 0;

  async function next() {
    while (idx < items.length) {
      if (Date.now() > deadlineMs) return;
      const current = items[idx++];
      try {
        results.push(await worker(current));
      } catch {
        // Ignore individual asset failure
      }
    }
  }

  const runners = Array.from({ length: Math.min(concurrency, items.length) }, () => next());
  await Promise.all(runners);
  return results;
}

/**
 * Loads a URL in a hidden Chromium BrowserWindow, waits waitSeconds (10-15s) after load
 * so dynamic JS/CSS/images render completely, then extracts rendered HTML + all CSS stylesheets
 * (both inline/CSSOM and cross-origin external sheets) + local copies of page images.
 * Every step has a strict timeout so heavy ad-filled pages (like onet.pl) NEVER hang.
 */
async function captureWebpageSnapshot({ url, waitSeconds = 12, snapshotsDir, onProgress }) {
  const normalizedUrl = normalizeUrl(url);
  if (!normalizedUrl) {
    throw new Error(`Nieprawidłowy adres URL: ${url}`);
  }

  const clampedWait = Math.max(10, Math.min(15, Number(waitSeconds) || 12));
  ensureSnapshotsDir(snapshotsDir);

  const now = new Date();
  const folderName = `${formatTimestampForFolder(now)}_${slugifyUrl(normalizedUrl)}`;
  const targetDir = path.join(snapshotsDir, folderName);
  const assetsDir = path.join(targetDir, 'snapshot_files');
  fs.mkdirSync(assetsDir, { recursive: true });
  const htmlPath = path.join(targetDir, 'snapshot.html');

  const win = new BrowserWindow({
    width: 1366,
    height: 900,
    show: false,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      backgroundThrottling: false,
      partition: 'persist:radio-snapshots',
    },
  });

  win.webContents.setAudioMuted(true);
  win.webContents.setUserAgent(DESKTOP_USER_AGENT);

  const report = (msg) => {
    if (typeof onProgress === 'function') onProgress(msg);
  };

  try {
    report(`Otwieranie strony: ${normalizedUrl}`);

    // Wait for initial load (did-finish-load or dom-ready fallback, capped at 18s)
    await new Promise((resolve, reject) => {
      let settled = false;
      let sawDomReady = false;
      const done = (err) => {
        if (settled) return;
        settled = true;
        clearTimeout(loadTimer);
        if (err) reject(err);
        else resolve();
      };

      const loadTimer = setTimeout(() => done(null), 18000);

      win.webContents.once('dom-ready', () => {
        sawDomReady = true;
      });
      win.webContents.once('did-finish-load', () => done(null));
      win.webContents.once('did-fail-load', (_ev, errorCode, errorDescription, _validatedURL, isMainFrame) => {
        if (isMainFrame && errorCode !== -3 && !sawDomReady) {
          done(new Error(`Błąd ładowania strony (${errorCode}): ${errorDescription}`));
        }
      });

      win.loadURL(normalizedUrl).catch((err) => {
        if (err && err.code === 'ERR_ABORTED') return;
        if (!sawDomReady) done(err);
      });
    });

    // Wait 10-15 seconds so SPA/JS/CSS/lazy images settle completely,
    // while automatically accepting/dismissing RODO/cookie popups across all frames
    report(`Ładowanie zasobów i zamykanie banerów cookies (${clampedWait}s): ${normalizedUrl}`);

    const dismissCookiesScript = `(() => {
      const clickEl = (el) => {
        if (!el) return false;
        const rect = el.getBoundingClientRect ? el.getBoundingClientRect() : null;
        if (rect && rect.width === 0 && rect.height === 0) return false;
        try { el.click(); return true; } catch { return false; }
      };

      // 1. Known CMP / RODO accept-or-close button selectors (Onet, Didomi, OneTrust, Cookiebot, Quantcast, Usercentrics, Gov.pl, WP)
      const knownSelectors = [
        '.cmp-intro_acceptAll',
        'button[class*="cmp-intro_accept"]',
        '.cmp-button_button.cmp-intro_acceptAll',
        '#onetrust-accept-btn-handler',
        '#didomi-notice-agree-button',
        '#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll',
        '#CybotCookiebotDialogBodyButtonAccept',
        '.qc-cmp2-summary-buttons button[mode="primary"]',
        'button[data-testid="uc-accept-all-button"]',
        'button[data-role="accept-all"]',
        'button[id*="accept-all" i]',
        'button[class*="accept-all" i]',
        'button[class*="cookie-accept" i]',
        'button[class*="cookies-accept" i]',
        '.cookies-info button',
        '#cookies-info button',
        '.cookie-bar button',
        '.rodo-popup button'
      ];
      for (const sel of knownSelectors) {
        const el = document.querySelector(sel);
        if (clickEl(el)) return 'clicked:' + sel;
      }

      // 2. Collect clickable controls including open Shadow DOMs (e.g. #usercentrics-root)
      const collectButtons = (root, out = []) => {
        if (!root || !root.querySelectorAll) return out;
        root.querySelectorAll('button, [role="button"], a.btn, a[class*="button" i], input[type="button"], input[type="submit"]').forEach((el) => out.push(el));
        root.querySelectorAll('*').forEach((el) => {
          if (el.shadowRoot) collectButtons(el.shadowRoot, out);
        });
        return out;
      };

      const acceptPatterns = [
        /^przejd[zź]\\s+do\\s+serwisu$/i,
        /^akceptuj[eę]?(\\s+wszystkie|\\s+i\\s+przejd[zź].*|\\s+zgody)?$/i,
        /^zaakceptuj(\\s+wszystkie|\\s+i\\s+zamknij)?$/i,
        /^zgadzam\\s+si[eę]/i,
        /^wyra[zż]am\\s+zgod[eę]/i,
        /^zgoda$/i,
        /^rozumiem(\\s+i\\s+akceptuj[eę])?$/i,
        /^accept\\s*(all|cookies)?$/i,
        /^i\\s+agree$/i,
        /^agree\\s*(and\\s+continue|&\\s+close)?$/i,
        /^allow\\s+all$/i,
        /^got\\s+it$/i
      ];

      const cookieContextRe = /(cookie|ciasteczk|rodo|gdpr|prywatno|zgoda|consent|cmp)/i;
      const buttons = collectButtons(document);

      for (const btn of buttons) {
        const text = (btn.innerText || btn.textContent || btn.value || btn.getAttribute('aria-label') || '')
          .replace(/\\s+/g, ' ')
          .trim();
        if (!text || text.length > 60) continue;
        if (acceptPatterns.some((re) => re.test(text))) {
          if (clickEl(btn)) return 'clicked-text:' + text;
        }
        // "Zamknij" / "OK" only if inside a cookie/RODO dialog
        if (/^(zamknij|ok|close)$/i.test(text)) {
          let p = btn.parentElement;
          for (let depth = 0; p && depth < 6; depth++, p = p.parentElement) {
            const sig = (p.id || '') + ' ' + (typeof p.className === 'string' ? p.className : '') + ' ' + (p.innerText || '').slice(0, 200);
            if (cookieContextRe.test(sig)) {
              if (clickEl(btn)) return 'clicked-close:' + text;
              break;
            }
          }
        }
      }
      return null;
    })()`;

    const tryDismissCookiesInAllFrames = async () => {
      try {
        const frames = [win.webContents.mainFrame, ...(win.webContents.mainFrame.frames || [])];
        for (const frame of frames) {
          try {
            await withTimeout(frame.executeJavaScript(dismissCookiesScript, true), 1500);
          } catch {
            // Ignore cross-origin / detached frame errors
          }
        }
      } catch {
        // Ignore
      }
    };

    const firstChunk = Math.min(2, clampedWait);
    const secondChunk = Math.floor((clampedWait - firstChunk) * 0.4);
    const thirdChunk = Math.floor((clampedWait - firstChunk) * 0.35);
    const fourthChunk = Math.max(1, clampedWait - firstChunk - secondChunk - thirdChunk);

    await sleep(firstChunk * 1000);
    await tryDismissCookiesInAllFrames();

    await sleep(secondChunk * 1000);
    await tryDismissCookiesInAllFrames();

    try {
      await withTimeout(
        win.webContents.executeJavaScript(
          `window.scrollTo(0, Math.min(document.body ? document.body.scrollHeight * 0.35 : 0, 1400));`,
          true
        ),
        2500
      );
    } catch {
      // Ignore scroll error
    }

    await sleep(thirdChunk * 1000);

    try {
      await withTimeout(
        win.webContents.executeJavaScript(`window.scrollTo(0, 0);`, true),
        2500
      );
    } catch {
      // Ignore
    }

    await sleep(fourthChunk * 1000);
    await tryDismissCookiesInAllFrames();

    // Stop any lingering background network requests before serializing DOM
    try {
      win.webContents.stop();
    } catch {
      // Ignore
    }

    report(`Pobieranie wyrenderowanego DOM i CSS: ${normalizedUrl}`);

    // Extract rendered DOM, inline/accessible CSSOM rules, external CSS URLs, and image URLs
    const extracted = await withTimeout(
      win.webContents.executeJavaScript(
        `(() => {
          const baseHref = location.href;
          const title = (document.title || '').trim() || baseHref;

          // Collect CSS rules from accessible stylesheets & mark external sheets that need main-process fetch
          const collectedCssBlocks = [];
          const externalCssUrls = [];
          const seenCssUrls = new Set();

          for (const sheet of Array.from(document.styleSheets || [])) {
            const href = sheet.href || null;
            try {
              const rules = Array.from(sheet.cssRules || []).map((r) => r.cssText).join('\\n');
              if (rules.trim()) {
                collectedCssBlocks.push({ base: href || baseHref, css: rules });
                continue;
              }
            } catch {
              // Cross-origin stylesheet -> fetch in main process without CORS restriction
            }
            if (href && /^https?:/i.test(href) && !seenCssUrls.has(href)) {
              seenCssUrls.add(href);
              externalCssUrls.push(href);
            }
          }

          for (const sheet of Array.from(document.adoptedStyleSheets || [])) {
            try {
              const rules = Array.from(sheet.cssRules || []).map((r) => r.cssText).join('\\n');
              if (rules.trim()) {
                collectedCssBlocks.push({ base: baseHref, css: rules });
              }
            } catch {}
          }

          // Tag visible/real images with snapshot IDs so Node can download & rewrite them cleanly
          const imageList = [];
          const seenImg = new Map();
          const imgs = Array.from(document.querySelectorAll('img'));
          imgs.forEach((img) => {
            const rawSrc = img.currentSrc || img.getAttribute('src') || img.getAttribute('data-src') || '';
            if (!rawSrc || rawSrc.startsWith('data:') || rawSrc.startsWith('blob:')) return;
            let absUrl = '';
            try {
              absUrl = new URL(rawSrc, baseHref).href;
            } catch {
              return;
            }
            if (!/^https?:/i.test(absUrl)) return;
            let key = seenImg.get(absUrl);
            if (!key) {
              if (seenImg.size >= 120) return;
              key = 'snapimg_' + seenImg.size;
              seenImg.set(absUrl, key);
              imageList.push({ key, url: absUrl });
            }
            img.setAttribute('data-snap-img', key);
          });

          // Skip known CMP / cookie-consent wall scripts so opening snapshot.html on file://
          // never re-spawns an unclosable cookie modal (all normal site JS files are kept!)
          const cmpScriptRe = /(onetrust|otSDKStub|cookielaw|didomi|cookiebot|quantcast|usercentrics|fundingchoices|consentmanager|cmp[-_.]|\\\/cmp\\\/|gdpr[-_.]?cmp|ras-cmp|dl-cmp)/i;

          // Tag external <script src="..."> so Node can download & rewrite them to local snapshot_files/*.js
          const scriptList = [];
          const seenScripts = new Map();
          Array.from(document.querySelectorAll('script[src]')).forEach((sc) => {
            const rawSrc = sc.getAttribute('src') || '';
            if (!rawSrc || rawSrc.startsWith('data:') || rawSrc.startsWith('blob:')) return;
            let absUrl = '';
            try {
              absUrl = new URL(rawSrc, baseHref).href;
            } catch {
              return;
            }
            if (!/^https?:/i.test(absUrl)) return;
            if (cmpScriptRe.test(absUrl)) {
              sc.setAttribute('data-snap-remove-cmp', '1');
              return;
            }
            let key = seenScripts.get(absUrl);
            if (!key) {
              if (seenScripts.size >= 60) return;
              key = 'snapjs_' + seenScripts.size;
              seenScripts.set(absUrl, key);
              scriptList.push({ key, url: absUrl });
            }
            sc.setAttribute('data-snap-js', key);
          });

          // Remove any leftover cookie/RODO/CMP overlays and unlock page scrolling before cloning
          const cmpOverlaySelectors = [
            '#onetrust-consent-sdk',
            '[id*="onetrust" i]',
            '#didomi-host',
            '[id*="didomi" i]',
            '#CybotCookiebotDialog',
            '#CybotCookiebotDialogUnderlay',
            '[id*="cookiebot" i]',
            '#usercentrics-root',
            '[id*="usercentrics" i]',
            '.cmp-app',
            '[class*="cmp-app" i]',
            '.cmp-popup',
            '[class*="cmp-popup" i]',
            '[class*="cmp-intro" i]',
            '[class*="cmp-overlay" i]',
            '[class*="cmp-wrapper" i]',
            '.qc-cmp2-container',
            '#qc-cmp2-container',
            '#cmpbox',
            '#cmpbox2',
            '.fc-consent-root',
            '[class*="cookie-banner" i]',
            '[id*="cookie-banner" i]',
            '[class*="cookies-banner" i]',
            '[class*="cookie-notice" i]',
            '[id*="cookie-notice" i]',
            '[class*="cookie-modal" i]',
            '[class*="consent-modal" i]',
            '[class*="rodo-modal" i]',
            '[id*="rodo" i]'
          ];

          const isCookieOverlay = (el) => {
            if (!el || el === document.body || el === document.documentElement) return false;
            try {
              const st = window.getComputedStyle(el);
              if (st.position !== 'fixed' && st.position !== 'sticky') return false;
              const z = parseInt(st.zIndex, 10) || 0;
              if (z < 100) return false;
              const txt = (el.innerText || '').slice(0, 800);
              const sig = (el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '');
              return /(cookie|ciasteczk|rodo|gdpr|szanujemy twoj[aą] prywatno|zaufani partnerzy|consent|cmp)/i.test(sig + ' ' + txt);
            } catch {
              return false;
            }
          };

          // Mark leftover CMP/cookie overlays on live DOM so we can strip them from the clone cleanly
          const markedOverlays = [];
          for (const sel of cmpOverlaySelectors) {
            document.querySelectorAll(sel).forEach((el) => {
              el.setAttribute('data-snap-remove-cmp', '1');
              markedOverlays.push(el);
            });
          }
          document.querySelectorAll('div, section, aside, dialog, iframe').forEach((el) => {
            if (isCookieOverlay(el)) {
              el.setAttribute('data-snap-remove-cmp', '1');
              markedOverlays.push(el);
            }
          });

          // Clone document so we don't mutate live page during cleanup
          const clone = document.documentElement.cloneNode(true);

          // Remove marked cookie/RODO overlays & restore scrolling on html/body in the clone
          clone.querySelectorAll('[data-snap-remove-cmp="1"]').forEach((el) => el.remove());
          const cloneBody = clone.querySelector('body');
          clone.style.overflow = '';
          clone.style.position = '';
          if (cloneBody) {
            cloneBody.style.overflow = '';
            cloneBody.style.position = '';
            cloneBody.classList.remove('cmp-open', 'modal-open', 'no-scroll', 'didomi-popup-open');
          }
          markedOverlays.forEach((el) => el.removeAttribute('data-snap-remove-cmp'));

          // Remove preload hints and original stylesheet links (we inject complete offline CSS instead)
          // Keep <script> tags so downloaded local JS files and inline scripts are preserved!
          clone.querySelectorAll('link[rel="preload"], link[rel="modulepreload"], link[rel="stylesheet"]').forEach((el) => el.remove());

          // Remove SRI/CORS attributes on tagged scripts so file:// offline loading isn't blocked
          clone.querySelectorAll('script[data-snap-js]').forEach((el) => {
            el.removeAttribute('integrity');
            el.removeAttribute('crossorigin');
          });

          // Clean srcset/loading on tagged images so offline local src is used
          clone.querySelectorAll('img[data-snap-img]').forEach((el) => {
            el.removeAttribute('srcset');
            el.removeAttribute('loading');
          });
          clone.querySelectorAll('source[srcset]').forEach((el) => el.remove());

          return {
            title,
            finalUrl: baseHref,
            doctype: document.doctype ? '<!DOCTYPE ' + document.doctype.name + '>' : '<!DOCTYPE html>',
            html: clone.outerHTML,
            collectedCssBlocks,
            externalCssUrls,
            imageList,
            scriptList,
          };
        })()`,
        true
      ),
      10000,
      'Przekroczono czas odczytu DOM'
    );

    const finalUrl = extracted.finalUrl || normalizedUrl;
    const title = extracted.title || finalUrl;

    // Fetch cross-origin CSS files in parallel (bounded 12s budget)
    const cssFilesToInline = [];
    for (const block of extracted.collectedCssBlocks || []) {
      cssFilesToInline.push(rewriteCssUrls(block.css, block.base || finalUrl));
    }

    if ((extracted.externalCssUrls || []).length > 0) {
      report(`Pobieranie arkuszy CSS (${extracted.externalCssUrls.length})...`);
      const cssDeadline = Date.now() + 12000;
      await runPool(
        extracted.externalCssUrls.slice(0, 40),
        8,
        async (cssUrl) => {
          const res = await fetchWithTimeout(cssUrl, 4500, finalUrl);
          if (!res) return;
          const text = await res.text();
          if (text && text.trim()) {
            cssFilesToInline.push(rewriteCssUrls(text, cssUrl));
          }
        },
        cssDeadline
      );
    }

    // Download images locally into snapshot_files/ (bounded 14s budget, max 25MB)
    const imgKeyToRelPath = new Map();
    let totalImageBytes = 0;
    const MAX_TOTAL_IMAGE_BYTES = 25 * 1024 * 1024;
    let savedAssetsCount = 0;

    if ((extracted.imageList || []).length > 0) {
      report(`Zapisywanie grafik offline (${extracted.imageList.length})...`);
      const imgDeadline = Date.now() + 14000;
      let imgCounter = 0;
      await runPool(
        extracted.imageList,
        12,
        async (item) => {
          if (totalImageBytes >= MAX_TOTAL_IMAGE_BYTES) return;
          const res = await fetchWithTimeout(item.url, 3800, finalUrl);
          if (!res) return;
          const buf = Buffer.from(await res.arrayBuffer());
          if (!buf.length || buf.length > 4 * 1024 * 1024) return;
          totalImageBytes += buf.length;
          const ext = guessExtensionFromContentType(res.headers.get('content-type'), item.url);
          const fileName = `img_${String(++imgCounter).padStart(3, '0')}${ext}`;
          fs.writeFileSync(path.join(assetsDir, fileName), buf);
          imgKeyToRelPath.set(item.key, `./snapshot_files/${fileName}`);
          savedAssetsCount += 1;
        },
        imgDeadline
      );
    }

    // Download JS files locally into snapshot_files/ (bounded 12s budget, max 20MB)
    const jsKeyToRelPath = new Map();
    let totalJsBytes = 0;
    const MAX_TOTAL_JS_BYTES = 20 * 1024 * 1024;
    let savedJsCount = 0;

    if ((extracted.scriptList || []).length > 0) {
      report(`Zapisywanie plików JS offline (${extracted.scriptList.length})...`);
      const jsDeadline = Date.now() + 12000;
      let jsCounter = 0;
      await runPool(
        extracted.scriptList,
        10,
        async (item) => {
          if (totalJsBytes >= MAX_TOTAL_JS_BYTES) return;
          const res = await fetchWithTimeout(item.url, 4000, finalUrl);
          if (!res) return;
          const buf = Buffer.from(await res.arrayBuffer());
          if (!buf.length || buf.length > 5 * 1024 * 1024) return;
          totalJsBytes += buf.length;
          const fileName = guessScriptFileName(item.url, ++jsCounter);
          fs.writeFileSync(path.join(assetsDir, fileName), buf);
          jsKeyToRelPath.set(item.key, `./snapshot_files/${fileName}`);
          savedJsCount += 1;
          savedAssetsCount += 1;
        },
        jsDeadline
      );
    }

    // Save combined CSS both as local file in snapshot_files/styles.css AND inline in <head>
    const combinedCss = cssFilesToInline.join('\n\n/* --- next stylesheet --- */\n\n');
    if (combinedCss.trim()) {
      fs.writeFileSync(path.join(assetsDir, 'styles.css'), combinedCss, 'utf-8');
      savedAssetsCount += 1;
    }

    // Rewrite tagged <img data-snap-img="key"> to point to local ./snapshot_files/img_XXX
    let finalHtml = extracted.html || '<html><head></head><body></body></html>';
    finalHtml = finalHtml.replace(/<img\b[^>]*data-snap-img="([^"]+)"[^>]*>/gi, (tag, key) => {
      const localPath = imgKeyToRelPath.get(key);
      if (!localPath) return tag;
      if (/\bsrc=["'][^"']*["']/i.test(tag)) {
        return tag.replace(/\bsrc=["'][^"']*["']/i, `src="${localPath}"`);
      }
      return tag.replace('<img', `<img src="${localPath}"`);
    });

    // Rewrite tagged <script data-snap-js="key"> to point to local ./snapshot_files/js_XXX.js
    finalHtml = finalHtml.replace(/<script\b[^>]*data-snap-js="([^"]+)"[^>]*>/gi, (tag, key) => {
      const localPath = jsKeyToRelPath.get(key);
      if (!localPath) return tag;
      if (/\bsrc=["'][^"']*["']/i.test(tag)) {
        return tag.replace(/\bsrc=["'][^"']*["']/i, `src="${localPath}"`);
      }
      return tag.replace('<script', `<script src="${localPath}"`);
    });

    // Inject offline stylesheet + UTF-8 meta + cookie-overlay suppression CSS & offline guard into <head>
    const safeCssForStyleTag = combinedCss.replace(/<\/style/gi, '<\\/style');
    const offlineCleanupCss = `
      html, body { overflow: auto !important; position: static !important; }
      #onetrust-consent-sdk, [id*="onetrust" i], #didomi-host, [id*="didomi" i],
      #CybotCookiebotDialog, #CybotCookiebotDialogUnderlay, [id*="cookiebot" i],
      #usercentrics-root, [id*="usercentrics" i], .cmp-app, [class*="cmp-app" i],
      .cmp-popup, [class*="cmp-popup" i], [class*="cmp-intro" i], [class*="cmp-overlay" i],
      .qc-cmp2-container, #qc-cmp2-container, .fc-consent-root,
      [class*="cookie-banner" i], [id*="cookie-banner" i], [class*="cookie-modal" i],
      [class*="consent-modal" i], [class*="rodo-modal" i] {
        display: none !important;
        visibility: hidden !important;
        pointer-events: none !important;
      }
    `;
    const offlineCookieGuardScript = `<script data-offline-cmp-guard="true">
      (function(){
        var re=/(cookie|ciasteczk|rodo|gdpr|szanujemy twoj[aą] prywatno|zaufani partnerzy|consent|cmp-popup|cmp-intro)/i;
        function clean(){
          try{
            document.documentElement.style.overflow='auto';
            if(document.body){document.body.style.overflow='auto';}
            document.querySelectorAll('div,section,aside,dialog,iframe').forEach(function(el){
              var st=getComputedStyle(el);
              if((st.position==='fixed'||st.position==='sticky') && (parseInt(st.zIndex,10)||0)>=100){
                var sig=(el.id||'')+' '+(typeof el.className==='string'?el.className:'')+' '+(el.innerText||'').slice(0,500);
                if(re.test(sig)){ el.remove(); }
              }
            });
          }catch(e){}
        }
        document.addEventListener('DOMContentLoaded', clean);
        window.addEventListener('load', function(){ clean(); setTimeout(clean, 800); setTimeout(clean, 2000); });
      })();
    <\/script>`;
    const headInjection = [
      `<meta charset="utf-8">`,
      `<!-- Offline Snapshot saved by DIORA STT-74 Agent on ${formatTimestampReadable(now)} from ${finalUrl} -->`,
      `<link rel="stylesheet" href="./snapshot_files/styles.css">`,
      safeCssForStyleTag ? `<style data-offline-snapshot="true">\n${safeCssForStyleTag}\n</style>` : '',
      `<style data-offline-cmp-cleanup="true">${offlineCleanupCss}</style>`,
      offlineCookieGuardScript,
    ]
      .filter(Boolean)
      .join('\n');

    if (/<head\b[^>]*>/i.test(finalHtml)) {
      finalHtml = finalHtml.replace(/<head\b[^>]*>/i, (m) => `${m}\n${headInjection}`);
    } else {
      finalHtml = `<head>\n${headInjection}\n</head>\n${finalHtml}`;
    }

    const fullDocument = `${extracted.doctype || '<!DOCTYPE html>'}\n${finalHtml}`;
    fs.writeFileSync(htmlPath, fullDocument, 'utf-8');

    const stat = fs.statSync(htmlPath);
    const meta = {
      id: folderName,
      url: normalizedUrl,
      finalUrl,
      title,
      capturedAt: formatTimestampReadable(now),
      waitSeconds: clampedWait,
      htmlPath,
      folderPath: targetDir,
      htmlBytes: stat.size,
      assetCount: savedAssetsCount,
      jsCount: savedJsCount,
      imageCount: imgKeyToRelPath.size,
    };

    fs.writeFileSync(
      path.join(targetDir, 'meta.json'),
      JSON.stringify(meta, null, 2),
      'utf-8'
    );

    report(`Zapisano snapshot offline: ${title}`);
    return meta;
  } catch (err) {
    try {
      if (!fs.existsSync(htmlPath)) {
        fs.rmSync(targetDir, { recursive: true, force: true });
      }
    } catch {
      // Ignore cleanup error
    }
    throw err;
  } finally {
    if (!win.isDestroyed()) {
      win.destroy();
    }
  }
}

/**
 * Starts a temporary loopback-only HTTP bridge so Python's security_agent/tools.py
 * can invoke Electron's Chromium snapshotter as a genuine agent tool call.
 */
function startSnapshotBridge({ snapshotsDir, onUrlStart, onUrlDone, onUrlError, onProgress }) {
  const token = crypto.randomBytes(24).toString('hex');

  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      if (req.method !== 'POST' || req.url !== '/capture') {
        res.writeHead(404, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: false, error: 'Not found' }));
        return;
      }

      if (req.headers['x-radio-token'] !== token) {
        res.writeHead(403, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: false, error: 'Unauthorized' }));
        return;
      }

      let body = '';
      req.setEncoding('utf-8');
      req.on('data', (chunk) => {
        body += chunk;
      });
      req.on('end', async () => {
        try {
          const payload = JSON.parse(body || '{}');
          const url = payload.url;
          const waitSeconds = payload.waitSeconds || 12;

          if (typeof onUrlStart === 'function') onUrlStart(url, waitSeconds);
          const snapshot = await captureWebpageSnapshot({
            url,
            waitSeconds,
            snapshotsDir,
            onProgress,
          });
          if (typeof onUrlDone === 'function') onUrlDone(url, snapshot);

          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ ok: true, snapshot }));
        } catch (err) {
          let failedUrl = '';
          try {
            failedUrl = JSON.parse(body || '{}').url || '';
          } catch {
            // Ignore
          }
          if (typeof onUrlError === 'function') onUrlError(failedUrl, err.message || String(err));
          res.writeHead(500, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ ok: false, error: err.message || String(err) }));
        }
      });
    });

    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({
        url: `http://127.0.0.1:${addr.port}/capture`,
        token,
        close: () =>
          new Promise((done) => {
            server.close(() => done());
          }),
      });
    });
  });
}

module.exports = {
  normalizeUrl,
  ensureSnapshotsDir,
  loadQueue,
  saveQueue,
  listSavedSnapshots,
  captureWebpageSnapshot,
  startSnapshotBridge,
};
