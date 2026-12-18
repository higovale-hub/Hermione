const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('hermioneOverlay', {
  setInteractive: (interactive) => ipcRenderer.send('overlay:set-interactive', Boolean(interactive)),
  restoreMain: () => ipcRenderer.send('overlay:restore-main'),
  openContextMenu: () => ipcRenderer.send('overlay:context-menu'),
  sendQuickCommand: (text) => ipcRenderer.send('overlay:quick-command', String(text || '')),
  dragStart: (screenX, screenY) => ipcRenderer.send('overlay:drag-start', { screenX, screenY }),
  dragMove: (screenX, screenY) => ipcRenderer.send('overlay:drag-move', { screenX, screenY }),
  dragEnd: () => ipcRenderer.send('overlay:drag-end'),
  wakeUp: () => ipcRenderer.send('overlay:wake-up'),
  onStateUpdate: (cb) => {
    ipcRenderer.on('overlay:state', (_e, payload) => cb(payload));
  },
  onConfigUpdate: (cb) => {
    ipcRenderer.on('overlay:config', (_e, cfg) => cb(cfg));
  },
  onVisibilityChange: (cb) => {
    ipcRenderer.on('overlay:visibility', (_e, visible) => cb(Boolean(visible)));
  },
});
