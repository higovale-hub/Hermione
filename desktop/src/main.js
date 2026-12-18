const http = require('http');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const {
  app,
  BrowserWindow,
  ipcMain,
  Menu,
  nativeImage,
  screen,
  Tray,
} = require('electron');

const { HermioneStateMachine } = require('./state-machine');
const { DesktopStore, SCALE_PX } = require('./store');
const { checkWindowsFullscreen } = require('./fullscreen-monitor');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const ASSETS_DIR = path.join(REPO_ROOT, 'assets', 'hermione');
const FLUTTER_WEB_BUILD = path.join(REPO_ROOT, 'app', 'build', 'web');
const REMOTE_FALLBACK_URL = 'https://main.d33vqi5actisb2.amplifyapp.com/';

let store = null;
let stateMachine = null;
let mainWindow = null;
let overlayWindow = null;
let tray = null;
let staticServer = null;
let isQuitting = false;
let currentMode = 'nerd';
let overlayManuallyHidden = false;
let hiddenByFullscreen = false;
let fullscreenInterval = null;
let dragOrigin = null;

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.webp': 'image/webp',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.wasm': 'application/wasm',
  '.ttf': 'font/ttf',
  '.otf': 'font/otf',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
};

function startLocalWebServer(webDir) {
  return new Promise((resolve) => {
    if (!fs.existsSync(path.join(webDir, 'index.html'))) {
      return resolve(null);
    }
    const server = http.createServer((req, res) => {
      const cleanPath = decodeURIComponent((req.url || '/').split('?')[0]);
      let filePath = path.join(webDir, cleanPath === '/' ? 'index.html' : cleanPath);
      if (!filePath.startsWith(webDir)) {
        res.writeHead(403);
        return res.end('Forbidden');
      }
      if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
        filePath = path.join(webDir, 'index.html');
      }
      const ext = path.extname(filePath).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME_TYPES[ext] || 'application/octet-stream' });
      fs.createReadStream(filePath).pipe(res);
    });
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      staticServer = server;
      resolve(`http://127.0.0.1:${addr.port}`);
    });
  });
}

function getOverlayDimensions() {
  const spritePx = store.getSpriteSizePx();
  const width = Math.max(276, spritePx + 40);
  const height = spritePx + 188;
  return { width, height, spritePx };
}

function getClampedOverlayBounds(desired = null) {
  const { width, height } = getOverlayDimensions();
  const displays = screen.getAllDisplays();
  const primary = screen.getPrimaryDisplay();

  let targetDisplay = primary;
  if (desired && desired.displayId != null) {
    const match = displays.find((d) => d.id === desired.displayId);
    if (match) targetDisplay = match;
  } else if (desired && typeof desired.x === 'number' && typeof desired.y === 'number') {
    targetDisplay = screen.getDisplayNearestPoint({ x: desired.x, y: desired.y }) || primary;
  }

  const wa = targetDisplay.workArea;
  // Default: bottom-right inside real workArea (above Windows taskbar)
  let x = desired && typeof desired.x === 'number' ? desired.x : wa.x + wa.width - width - 12;
  let y = desired && typeof desired.y === 'number' ? desired.y : wa.y + wa.height - height - 4;

  // Clamp strictly within visible workArea bounds (RNF-03)
  x = Math.max(wa.x, Math.min(x, wa.x + wa.width - width));
  y = Math.max(wa.y, Math.min(y, wa.y + wa.height - height));

  return {
    x: Math.round(x),
    y: Math.round(y),
    width,
    height,
    displayId: targetDisplay.id,
  };
}

function pushOverlayConfig() {
  if (!overlayWindow || overlayWindow.isDestroyed()) return;
  const cfg = store.getAll();
  overlayWindow.webContents.send('overlay:config', {
    ...cfg,
    scalePx: store.getSpriteSizePx(),
    assetsBaseUrl: pathToFileURL(ASSETS_DIR).href,
  });
}

function pushStateToOverlay(snap) {
  if (!overlayWindow || overlayWindow.isDestroyed()) return;
  overlayWindow.webContents.send('overlay:state', snap || stateMachine.getSnapshot());
}

function pushStateToMain(snap) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.webContents.send('main:state-sync', JSON.stringify(snap));
}

