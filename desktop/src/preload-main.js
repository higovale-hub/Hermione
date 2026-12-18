const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('hermioneDesktop', {
  isDesktop: true,
  pushAgentState: (stateJson) => ipcRenderer.send('desktop:agent-state', stateJson),
  minimizeToMascot: () => ipcRenderer.send('desktop:minimize-to-mascot'),
  updateSettings: (settingsJson) => ipcRenderer.send('desktop:update-settings', settingsJson),
  setMode: (mode) => ipcRenderer.send('desktop:set-mode', mode),
  onQuickCommand: (cb) => {
    ipcRenderer.on('main:quick-command', (_e, cmd) => cb(String(cmd || '')));
  },
  onModeChanged: (cb) => {
    ipcRenderer.on('main:mode-changed', (_e, mode) => cb(String(mode || 'nerd')));
  },
  onStateSync: (cb) => {
    ipcRenderer.on('main:state-sync', (_e, stateJson) => cb(String(stateJson || '{}')));
  },
});
