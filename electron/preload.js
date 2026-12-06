const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('radioAPI', {
  checkEnv: () => ipcRenderer.invoke('radio:check-env'),
  transcribe: (payload) => ipcRenderer.invoke('radio:transcribe', payload),
  openTranscriptFile: () => ipcRenderer.invoke('radio:open-transcript'),
  onStatus: (callback) => {
    const handler = (_event, message) => callback(message);
    ipcRenderer.on('radio:status', handler);
    return () => ipcRenderer.removeListener('radio:status', handler);
  },

  // Security agent (Ollama gemma4:e2b) & notatki.txt
  checkAgent: () => ipcRenderer.invoke('agent:check'),
  analyzeSecurity: (payload) => ipcRenderer.invoke('agent:analyze', payload),
  onAgentStatus: (callback) => {
    const handler = (_event, message) => callback(message);
    ipcRenderer.on('agent:status', handler);
    return () => ipcRenderer.removeListener('agent:status', handler);
  },
  readNotes: () => ipcRenderer.invoke('notes:read'),
  openNotesFile: () => ipcRenderer.invoke('notes:open'),

  // Laptop Wi-Fi status
  checkWifi: () => ipcRenderer.invoke('system:check-wifi'),

  // Offline Bluetooth alerts (Android BLE)
  getBluetoothStatus: () => ipcRenderer.invoke('bt:status'),
  refreshBluetooth: () => ipcRenderer.invoke('bt:refresh'),
  sendTestBluetoothPush: () => ipcRenderer.invoke('bt:test-push'),

  // Link queue & offline snapshots
  getLinksState: () => ipcRenderer.invoke('links:get-state'),
  addLink: (url) => ipcRenderer.invoke('links:add', { url }),
  removeLink: (id) => ipcRenderer.invoke('links:remove', { id }),
  captureLinkQueue: (payload) => ipcRenderer.invoke('links:capture-queue', payload),
  openSnapshotFile: (htmlPath) => ipcRenderer.invoke('snapshots:open-file', { htmlPath }),
  openSnapshotsFolder: () => ipcRenderer.invoke('snapshots:open-folder'),
  onSnapshotsProgress: (callback) => {
    const handler = (_event, update) => callback(update);
    ipcRenderer.on('snapshots:progress', handler);
    return () => ipcRenderer.removeListener('snapshots:progress', handler);
  },

  minimizeWindow: () => ipcRenderer.send('window:minimize'),
  closeWindow: () => ipcRenderer.send('window:close'),
});