function createOverlayWindow() {
  const cfg = store.getAll();
  const bounds = getClampedOverlayBounds(cfg.position);

  overlayWindow = new BrowserWindow({
    x: bounds.x,
    y: bounds.y,
    width: bounds.width,
    height: bounds.height,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    skipTaskbar: true,
    alwaysOnTop: Boolean(cfg.alwaysOnTop),
    resizable: false,
    hasShadow: false,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload-overlay.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  if (cfg.alwaysOnTop) {
    overlayWindow.setAlwaysOnTop(true, 'screen-saver');
  }

  // Selective click-through enabled by default (RF-10)
  overlayWindow.setIgnoreMouseEvents(true, { forward: true });

  overlayWindow.loadFile(path.join(__dirname, 'overlay.html'));
  overlayWindow.webContents.on('did-finish-load', () => {
    pushOverlayConfig();
    pushStateToOverlay();
  });

  overlayWindow.on('closed', () => {
    overlayWindow = null;
  });
}

function showOverlay() {
  if (!overlayWindow || overlayWindow.isDestroyed()) {
    createOverlayWindow();
  }
  overlayManuallyHidden = false;
  hiddenByFullscreen = false;
  const bounds = getClampedOverlayBounds(store.getAll().position);
  overlayWindow.setBounds({
    x: bounds.x,
    y: bounds.y,
    width: bounds.width,
    height: bounds.height,
  });
  overlayWindow.showInactive();
  overlayWindow.webContents.send('overlay:visibility', true);
  pushOverlayConfig();
  pushStateToOverlay();
  startFullscreenWatcher();
}

function hideOverlay() {
  stopFullscreenWatcher();
  if (overlayWindow && !overlayWindow.isDestroyed()) {
    overlayWindow.webContents.send('overlay:visibility', false);
    overlayWindow.hide();
  }
}

function restoreMainWindow() {
  hideOverlay();
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function minimizeMainToMascot() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.hide();
  showOverlay();
}

function startFullscreenWatcher() {
  stopFullscreenWatcher();
  fullscreenInterval = setInterval(async () => {
    const cfg = store.getAll();
    if (!cfg.hideInFullscreen || overlayManuallyHidden || !overlayWindow || overlayWindow.isDestroyed()) {
      return;
    }
    const isFs = await checkWindowsFullscreen();
    if (isFs && !hiddenByFullscreen && overlayWindow.isVisible()) {
      hiddenByFullscreen = true;
      overlayWindow.webContents.send('overlay:visibility', false);
      overlayWindow.hide();
    } else if (!isFs && hiddenByFullscreen) {
      hiddenByFullscreen = false;
      overlayWindow.showInactive();
      overlayWindow.webContents.send('overlay:visibility', true);
    }
  }, 3000);
}

function stopFullscreenWatcher() {
  if (fullscreenInterval) {
    clearInterval(fullscreenInterval);
    fullscreenInterval = null;
  }
}

function buildContextMenuTemplate() {
  const cfg = store.getAll();
  const stateKeys = Object.keys(stateMachine.manifest.states);

  return [
    { label: 'Abrir Hermione', click: () => restoreMainWindow() },
    { type: 'separator' },
    {
      label: 'Trocar modo',
      submenu: [
        {
          label: '🎮 Nerd',
          type: 'radio',
          checked: currentMode === 'nerd',
          click: () => setPersonaMode('nerd'),
        },
        {
          label: '🔬 Cientista',
          type: 'radio',
          checked: currentMode === 'scientist',
          click: () => setPersonaMode('scientist'),
        },
        {
          label: '🎮🔬 Misto',
          type: 'radio',
          checked: currentMode === 'mixed',
          click: () => setPersonaMode('mixed'),
        },
      ],
    },
    {
      label: 'Testar expressão',
      submenu: stateKeys.map((key) => {
        const meta = stateMachine.manifest.states[key] || {};
        return {
          label: `${meta.label || key} (${key})`,
          click: () => {
            const snap = stateMachine.transition(
              {
                state: key,
                source: 'test-menu',
                bubbleText: `Expressão de teste: ${meta.label || key}`,
              },
              { force: true }
            );
            pushStateToMain(snap);
          },
        };
      }),
    },
    {
      label: 'Tamanho',
      submenu: ['P', 'M', 'G'].map((sz) => ({
        label: `${sz === 'P' ? 'Pequeno' : sz === 'M' ? 'Médio' : 'Grande'} (${SCALE_PX[sz]}px)`,
        type: 'radio',
        checked: cfg.scale === sz,
        click: () => applySettingsPatch({ scale: sz }),
      })),
    },
    { type: 'separator' },
    {
      label: 'Fixar sempre no topo',
      type: 'checkbox',
      checked: Boolean(cfg.alwaysOnTop),
      click: (item) => applySettingsPatch({ alwaysOnTop: item.checked }),
    },
    {
      label: 'Silenciar balões',
      type: 'checkbox',
      checked: Boolean(cfg.muteBubbles),
      click: (item) => applySettingsPatch({ muteBubbles: item.checked }),
    },
    {
      label: 'Pausar animações',
      type: 'checkbox',
      checked: Boolean(cfg.pauseAnimations),
      click: (item) => applySettingsPatch({ pauseAnimations: item.checked }),
    },
    {
      label: 'Ocultar em tela cheia',
      type: 'checkbox',
      checked: Boolean(cfg.hideInFullscreen),
      click: (item) => applySettingsPatch({ hideInFullscreen: item.checked }),
    },
    { type: 'separator' },
    {
      label: 'Ocultar mascote',
      click: () => {
        overlayManuallyHidden = true;
        hideOverlay();
      },
    },
    {
      label: 'Sair',
      click: () => {
        isQuitting = true;
        app.quit();
      },
    },
  ];
}

function setPersonaMode(mode) {
  currentMode = mode;
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('main:mode-changed', mode);
  }
}

function applySettingsPatch(patch) {
  const next = store.update(patch);
  if (typeof patch.sleepAfterMinutes === 'number') {
    stateMachine.setSleepMinutes(patch.sleepAfterMinutes);
  }
  if (overlayWindow && !overlayWindow.isDestroyed()) {
    overlayWindow.setAlwaysOnTop(Boolean(next.alwaysOnTop), next.alwaysOnTop ? 'screen-saver' : 'normal');
    if (patch.scale) {
      const bounds = getClampedOverlayBounds(next.position);
      overlayWindow.setBounds({
        x: bounds.x,
        y: bounds.y,
        width: bounds.width,
        height: bounds.height,
      });
    }
    pushOverlayConfig();
  }
  rebuildTrayMenu();
}

function rebuildTrayMenu() {
  if (!tray) return;
  const menu = Menu.buildFromTemplate([
    { label: 'Abrir Hermione', click: () => restoreMainWindow() },
    {
      label: 'Mostrar Mascote',
      click: () => showOverlay(),
    },
    { type: 'separator' },
    ...buildContextMenuTemplate().slice(2),
  ]);
  tray.setContextMenu(menu);
}

function createTray() {
  const iconPath = path.join(ASSETS_DIR, 'idle.png');
  let icon = nativeImage.createEmpty();
  if (fs.existsSync(iconPath)) {
    icon = nativeImage.createFromPath(iconPath).resize({ width: 32, height: 32 });
  }
  tray = new Tray(icon);
  tray.setToolTip('Hermione — Agente de IA');
  tray.on('click', () => restoreMainWindow());
  tray.on('double-click', () => restoreMainWindow());
  rebuildTrayMenu();
}

async function createMainWindow() {
  const appUrl =
    process.env.HERMIONE_APP_URL ||
    (await startLocalWebServer(FLUTTER_WEB_BUILD)) ||
    REMOTE_FALLBACK_URL;

  const iconPath = path.join(ASSETS_DIR, 'idle.png');

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 420,
    minHeight: 620,
    backgroundColor: '#0F111A',
    title: 'Hermione — Agente Inteligente',
    icon: fs.existsSync(iconPath) ? iconPath : undefined,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload-main.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  mainWindow.loadURL(appUrl);

  // RF-09: Intercept minimize event -> move to System Tray & show transparent mascot overlay
  mainWindow.on('minimize', (event) => {
    if (store.getAll().mascotOnMinimize) {
      event.preventDefault();
      minimizeMainToMascot();
    }
  });

  mainWindow.on('close', (event) => {
    if (!isQuitting && store.getAll().mascotOnMinimize) {
      event.preventDefault();
      minimizeMainToMascot();
    }
  });

  mainWindow.on('show', () => {
    hideOverlay();
  });
}

function registerIpcHandlers() {
  ipcMain.on('desktop:agent-state', (_e, rawJson) => {
    try {
      const parsed = typeof rawJson === 'string' ? JSON.parse(rawJson) : rawJson;
      stateMachine.transition(parsed, { force: true });
    } catch (_) {}
  });

  ipcMain.on('desktop:minimize-to-mascot', () => minimizeMainToMascot());

  ipcMain.on('desktop:update-settings', (_e, rawJson) => {
    try {
      const patch = typeof rawJson === 'string' ? JSON.parse(rawJson) : rawJson;
      applySettingsPatch(patch);
    } catch (_) {}
  });

  ipcMain.on('desktop:set-mode', (_e, mode) => {
    if (mode) currentMode = String(mode);
    rebuildTrayMenu();
  });

  ipcMain.on('overlay:set-interactive', (_e, interactive) => {
    if (!overlayWindow || overlayWindow.isDestroyed()) return;
    if (interactive) {
      overlayWindow.setIgnoreMouseEvents(false);
    } else {
      overlayWindow.setIgnoreMouseEvents(true, { forward: true });
    }
  });

  ipcMain.on('overlay:restore-main', () => restoreMainWindow());

  ipcMain.on('overlay:context-menu', () => {
    if (!overlayWindow || overlayWindow.isDestroyed()) return;
    const menu = Menu.buildFromTemplate(buildContextMenuTemplate());
    menu.popup({ window: overlayWindow });
  });

  ipcMain.on('overlay:quick-command', (_e, text) => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('main:quick-command', text);
    }
    stateMachine.transition(
      { state: 'thinking', source: 'overlay', bubbleText: 'Processando seu pedido...' },
      { force: true }
    );
  });

  ipcMain.on('overlay:wake-up', () => {
    if (stateMachine.current.state === 'sleeping') {
      stateMachine.transition({ state: 'idle', source: 'user' }, { force: true });
    }
  });

  // RF-10: Smooth dragging clamped inside visible workArea + persisted position
  ipcMain.on('overlay:drag-start', (_e, { screenX, screenY }) => {
    if (!overlayWindow || overlayWindow.isDestroyed()) return;
    const bounds = overlayWindow.getBounds();
    dragOrigin = {
      offsetX: screenX - bounds.x,
      offsetY: screenY - bounds.y,
    };
    stateMachine.transition({ state: 'dragging', source: 'drag' }, { force: true });
  });

  ipcMain.on('overlay:drag-move', (_e, { screenX, screenY }) => {
    if (!dragOrigin || !overlayWindow || overlayWindow.isDestroyed()) return;
    const clamped = getClampedOverlayBounds({
      x: screenX - dragOrigin.offsetX,
      y: screenY - dragOrigin.offsetY,
    });
    overlayWindow.setPosition(clamped.x, clamped.y);
  });

  ipcMain.on('overlay:drag-end', () => {
    if (!overlayWindow || overlayWindow.isDestroyed()) return;
    dragOrigin = null;
    const b = overlayWindow.getBounds();
    const disp = screen.getDisplayNearestPoint({ x: b.x, y: b.y });
    store.update({
      position: { x: b.x, y: b.y, displayId: disp ? disp.id : null },
    });
    stateMachine.transition({ state: 'idle', source: 'drag-end' }, { force: true });
  });
}

