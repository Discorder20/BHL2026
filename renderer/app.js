(() => {
  // DOM elements
  const btnMinimize = document.getElementById('btnMinimize');
  const btnClose = document.getElementById('btnClose');
  const envDot = document.getElementById('envDot');
  const envText = document.getElementById('envText');
  const agentDot = document.getElementById('agentDot');
  const agentBadgeText = document.getElementById('agentBadgeText');
  const btnBluetooth = document.getElementById('btnBluetooth');
  const btLabel = document.getElementById('btLabel');
  const btnWifi = document.getElementById('btnWifi');
  const wifiLabel = document.getElementById('wifiLabel');

  const pilotLabel = document.getElementById('pilotLabel');
  const timerDisplay = document.getElementById('timerDisplay');
  const statusText = document.getElementById('statusText');
  const vuNeedleGroup = document.getElementById('vuNeedleGroup');
  const magicLeft = document.getElementById('magicLeft');
  const magicRight = document.getElementById('magicRight');

  const btnStart = document.getElementById('btnStart');
  const btnStop = document.getElementById('btnStop');
  const micSelect = document.getElementById('micSelect');
  const langSelect = document.getElementById('langSelect');
  const btnAutoAgent = document.getElementById('btnAutoAgent');
  const btnSoundToggle = document.getElementById('btnSoundToggle');

  const transcriptOutput = document.getElementById('transcriptOutput');
  const transcriptMeta = document.getElementById('transcriptMeta');
  const errorBanner = document.getElementById('errorBanner');
  const btnPlayAudio = document.getElementById('btnPlayAudio');
  const btnCopy = document.getElementById('btnCopy');
  const btnOpenFile = document.getElementById('btnOpenFile');
  const btnClear = document.getElementById('btnClear');
  const audioPlayback = document.getElementById('audioPlayback');
  const historyStrip = document.getElementById('historyStrip');
  const historyPills = document.getElementById('historyPills');

  // Security agent DOM elements
  const secStatusPill = document.getElementById('secStatusPill');
  const btnRunAgent = document.getElementById('btnRunAgent');
  const btnTestBtPush = document.getElementById('btnTestBtPush');
  const btnOpenNotes = document.getElementById('btnOpenNotes');
  const btnRefreshNotes = document.getElementById('btnRefreshNotes');
  const agentVerdictText = document.getElementById('agentVerdictText');
  const agentToolsTrace = document.getElementById('agentToolsTrace');
  const notesContent = document.getElementById('notesContent');

  // Link queue & offline snapshots DOM elements
  const waitSecondsSelect = document.getElementById('waitSecondsSelect');
  const btnOpenSnapshotsFolder = document.getElementById('btnOpenSnapshotsFolder');
  const triggerStatusBar = document.getElementById('triggerStatusBar');
  const triggerStatusText = document.getElementById('triggerStatusText');
  const linkAddForm = document.getElementById('linkAddForm');
  const linkInput = document.getElementById('linkInput');
  const linkError = document.getElementById('linkError');
  const linkQueueList = document.getElementById('linkQueueList');
  const savedSnapshotsTitle = document.getElementById('savedSnapshotsTitle');
  const btnCaptureNow = document.getElementById('btnCaptureNow');
  const savedSnapshotsList = document.getElementById('savedSnapshotsList');

  // App state
  let appState = 'idle'; // 'idle' | 'recording' | 'transcribing' | 'analyzing'
  let soundEffectsEnabled = true;
  let autoAgentEnabled = true;
  let ffmpegAvailable = true;
  let agentAvailable = false;

  let mediaStream = null;
  let mediaRecorder = null;
  let recordedChunks = [];
  let activeMimeType = 'audio/webm';
  let lastAudioUrl = null;

  let audioCtx = null;
  let analyser = null;
  let meterRafId = null;
  let smoothedVu = 0;

  let recordingStartedAt = 0;
  let timerIntervalId = null;

  const sessionHistory = [];
  let activeHistoryIndex = -1;

  // Wi-Fi return trigger & link queue state
  // wifiTriggerPhase: 'init' | 'waiting_drop' | 'armed' | 'stabilizing' | 'reconnected_idle' | 'done_wait_drop'
  let prevWifiConnected = null;
  let hasEverLostWifi = false;
  let wifiTriggerPhase = 'init';
  let wifiReconnectTimer = null;
  let wifiCheckInFlight = false;
  let isCapturingSnapshots = false;
  let linkQueue = [];
  let savedSnapshots = [];

  // =========================================================
  // RETRO SYNTHESIZED MECHANICAL SWITCH CLICKS & ALERT TONE
  // =========================================================
  function playMechanicalClick(type = 'press') {
    if (!soundEffectsEnabled) return;
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const now = ctx.currentTime;

      const bufferSize = Math.floor(ctx.sampleRate * 0.035);
      const buffer = ctx.createBuffer(1, bufferSize, ctx.sampleRate);
      const data = buffer.getChannelData(0);
      for (let i = 0; i < bufferSize; i++) {
        data[i] = (Math.random() * 2 - 1) * Math.exp(-i / (bufferSize * 0.22));
      }

      const noise = ctx.createBufferSource();
      noise.buffer = buffer;

      const filter = ctx.createBiquadFilter();
      filter.type = 'bandpass';
      filter.frequency.value = type === 'press' ? 950 : type === 'done' ? 1400 : 620;
      filter.Q.value = 1.8;

      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.28, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.035);

      noise.connect(filter);
      filter.connect(gain);
      gain.connect(ctx.destination);
      noise.start(now);

      if (type === 'done') {
        const osc = ctx.createOscillator();
        const oscGain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(660, now);
        osc.frequency.exponentialRampToValueAtTime(880, now + 0.12);
        oscGain.gain.setValueAtTime(0.06, now);
        oscGain.gain.exponentialRampToValueAtTime(0.001, now + 0.22);
        osc.connect(oscGain);
        oscGain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.24);
      } else if (type === 'alert') {
        // Subtle two-tone retro radio alert chime
        [880, 660].forEach((freq, idx) => {
          const osc = ctx.createOscillator();
          const oscGain = ctx.createGain();
          const start = now + idx * 0.14;
          osc.type = 'triangle';
          osc.frequency.setValueAtTime(freq, start);
          oscGain.gain.setValueAtTime(0.09, start);
          oscGain.gain.exponentialRampToValueAtTime(0.001, start + 0.13);
          osc.connect(oscGain);
          oscGain.connect(ctx.destination);
          osc.start(start);
          osc.stop(start + 0.14);
        });
      }

      setTimeout(() => ctx.close().catch(() => {}), 500);
    } catch {
      // Ignore audio cue errors
    }
  }

  // =========================================================
  // UI STATE HELPERS
  // =========================================================
  function setAppState(nextState, statusMessage) {
    appState = nextState;
    document.body.dataset.state = nextState;

    const hasTranscript = Boolean(transcriptOutput.value.trim());

    if (nextState === 'idle') {
      pilotLabel.textContent = 'CZUWANIE';
      btnStart.disabled = false;
      btnStart.classList.remove('depressed');
      btnStop.disabled = true;
      micSelect.disabled = false;
      langSelect.disabled = false;
      btnRunAgent.disabled = !hasTranscript;
    } else if (nextState === 'recording') {
      pilotLabel.textContent = 'NA ANTENIE';
      btnStart.disabled = true;
      btnStart.classList.add('depressed');
      btnStop.disabled = false;
      micSelect.disabled = true;
      langSelect.disabled = true;
      btnRunAgent.disabled = true;
    } else if (nextState === 'transcribing') {
      pilotLabel.textContent = 'DEKODOWANIE';
      btnStart.disabled = true;
      btnStart.classList.remove('depressed');
      btnStop.disabled = true;
      micSelect.disabled = true;
      langSelect.disabled = true;
      btnRunAgent.disabled = true;
    } else if (nextState === 'analyzing') {
      pilotLabel.textContent = 'ANALIZA AGENTA';
      btnStart.disabled = true;
      btnStart.classList.remove('depressed');
      btnStop.disabled = true;
      micSelect.disabled = true;
      langSelect.disabled = true;
      btnRunAgent.disabled = true;
    }

    if (statusMessage) {
      statusText.textContent = statusMessage;
    }
  }

  function setSecurityState(mode, pillLabel) {
    document.body.dataset.security = mode;
    secStatusPill.textContent = pillLabel;
  }

  function showError(msg) {
    if (!msg) {
      errorBanner.textContent = '';
      errorBanner.classList.add('hidden');
      return;
    }
    errorBanner.textContent = `Błąd: ${msg}`;
    errorBanner.classList.remove('hidden');
  }

  function formatDuration(ms) {
    const totalSec = Math.max(0, Math.floor(ms / 1000));
    const min = String(Math.floor(totalSec / 60)).padStart(2, '0');
    const sec = String(totalSec % 60).padStart(2, '0');
    return `${min}:${sec}`;
  }

  function startTimer() {
    recordingStartedAt = Date.now();
    timerDisplay.textContent = '00:00';
    clearInterval(timerIntervalId);
    timerIntervalId = setInterval(() => {
      timerDisplay.textContent = formatDuration(Date.now() - recordingStartedAt);
    }, 250);
  }

  function stopTimer() {
    clearInterval(timerIntervalId);
    timerIntervalId = null;
  }

  // =========================================================
  // ANALOG VU METER & EM84 MAGIC EYE ANIMATION
  // =========================================================
  function setMeterLevel(normalized) {
    const clamped = Math.max(0, Math.min(1, normalized));
    const angle = -48 + clamped * 94;
    vuNeedleGroup.setAttribute('transform', `rotate(${angle.toFixed(1)} 110 104)`);

    const barPct = 10 + clamped * 39;
    magicLeft.style.width = `${barPct.toFixed(1)}%`;
    magicRight.style.width = `${barPct.toFixed(1)}%`;
  }

  function startMetering(stream) {
    stopMetering();
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const source = audioCtx.createMediaStreamSource(stream);
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 512;
    analyser.smoothingTimeConstant = 0.72;
    source.connect(analyser);

    const timeData = new Uint8Array(analyser.fftSize);

    const tick = () => {
      if (!analyser) return;
      analyser.getByteTimeDomainData(timeData);

      let sumSquares = 0;
      for (let i = 0; i < timeData.length; i++) {
        const v = (timeData[i] - 128) / 128;
        sumSquares += v * v;
      }
      const rms = Math.sqrt(sumSquares / timeData.length);
      const target = Math.min(1, Math.pow(rms * 3.4, 0.78));

      const factor = target > smoothedVu ? 0.35 : 0.12;
      smoothedVu += (target - smoothedVu) * factor;
      setMeterLevel(smoothedVu);

      meterRafId = requestAnimationFrame(tick);
    };
    meterRafId = requestAnimationFrame(tick);
  }

  function stopMetering() {
    if (meterRafId) {
      cancelAnimationFrame(meterRafId);
      meterRafId = null;
    }
    if (audioCtx) {
      audioCtx.close().catch(() => {});
      audioCtx = null;
    }
    analyser = null;
    smoothedVu = 0;
    setMeterLevel(0);
  }

  // =========================================================
  // CLIENT-SIDE 16kHz MONO WAV FALLBACK
  // =========================================================
  async function convertBlobToLinear16Wav(blob) {
    const arrayBuffer = await blob.arrayBuffer();
    const decodeCtx = new (window.AudioContext || window.webkitAudioContext)();
    const decoded = await decodeCtx.decodeAudioData(arrayBuffer);
    await decodeCtx.close();

    const targetRate = 16000;
    const targetLength = Math.max(1, Math.ceil(decoded.duration * targetRate));
    const offlineCtx = new OfflineAudioContext(1, targetLength, targetRate);
    const bufferSource = offlineCtx.createBufferSource();
    bufferSource.buffer = decoded;
    bufferSource.connect(offlineCtx.destination);
    bufferSource.start(0);

    const rendered = await offlineCtx.startRendering();
    const pcm = rendered.getChannelData(0);

    const wavBuffer = new ArrayBuffer(44 + pcm.length * 2);
    const view = new DataView(wavBuffer);
    const writeStr = (offset, str) => {
      for (let i = 0; i < str.length; i++) {
        view.setUint8(offset + i, str.charCodeAt(i));
      }
    };

    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + pcm.length * 2, true);
    writeStr(8, 'WAVE');
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, targetRate, true);
    view.setUint32(28, targetRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, 'data');
    view.setUint32(40, pcm.length * 2, true);

    let offset = 44;
    for (let i = 0; i < pcm.length; i++, offset += 2) {
      const s = Math.max(-1, Math.min(1, pcm[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }

    return new Uint8Array(wavBuffer);
  }

  // =========================================================
  // MICROPHONE ENUMERATION
  // =========================================================
  async function refreshMicrophones() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return;
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const inputs = devices.filter((d) => d.kind === 'audioinput');
      const currentVal = micSelect.value;

      micSelect.innerHTML = '';
      const defaultOpt = document.createElement('option');
      defaultOpt.value = '';
      defaultOpt.textContent = 'Domyślny mikrofon systemowy';
      micSelect.appendChild(defaultOpt);

      inputs.forEach((dev, idx) => {
        if (dev.deviceId === 'default') return;
        const opt = document.createElement('option');
        opt.value = dev.deviceId;
        opt.textContent = dev.label || `Mikrofon #${idx + 1}`;
        micSelect.appendChild(opt);
      });

      if ([...micSelect.options].some((o) => o.value === currentVal)) {
        micSelect.value = currentVal;
      }
    } catch {
      // Ignore enumeration errors before permission is granted
    }
  }

  // =========================================================
  // SECURITY AGENT (Ollama gemma4:e2b) & notatki.txt
  // =========================================================
  function renderNotes(content, flash = false) {
    const trimmed = (content || '').trim();
    notesContent.textContent = trimmed || 'Brak zapisanych zdarzeń bezpieczeństwa w notatki.txt.';
    if (trimmed) {
      notesContent.scrollTop = notesContent.scrollHeight;
    }
    if (flash) {
      notesContent.classList.remove('notes-flash');
      void notesContent.offsetWidth;
      notesContent.classList.add('notes-flash');
    }
  }

  async function refreshNotes(flash = false) {
    try {
      const res = await window.radioAPI.readNotes();
      if (res && res.ok) {
        renderNotes(res.content, flash);
      }
    } catch {
      // Ignore read errors
    }
  }

  function renderAgentResult(result) {
    if (!result) {
      setSecurityState('idle', 'OCZEKIWANIE');
      agentVerdictText.textContent =
        'Agent (Ollama gemma4:e2b) automatycznie oceni nagranie po transkrypcji i dopisze ważny komunikat bezpieczeństwa do pliku notatki.txt.';
      agentToolsTrace.innerHTML = '';
      agentToolsTrace.classList.add('hidden');
      return;
    }

    if (!result.ok) {
      setSecurityState('error', 'BŁĄD AGENTA');
      agentVerdictText.textContent = result.error || 'Nie udało się uruchomić agenta bezpieczeństwa.';
      agentToolsTrace.innerHTML = '';
      agentToolsTrace.classList.add('hidden');
      return;
    }

    if (result.isSecurityRelevant || result.noteAdded) {
      const sev = result.severity && result.severity !== 'BRAK' ? ` · ${result.severity}` : '';
      setSecurityState('alert', `ALARM${sev}`);
    } else {
      setSecurityState('safe', 'BEZPIECZNE');
    }

    agentVerdictText.textContent = result.verdict || '';

    const calls = Array.isArray(result.toolCalls) ? result.toolCalls : [];
    agentToolsTrace.innerHTML = '';
    if (calls.length > 0) {
      calls.forEach((tc) => {
        const chip = document.createElement('div');
        const isAlertTool = tc.name === 'append_security_note';
        chip.className = `tool-chip${isAlertTool ? ' tool-alert' : ''}`;

        const nameEl = document.createElement('div');
        nameEl.className = 'tool-chip-name';
        nameEl.textContent = isAlertTool
          ? `⚑ Narzędzie: ${tc.name} (zapisano do notatki.txt)`
          : `⚙ Narzędzie: ${tc.name}`;

        const resEl = document.createElement('div');
        resEl.textContent = tc.result || '';

        chip.appendChild(nameEl);
        chip.appendChild(resEl);
        agentToolsTrace.appendChild(chip);
      });
      agentToolsTrace.classList.remove('hidden');
    } else {
      agentToolsTrace.classList.add('hidden');
    }

    if (typeof result.notesContent === 'string') {
      renderNotes(result.notesContent, Boolean(result.noteAdded));
    }
  }

  async function runSecurityAnalysis(transcriptText, historyEntry = null) {
    const cleaned = (transcriptText || '').trim();
    if (!cleaned) return;

    setAppState('analyzing', 'Agent bezpieczeństwa (gemma4:e2b) analizuje transkrypcję...');
    setSecurityState('analyzing', 'ANALIZA...');
    agentVerdictText.textContent = 'Agent (gemma4:e2b) analizuje treść nagrania pod kątem zagrożeń...';
    agentToolsTrace.innerHTML = '';
    agentToolsTrace.classList.add('hidden');

    try {
      const result = await window.radioAPI.analyzeSecurity({ text: cleaned });
      renderAgentResult(result);

      if (historyEntry) {
        historyEntry.agentResult = result;
        renderHistory();
      }

      if (result && result.ok) {
        if (result.noteAdded) {
          setAppState('idle', 'ALARM: Agent zapisał ważny komunikat bezpieczeństwa w notatki.txt');
          playMechanicalClick('alert');
        } else {
          setAppState('idle', 'Agent zakończył analizę — brak zagrożeń bezpieczeństwa');
          playMechanicalClick('done');
        }
      } else {
        setAppState('idle', 'Transkrypcja gotowa, ale agent bezpieczeństwa zgłosił błąd');
      }
    } catch (err) {
      renderAgentResult({ ok: false, error: err.message || String(err) });
      setAppState('idle', 'Transkrypcja gotowa, błąd połączenia z agentem Ollama');
    }
  }

  // =========================================================
  // RECORDING & TRANSCRIPTION WORKFLOW
  // =========================================================
  async function startRecording() {
    if (appState !== 'idle') return;
    showError('');
    playMechanicalClick('press');

    try {
      const audioConstraints = {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      };
      if (micSelect.value) {
        audioConstraints.deviceId = { exact: micSelect.value };
      }

      mediaStream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints });
      refreshMicrophones();

      const preferredTypes = [
        'audio/webm;codecs=opus',
        'audio/webm',
        'audio/ogg;codecs=opus',
      ];
      activeMimeType = preferredTypes.find((t) => MediaRecorder.isTypeSupported(t)) || '';

      recordedChunks = [];
      mediaRecorder = activeMimeType
        ? new MediaRecorder(mediaStream, { mimeType: activeMimeType })
        : new MediaRecorder(mediaStream);

      mediaRecorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          recordedChunks.push(ev.data);
        }
      };

      mediaRecorder.onstop = handleRecordingStopped;
      mediaRecorder.start(250);

      startMetering(mediaStream);
      startTimer();
      setAppState('recording', 'Nagrywanie z mikrofonu... Mów wyraźnie do mikrofonu');
    } catch (err) {
      cleanupStream();
      setAppState('idle', 'Nie udało się uruchomić mikrofonu');
      showError(
        err.name === 'NotAllowedError'
          ? 'Brak uprawnień do mikrofonu. Zezwól aplikacji na dostęp do mikrofonu.'
          : err.message || 'Błąd dostępu do mikrofonu.'
      );
    }
  }

  function stopRecording() {
    if (appState !== 'recording' || !mediaRecorder) return;
    playMechanicalClick('release');
    stopTimer();
    setAppState('transcribing', 'Zatrzymywanie nagrania i przygotowywanie audio...');

    try {
      if (mediaRecorder.state !== 'inactive') {
        mediaRecorder.stop();
      }
    } catch (err) {
      cleanupStream();
      setAppState('idle', 'Błąd zatrzymywania nagrania');
      showError(err.message);
    }
  }

  function cleanupStream() {
    stopMetering();
    if (mediaStream) {
      mediaStream.getTracks().forEach((track) => track.stop());
      mediaStream = null;
    }
    mediaRecorder = null;
  }

  async function handleRecordingStopped() {
    const durationText = timerDisplay.textContent;
    const chunks = recordedChunks.slice();
    recordedChunks = [];
    cleanupStream();

    if (!chunks.length) {
      setAppState('idle', 'Nagranie było puste — spróbuj ponownie');
      return;
    }

    const blob = new Blob(chunks, { type: activeMimeType || 'audio/webm' });

    if (lastAudioUrl) URL.revokeObjectURL(lastAudioUrl);
    lastAudioUrl = URL.createObjectURL(blob);
    audioPlayback.src = lastAudioUrl;
    btnPlayAudio.disabled = false;

    try {
      let audioBytes;
      let extension = 'webm';

      if (ffmpegAvailable) {
        statusText.textContent = 'Przekazywanie nagrania do main.py...';
        audioBytes = new Uint8Array(await blob.arrayBuffer());
        extension = (activeMimeType || '').includes('ogg') ? 'ogg' : 'webm';
      } else {
        statusText.textContent = 'Konwertowanie nagrania do WAV (16 kHz)...';
        audioBytes = await convertBlobToLinear16Wav(blob);
        extension = 'wav';
      }

      const result = await window.radioAPI.transcribe({
        audioData: audioBytes,
        extension,
        language: langSelect.value,
      });

      if (!result || !result.ok) {
        throw new Error((result && result.error) || 'Nieznany błąd podczas transkrypcji.');
      }

      const text = (result.transcript || '').trim();
      const timestamp = new Date().toLocaleTimeString('pl-PL', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });

      if (text) {
        displayTranscript(text, `${timestamp} · ${durationText} · ${langSelect.value}`);
        const historyEntry = {
          time: timestamp,
          duration: durationText,
          language: langSelect.value,
          transcript: text,
          agentResult: null,
        };
        addHistoryItem(historyEntry);

        if (autoAgentEnabled) {
          await runSecurityAnalysis(text, historyEntry);
        } else {
          renderAgentResult(null);
          setAppState('idle', 'Transkrypcja zakończona i zapisana w transkrypcja.txt');
          playMechanicalClick('done');
        }
      } else {
        displayTranscript('', `${timestamp} · ${durationText} · brak wykrytej mowy`);
        renderAgentResult(null);
        setAppState('idle', 'Google Speech-to-Text nie rozpoznał mowy w tym nagraniu');
      }
    } catch (err) {
      setAppState('idle', 'Transkrypcja nie powiodła się');
      showError(err.message || String(err));
    }
  }

  function displayTranscript(text, meta) {
    transcriptOutput.value = text;
    transcriptMeta.textContent = meta ? `(${meta})` : '';
    const hasText = Boolean(text);
    btnCopy.disabled = !hasText;
    btnClear.disabled = !hasText;
    btnRunAgent.disabled = !hasText || appState !== 'idle';
  }

  function addHistoryItem(item) {
    sessionHistory.unshift(item);
    activeHistoryIndex = 0;
    renderHistory();
  }

  function renderHistory() {
    if (!sessionHistory.length) {
      historyStrip.classList.add('hidden');
      return;
    }
    historyStrip.classList.remove('hidden');
    historyPills.innerHTML = '';

    sessionHistory.forEach((item, idx) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `history-pill${idx === activeHistoryIndex ? ' active' : ''}`;
      const flag = item.agentResult && item.agentResult.noteAdded ? '⚑ ' : '';
      const snippet = item.transcript.slice(0, 22) + (item.transcript.length > 22 ? '…' : '');
      btn.textContent = `${flag}${item.time} · ${snippet}`;
      btn.addEventListener('click', () => {
        activeHistoryIndex = idx;
        displayTranscript(item.transcript, `${item.time} · ${item.duration} · ${item.language}`);
        renderAgentResult(item.agentResult || null);
        renderHistory();
      });
      historyPills.appendChild(btn);
    });
  }

  // =========================================================
  // EVENT LISTENERS
  // =========================================================
  btnMinimize.addEventListener('click', () => window.radioAPI.minimizeWindow());
  btnClose.addEventListener('click', () => window.radioAPI.closeWindow());

  // =========================================================
  // WI-FI STATUS INDICATOR & FIRST-RETURN SNAPSHOT TRIGGER
  // =========================================================
  function updateTriggerStatusUI() {
    triggerStatusBar.classList.remove('armed', 'running', 'done');
    const pendingCount = linkQueue.filter(
      (item) => item.status === 'pending' || item.status === 'error'
    ).length;

    if (isCapturingSnapshots) {
      triggerStatusBar.classList.add('running');
      triggerStatusText.textContent = 'Wi-Fi wróciło — agent pobiera snapshoty (HTML+CSS+JS)...';
      return;
    }

    if (wifiTriggerPhase === 'stabilizing') {
      triggerStatusBar.classList.add('running');
      triggerStatusText.textContent =
        pendingCount > 0
          ? `Wi-Fi wraca — stabilizacja połączenia (3s), zaraz pobierze ${pendingCount} str.`
          : 'Wi-Fi wraca — stabilizacja połączenia...';
      return;
    }

    if (wifiTriggerPhase === 'armed') {
      triggerStatusBar.classList.add('armed');
      triggerStatusText.textContent =
        pendingCount > 0
          ? `UZBROJONY (brak Wi-Fi) · pobierze ${pendingCount} str. po powrocie`
          : 'UZBROJONY (brak Wi-Fi) · dodaj linki do pobrania po powrocie';
      return;
    }

    if (wifiTriggerPhase === 'done_wait_drop') {
      triggerStatusBar.classList.add('done');
      triggerStatusText.textContent =
        pendingCount > 0
          ? `Zapisano po powrocie · nowe (${pendingCount}) pobiorą się po kolejnym zaniku Wi-Fi`
          : 'Zapisano offline po powrocie Wi-Fi · gotowy na kolejny cykl';
      return;
    }

    if (wifiTriggerPhase === 'reconnected_idle') {
      triggerStatusBar.classList.add('done');
      triggerStatusText.textContent =
        pendingCount > 0
          ? `Wi-Fi połączone · wyłącz i włącz Wi-Fi, by pobrać ${pendingCount} str. (lub Pobierz teraz)`
          : 'Wi-Fi wróciło · brak oczekujących linków w kolejce';
      return;
    }

    if (wifiTriggerPhase === 'waiting_drop') {
      triggerStatusText.textContent = hasEverLostWifi
        ? 'Wi-Fi połączone · uzbroi się po kolejnym zaniku Wi-Fi'
        : 'Wi-Fi aktywne od startu · uzbroi się po zaniku i powrocie Wi-Fi';
      return;
    }

    triggerStatusText.textContent = 'Sprawdzanie stanu Wi-Fi...';
  }

  function showLinkError(msg) {
    if (!msg) {
      linkError.textContent = '';
      linkError.classList.add('hidden');
      return;
    }
    linkError.textContent = msg;
    linkError.classList.remove('hidden');
  }

  function renderLinkQueue() {
    linkQueueList.innerHTML = '';
    const pendingCount = linkQueue.filter(
      (item) => item.status === 'pending' || item.status === 'error'
    ).length;
    btnCaptureNow.disabled = isCapturingSnapshots || pendingCount === 0;

    if (!linkQueue.length) {
      const empty = document.createElement('div');
      empty.className = 'queue-empty';
      empty.textContent =
        'Dodaj adresy URL — gdy Wi-Fi zniknie i wróci, agent zapisze strony (HTML+CSS) offline.';
      linkQueueList.appendChild(empty);
      updateTriggerStatusUI();
      return;
    }

    linkQueue.forEach((item) => {
      const row = document.createElement('div');
      row.className = 'queue-item';

      const main = document.createElement('div');
      main.className = 'queue-item-main';

      const urlEl = document.createElement('div');
      urlEl.className = 'queue-item-url';
      urlEl.textContent = item.url;
      urlEl.title = item.url;

      const statusEl = document.createElement('div');
      statusEl.className = `queue-item-status status-${item.status || 'pending'}`;
      if (item.status === 'capturing') {
        statusEl.textContent = `Ładowanie ${waitSecondsSelect.value}s i zapis HTML+CSS+JS...`;
      } else if (item.status === 'done') {
        statusEl.textContent = `Zapisano offline${item.capturedAt ? ` · ${item.capturedAt}` : ''}`;
      } else if (item.status === 'error') {
        statusEl.textContent = `Błąd: ${item.error || 'nie udało się zapisać'}`;
        statusEl.title = item.error || '';
      } else {
        statusEl.textContent = 'Oczekuje na powrót Wi-Fi';
      }

      main.appendChild(urlEl);
      main.appendChild(statusEl);

      const actions = document.createElement('div');
      actions.className = 'queue-item-actions';

      if (item.status === 'done' && item.snapshotPath) {
        const openBtn = document.createElement('button');
        openBtn.type = 'button';
        openBtn.className = 'queue-icon-btn';
        openBtn.textContent = 'Otwórz';
        openBtn.title = 'Otwórz zapisany snapshot offline';
        openBtn.addEventListener('click', () => {
          window.radioAPI.openSnapshotFile(item.snapshotPath);
        });
        actions.appendChild(openBtn);
      }

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'queue-icon-btn queue-remove-btn';
      removeBtn.textContent = '×';
      removeBtn.title = 'Usuń link z kolejki';
      removeBtn.disabled = isCapturingSnapshots && item.status === 'capturing';
      removeBtn.addEventListener('click', async () => {
        playMechanicalClick('press');
        const res = await window.radioAPI.removeLink(item.id);
        if (res && res.ok) {
          linkQueue = res.queue || [];
          renderLinkQueue();
        }
      });
      actions.appendChild(removeBtn);

      row.appendChild(main);
      row.appendChild(actions);
      linkQueueList.appendChild(row);
    });

    updateTriggerStatusUI();
  }

  function renderSavedSnapshots() {
    savedSnapshotsTitle.textContent = `ZAPISANE OFFLINE (${savedSnapshots.length})`;
    savedSnapshotsList.innerHTML = '';

    if (!savedSnapshots.length) {
      const empty = document.createElement('div');
      empty.className = 'queue-empty';
      empty.textContent = 'Brak zapisanych stron offline w folderze snapshots/.';
      savedSnapshotsList.appendChild(empty);
      return;
    }

    savedSnapshots.forEach((snap) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'snapshot-row';
      btn.title = `Otwórz offline: ${snap.htmlPath}`;

      const titleEl = document.createElement('div');
      titleEl.className = 'snapshot-row-title';
      titleEl.textContent = snap.title || snap.url;

      const metaEl = document.createElement('div');
      metaEl.className = 'snapshot-row-meta';
      const jsTxt = typeof snap.jsCount === 'number' ? ` · ${snap.jsCount} JS` : '';
      const assetsTxt = typeof snap.assetCount === 'number' ? ` · ${snap.assetCount} zas.` : '';
      metaEl.textContent = `${snap.capturedAt || ''} · ${snap.waitSeconds || 12}s${jsTxt}${assetsTxt}`;

      btn.appendChild(titleEl);
      btn.appendChild(metaEl);
      btn.addEventListener('click', async () => {
        const res = await window.radioAPI.openSnapshotFile(snap.htmlPath);
        if (res && !res.ok && res.error) {
          showLinkError(res.error);
        }
      });

      savedSnapshotsList.appendChild(btn);
    });
  }

  async function loadLinksState() {
    try {
      const res = await window.radioAPI.getLinksState();
      if (res && res.ok) {
        linkQueue = res.queue || [];
        savedSnapshots = res.snapshots || [];
        renderLinkQueue();
        renderSavedSnapshots();
      }
    } catch {
      // Ignore initial load error
    }
  }

  async function triggerSnapshotCapture(reason = 'manual') {
    if (isCapturingSnapshots) return;
    const pendingItems = linkQueue.filter(
      (item) => item.status === 'pending' || item.status === 'error'
    );
    if (!pendingItems.length) {
      wifiTriggerPhase = prevWifiConnected === false ? 'armed' : 'waiting_drop';
      updateTriggerStatusUI();
      return;
    }

    isCapturingSnapshots = true;
    showLinkError('');

    const waitSeconds = Number(waitSecondsSelect.value) || 12;
    renderLinkQueue();
    setSecurityState('analyzing', 'SNAPSHOTY...');
    agentVerdictText.textContent =
      reason === 'wifi-return'
        ? `Wi-Fi wróciło! Agent (gemma4:e2b) pobiera ${pendingItems.length} snapshotów offline (HTML+CSS+JS, ${waitSeconds}s/strona)...`
        : `Agent (gemma4:e2b) pobiera ${pendingItems.length} snapshotów offline (HTML+CSS+JS, ${waitSeconds}s/strona)...`;
    agentToolsTrace.innerHTML = '';
    agentToolsTrace.classList.add('hidden');
    if (appState === 'idle') {
      statusText.textContent = `Agent pobiera snapshoty offline (${pendingItems.length} linków)...`;
    }

    try {
      const res = await window.radioAPI.captureLinkQueue({ waitSeconds, reason });
      if (res && Array.isArray(res.queue)) linkQueue = res.queue;
      if (res && Array.isArray(res.snapshots)) savedSnapshots = res.snapshots;

      if (res && res.ok) {
        const capturedCount = (res.captured || []).length;
        const failedCount = (res.failed || []).length;
        setSecurityState(
          failedCount > 0 && capturedCount === 0 ? 'error' : 'safe',
          `ZAPISANO: ${capturedCount}`
        );
        agentVerdictText.textContent =
          res.verdict || `Zapisano ${capturedCount} snapshotów offline w folderze snapshots/.`;

        const calls = Array.isArray(res.toolCalls) ? res.toolCalls : [];
        agentToolsTrace.innerHTML = '';
        if (calls.length > 0) {
          calls.forEach((tc) => {
            const chip = document.createElement('div');
            chip.className = 'tool-chip';
            const nameEl = document.createElement('div');
            nameEl.className = 'tool-chip-name';
            nameEl.textContent = `⚙ Narzędzie: ${tc.name}`;
            const resEl = document.createElement('div');
            resEl.textContent = tc.result || '';
            chip.appendChild(nameEl);
            chip.appendChild(resEl);
            agentToolsTrace.appendChild(chip);
          });
          agentToolsTrace.classList.remove('hidden');
        }

        if (appState === 'idle') {
          statusText.textContent = `Zapisano ${capturedCount} snapshotów offline w folderze snapshots/`;
        }
        playMechanicalClick('done');
      } else {
        setSecurityState('error', 'BŁĄD SNAPSHOTU');
        agentVerdictText.textContent =
          (res && res.error) || 'Nie udało się pobrać snapshotów przez agenta.';
      }
    } catch (err) {
      setSecurityState('error', 'BŁĄD SNAPSHOTU');
      agentVerdictText.textContent = err.message || String(err);
    } finally {
      isCapturingSnapshots = false;
      // Cleanly set next phase based on CURRENT live Wi-Fi state
      if (prevWifiConnected === false) {
        wifiTriggerPhase = 'armed';
      } else if (reason === 'wifi-return') {
        wifiTriggerPhase = 'done_wait_drop';
      } else {
        wifiTriggerPhase = hasEverLostWifi ? 'reconnected_idle' : 'waiting_drop';
      }
      renderLinkQueue();
      renderSavedSnapshots();
    }
  }

  function clearReconnectTimer() {
    if (wifiReconnectTimer) {
      clearTimeout(wifiReconnectTimer);
      wifiReconnectTimer = null;
    }
  }

  async function updateWifiIndicator() {
    if (wifiCheckInFlight) return;
    wifiCheckInFlight = true;
    try {
      const status = await window.radioAPI.checkWifi();
      const isConnected = Boolean(status && status.connected);
      const wasConnected = prevWifiConnected;
      prevWifiConnected = isConnected;

      btnWifi.classList.remove('wifi-checking', 'wifi-on', 'wifi-off');
      if (isConnected) {
        btnWifi.classList.add('wifi-on');
        wifiLabel.textContent = 'WI-FI';
        const details = [
          status.ssid ? `Sieć: ${status.ssid}` : null,
          status.signal ? `Sygnał: ${status.signal}` : null,
        ]
          .filter(Boolean)
          .join(' · ');
        btnWifi.title = `Wi-Fi połączone${details ? ` (${details})` : ''} — kliknij, aby odświeżyć`;
      } else {
        btnWifi.classList.add('wifi-off');
        wifiLabel.textContent = 'WI-FI';
        btnWifi.title = 'Brak połączenia Wi-Fi w laptopie — kliknij, aby sprawdzić ponownie';
      }

      // Clean state machine supporting unlimited OFF -> ON cycles safely:
      // 1) Initial reading on startup: never auto-trigger if Wi-Fi was already ON from the start
      if (wasConnected === null) {
        if (!isConnected) {
          hasEverLostWifi = true;
          wifiTriggerPhase = 'armed';
        } else {
          wifiTriggerPhase = 'waiting_drop';
        }
      } else if (!isConnected) {
        // 2) Wi-Fi is OFF (or just dropped) -> cancel pending stabilize timer & re-arm!
        hasEverLostWifi = true;
        clearReconnectTimer();
        wifiTriggerPhase = 'armed';
      } else if (wasConnected === false && isConnected === true && wifiTriggerPhase === 'armed') {
        // 3) Genuine OFF -> ON transition! Wait 3s for DHCP/DNS to stabilize before launching agent
        const hasPending = linkQueue.some(
          (item) => item.status === 'pending' || item.status === 'error'
        );
        if (hasPending && !isCapturingSnapshots) {
          clearReconnectTimer();
          wifiTriggerPhase = 'stabilizing';
          wifiReconnectTimer = setTimeout(async () => {
            wifiReconnectTimer = null;
            try {
              const confirm = await window.radioAPI.checkWifi();
              if (!confirm || !confirm.connected) {
                prevWifiConnected = false;
                hasEverLostWifi = true;
                wifiTriggerPhase = 'armed';
                updateTriggerStatusUI();
                return;
              }
            } catch {
              prevWifiConnected = false;
              hasEverLostWifi = true;
              wifiTriggerPhase = 'armed';
              updateTriggerStatusUI();
              return;
            }
            if (!isCapturingSnapshots) {
              triggerSnapshotCapture('wifi-return');
            }
          }, 3000);
        } else {
          wifiTriggerPhase = 'reconnected_idle';
        }
      }

      updateTriggerStatusUI();
    } catch {
      clearReconnectTimer();
      prevWifiConnected = false;
      hasEverLostWifi = true;
      wifiTriggerPhase = 'armed';
      btnWifi.classList.remove('wifi-checking', 'wifi-on');
      btnWifi.classList.add('wifi-off');
      wifiLabel.textContent = 'WI-FI';
      btnWifi.title = 'Nie udało się odczytać stanu Wi-Fi — kliknij, aby sprawdzić ponownie';
      updateTriggerStatusUI();
    } finally {
      wifiCheckInFlight = false;
    }
  }

  btnWifi.addEventListener('click', () => {
    playMechanicalClick('press');
    updateWifiIndicator();
  });

  // =========================================================
  // BLUETOOTH BLE STATUS (OFFLINE ANDROID ALERTS)
  // =========================================================
  async function updateBluetoothIndicator(forceRefresh = false) {
    try {
      const st = forceRefresh
        ? await window.radioAPI.refreshBluetooth()
        : await window.radioAPI.getBluetoothStatus();

      btnBluetooth.classList.remove('wifi-checking', 'wifi-on', 'wifi-off', 'bt-ready');
      const poweredOn = Boolean(st && st.radio && st.radio.poweredOn);
      const clients = Number((st && st.subscribedClients) || 0);

      if (!poweredOn) {
        btnBluetooth.classList.add('wifi-off');
        btLabel.textContent = 'BT: OFF';
        btnBluetooth.title =
          'Bluetooth w laptopie jest wyłączony — włącz Bluetooth w Windows, aby wysyłać alerty zagrożeń na telefon Android bez internetu';
      } else if (clients > 0) {
        btnBluetooth.classList.add('wifi-on');
        btLabel.textContent = `BT: ANDROID (${clients})`;
        btnBluetooth.title = `Połączono przez Bluetooth z telefonem Android (${clients} aktywna subskrypcja BLE) — kliknij, aby odświeżyć`;
      } else {
        btnBluetooth.classList.add('bt-ready');
        btLabel.textContent = 'BT: GOTOWY';
        btnBluetooth.title =
          'Nadajnik Bluetooth BLE (DIORA-STT-74) aktywny · uruchom aplikację Android i kliknij Połącz BT';
      }
    } catch {
      btnBluetooth.classList.remove('wifi-checking', 'wifi-on', 'bt-ready');
      btnBluetooth.classList.add('wifi-off');
      btLabel.textContent = 'BT: OFF';
      btnBluetooth.title = 'Nie udało się odczytać stanu Bluetooth — kliknij, aby ponowić';
    }
  }

  btnBluetooth.addEventListener('click', () => {
    playMechanicalClick('press');
    btLabel.textContent = 'BT...';
    updateBluetoothIndicator(true);
  });

  btnTestBtPush.addEventListener('click', async () => {
    playMechanicalClick('press');
    const res = await window.radioAPI.sendTestBluetoothPush();
    if (res && res.message) {
      statusText.textContent = `BT Android: ${res.message}`;
    }
    updateBluetoothIndicator(false);
  });

  window.addEventListener('online', () => {
    updateWifiIndicator();
    setTimeout(updateWifiIndicator, 500);
  });
  window.addEventListener('offline', () => {
    updateWifiIndicator();
    setTimeout(updateWifiIndicator, 500);
  });

  linkAddForm.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    showLinkError('');
    const raw = linkInput.value.trim();
    if (!raw) return;

    playMechanicalClick('press');
    const res = await window.radioAPI.addLink(raw);
    if (res && res.ok) {
      linkInput.value = '';
      linkQueue = res.queue || [];
      renderLinkQueue();
    } else {
      showLinkError((res && res.error) || 'Nieprawidłowy adres URL.');
    }
  });

  btnOpenSnapshotsFolder.addEventListener('click', async () => {
    const res = await window.radioAPI.openSnapshotsFolder();
    if (res && !res.ok && res.error) {
      showLinkError(res.error);
    }
  });

  btnCaptureNow.addEventListener('click', () => {
    playMechanicalClick('press');
    triggerSnapshotCapture('manual');
  });

  window.radioAPI.onSnapshotsProgress((update) => {
    if (!update) return;
    if (Array.isArray(update.queue)) {
      linkQueue = update.queue;
      renderLinkQueue();
    }
    if (Array.isArray(update.snapshots)) {
      savedSnapshots = update.snapshots;
      renderSavedSnapshots();
    }
  });

  btnStart.addEventListener('click', startRecording);
  btnStop.addEventListener('click', stopRecording);

  btnAutoAgent.addEventListener('click', () => {
    autoAgentEnabled = !autoAgentEnabled;
    btnAutoAgent.classList.toggle('active', autoAgentEnabled);
    playMechanicalClick('press');
  });

  btnSoundToggle.addEventListener('click', () => {
    soundEffectsEnabled = !soundEffectsEnabled;
    btnSoundToggle.classList.toggle('active', soundEffectsEnabled);
    if (soundEffectsEnabled) playMechanicalClick('press');
  });

  btnRunAgent.addEventListener('click', () => {
    if (appState !== 'idle' || !transcriptOutput.value.trim()) return;
    playMechanicalClick('press');
    const activeItem = activeHistoryIndex >= 0 ? sessionHistory[activeHistoryIndex] : null;
    runSecurityAnalysis(transcriptOutput.value, activeItem);
  });

  btnOpenNotes.addEventListener('click', async () => {
    const res = await window.radioAPI.openNotesFile();
    if (res && !res.ok && res.error) {
      showError(res.error);
    }
  });

  btnRefreshNotes.addEventListener('click', () => refreshNotes(false));

  btnPlayAudio.addEventListener('click', () => {
    if (!audioPlayback.src) return;
    if (audioPlayback.paused) {
      audioPlayback.currentTime = 0;
      audioPlayback.play().catch(() => {});
      btnPlayAudio.textContent = '■ Stop';
    } else {
      audioPlayback.pause();
      btnPlayAudio.textContent = '▶ Odsłuchaj';
    }
  });

  audioPlayback.addEventListener('ended', () => {
    btnPlayAudio.textContent = '▶ Odsłuchaj';
  });

  btnCopy.addEventListener('click', async () => {
    if (!transcriptOutput.value) return;
    try {
      await navigator.clipboard.writeText(transcriptOutput.value);
      const original = btnCopy.textContent;
      btnCopy.textContent = 'Skopiowano!';
      setTimeout(() => {
        btnCopy.textContent = original;
      }, 1400);
    } catch {
      transcriptOutput.select();
      document.execCommand('copy');
    }
  });

  btnOpenFile.addEventListener('click', async () => {
    const res = await window.radioAPI.openTranscriptFile();
    if (res && !res.ok && res.error) {
      showError(res.error);
    }
  });

  btnClear.addEventListener('click', () => {
    displayTranscript('', '');
    renderAgentResult(null);
    showError('');
    activeHistoryIndex = -1;
    renderHistory();
  });

  // Live progress updates from main.py and security_agent/agent.py
  window.radioAPI.onStatus((message) => {
    if (appState === 'transcribing' && message) {
      statusText.textContent = message;
    }
  });

  window.radioAPI.onAgentStatus((message) => {
    if ((appState === 'analyzing' || isCapturingSnapshots) && message) {
      statusText.textContent = message;
    }
  });

  // =========================================================
  // STARTUP HEALTH CHECKS
  // =========================================================
  async function init() {
    setMeterLevel(0);
    refreshMicrophones();
    refreshNotes(false);
    await loadLinksState();
    updateWifiIndicator();
    setTimeout(() => updateBluetoothIndicator(false), 1500);
    setInterval(updateWifiIndicator, 1500);
    setInterval(() => updateBluetoothIndicator(false), 4000);

    // 1. Check main.py / Google STT environment
    try {
      const env = await window.radioAPI.checkEnv();
      if (env && env.ok) {
        ffmpegAvailable = Boolean(env.ffmpegAvailable);
        envDot.classList.add('ready');
        envText.textContent = 'STT: GOTOWY';
      } else {
        envDot.classList.add('error');
        envText.textContent = 'STT: BŁĄD';
        if (env && !env.keyExists && env.keyPath) {
          showError(`Brak pliku klucza Google Cloud: ${env.keyPath}`);
        } else if (env && env.error) {
          showError(env.error);
        }
      }
    } catch (err) {
      envDot.classList.add('error');
      envText.textContent = 'STT: BŁĄD';
      showError(err.message);
    }

    // 2. Check Ollama security agent (gemma4:e2b)
    try {
      const agent = await window.radioAPI.checkAgent();
      if (agent && agent.ok) {
        agentAvailable = true;
        agentDot.classList.add('ready');
        agentBadgeText.textContent = `AGENT: ${agent.model || 'gemma4:e2b'}`;
      } else {
        agentAvailable = false;
        agentDot.classList.add('error');
        agentBadgeText.textContent = 'AGENT: OFFLINE';
        if (agent && agent.error) {
          agentVerdictText.textContent = `Uwaga: ${agent.error}`;
        }
      }
    } catch (err) {
      agentAvailable = false;
      agentDot.classList.add('error');
      agentBadgeText.textContent = 'AGENT: BŁĄD';
      agentVerdictText.textContent = `Błąd sprawdzania agenta: ${err.message}`;
    }
  }

  init();
})();
