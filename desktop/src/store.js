const fs = require('fs');
const path = require('path');

const DEFAULTS = {
  mascotOnMinimize: true,
  hideInFullscreen: true,
  alwaysOnTop: true,
  muteBubbles: false,
  pauseAnimations: false,
  scale: 'M', // P: 120px, M: 180px, G: 240px
  sleepAfterMinutes: 15,
  position: null, // { x, y, displayId }
};

const SCALE_PX = {
  P: 120,
  M: 180,
  G: 240,
};

class DesktopStore {
  constructor(userDataDir) {
    this.filePath = path.join(userDataDir, 'hermione-desktop-config.json');
    this.data = this._load();
  }

  _load() {
    try {
      if (fs.existsSync(this.filePath)) {
        const parsed = JSON.parse(fs.readFileSync(this.filePath, 'utf-8'));
        return { ...DEFAULTS, ...(parsed || {}) };
      }
    } catch (_) {}
    return { ...DEFAULTS };
  }

  getAll() {
    return { ...this.data };
  }

  update(patch) {
    this.data = { ...this.data, ...(patch || {}) };
    try {
      fs.mkdirSync(path.dirname(this.filePath), { recursive: true });
      fs.writeFileSync(this.filePath, JSON.stringify(this.data, null, 2), 'utf-8');
    } catch (_) {}
    return this.getAll();
  }

  getSpriteSizePx() {
    return SCALE_PX[this.data.scale] || SCALE_PX.M;
  }
}

module.exports = {
  DesktopStore,
  SCALE_PX,
  DEFAULTS,
};