function registerDisplayListeners() {
  // RNF-03: Auto-reposition if a secondary monitor is disconnected or DPI scale changes
  const reclamp = () => {
    if (!overlayWindow || overlayWindow.isDestroyed()) return;
    const bounds = getClampedOverlayBounds(store.getAll().position);
    overlayWindow.setBounds({
      x: bounds.x,
      y: bounds.y,
      width: bounds.width,
      height: bounds.height,
    });
    store.update({
      position: { x: bounds.x, y: bounds.y, displayId: bounds.displayId },
    });
  };
  screen.on('display-removed', reclamp);
  screen.on('display-metrics-changed', reclamp);
}

app.whenReady().then(async () => {
  store = new DesktopStore(app.getPath('userData'));
  stateMachine = new HermioneStateMachine(ASSETS_DIR, {
    sleepAfterMinutes: store.getAll().sleepAfterMinutes,
    onChange: (snap) => pushStateToOverlay(snap),
  });

  registerIpcHandlers();
  registerDisplayListeners();
  createTray();
  createOverlayWindow();
  await createMainWindow();
});

app.on('before-quit', () => {
  isQuitting = true;
  stopFullscreenWatcher();
  if (stateMachine) stateMachine.dispose();
  if (staticServer) {
    try {
      staticServer.close();
    } catch (_) {}
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin' && isQuitting) {
    app.quit();
  }
});
