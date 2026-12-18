const fs = require('fs');
const path = require('path');

/**
 * Loads assets/hermione/states.json dynamically so new states (surprised, confused, etc.)
 * can be added without refactoring the state machine (RF-12).
 */
function loadManifest(assetsDir) {
  const manifestPath = path.join(assetsDir, 'states.json');
  try {
    const raw = fs.readFileSync(manifestPath, 'utf-8');
    const parsed = JSON.parse(raw);
    if (parsed && parsed.states && typeof parsed.states === 'object') {
      return {
        defaultState: parsed.defaultState || 'idle',
        transitionMs: Number(parsed.transitionMs) || 200,
        states: parsed.states,
      };
    }
  } catch (_) {}

  return {
    defaultState: 'idle',
    transitionMs: 200,
    states: {
      idle: { asset: 'idle.webp', fallback: 'idle.png', loop: true, priority: 10, label: 'Ociosa', animation: 'breathe' },
      typing: { asset: 'typing.webp', fallback: 'typing.png', loop: true, priority: 80, label: 'Teclando', animation: 'type' },
      speaking: { asset: 'speaking.webp', fallback: 'speaking.png', loop: true, priority: 90, label: 'Falando', animation: 'speak' },
      thinking: { asset: 'thinking.webp', fallback: 'thinking.png', loop: true, priority: 70, label: 'Pensando', animation: 'think' },
      happy: { asset: 'happy.webp', fallback: 'happy.png', loop: false, durationMs: 4000, priority: 60, label: 'Feliz', animation: 'bounce' },
      sad: { asset: 'sad.webp', fallback: 'thinking.png', loop: false, durationMs: 5000, priority: 60, label: 'Triste', animation: 'droop' },
      angry: { asset: 'angry.webp', fallback: 'angry.png', loop: false, durationMs: 4000, priority: 85, label: 'Com raiva', animation: 'shake' },
      sleeping: { asset: 'sleeping.webp', fallback: 'sleeping.png', loop: true, priority: 20, label: 'Dormindo', animation: 'sleep' },
      dragging: { asset: 'dragging.webp', fallback: 'idle.png', loop: true, priority: 100, label: 'Arrastando', animation: 'tilt' },
    },
  };
}

/**
 * Resolves the best existing sprite filename inside assetsDir, falling back safely
 * to `fallback` or `idle.png` if a dedicated art asset is pending.
 */
function resolveAssetFile(assetsDir, stateMeta) {
  const candidates = [stateMeta.asset, stateMeta.fallback, 'idle.webp', 'idle.png'].filter(Boolean);
  for (const file of candidates) {
    if (fs.existsSync(path.join(assetsDir, file))) {
      return file;
    }
  }
  return stateMeta.fallback || 'idle.png';
}

/**
 * Shared Single-Source-of-Truth State Machine (PRD Section 6 & RF-11/12).
 */
class HermioneStateMachine {
  constructor(assetsDir, { onChange = null, sleepAfterMinutes = 15 } = {}) {
    this.assetsDir = assetsDir;
    this.manifest = loadManifest(assetsDir);
    this.onChange = onChange;
    this.sleepAfterMinutes = sleepAfterMinutes;
    this._ttlTimer = null;
    this._sleepTimer = null;
    this._previousSteadyState = this.manifest.defaultState || 'idle';

    const defMeta = this.manifest.states[this._previousSteadyState] || { priority: 10 };
    this.current = {
      state: this._previousSteadyState,
      mood: 'neutral',
      source: 'system',
      bubbleText: '',
      priority: defMeta.priority || 10,
      ttlMs: null,
      updatedAt: new Date().toISOString(),
    };
    this._scheduleSleep();
  }

  getSnapshot() {
    const meta = this.manifest.states[this.current.state] || this.manifest.states.idle || {};
    return {
      ...this.current,
      transitionMs: this.manifest.transitionMs,
      label: meta.label || this.current.state,
      animation: meta.animation || 'breathe',
      assetFile: resolveAssetFile(this.assetsDir, meta),
    };
  }

  setSleepMinutes(minutes) {
    this.sleepAfterMinutes = Number(minutes) || 0;
    if (this.current.state === 'idle') {
      this._scheduleSleep();
    }
  }

  transition(input, { force = false } = {}) {
    const payload = typeof input === 'string' ? { state: input } : (input || {});
    const requested = payload.state && this.manifest.states[payload.state]
      ? payload.state
      : this.manifest.defaultState;
    const meta = this.manifest.states[requested] || { priority: 10, loop: true };
    const nextPriority = typeof payload.priority === 'number' ? payload.priority : (meta.priority || 10);

    if (
      !force &&
      this.current.state !== 'idle' &&
      this.current.state !== 'sleeping' &&
      nextPriority < this.current.priority
    ) {
      return this.getSnapshot();
    }

    if (meta.loop && requested !== 'dragging' && requested !== 'sleeping') {
      this._previousSteadyState = requested;
    }

    if (this._ttlTimer) {
      clearTimeout(this._ttlTimer);
      this._ttlTimer = null;
    }

    const ttlMs = payload.ttlMs != null ? payload.ttlMs : (meta.durationMs || null);
    this.current = {
      state: requested,
      mood: payload.mood || (['happy', 'sad', 'angry'].includes(requested) ? requested : 'neutral'),
      source: payload.source || 'agent',
      bubbleText: typeof payload.bubbleText === 'string' ? payload.bubbleText : '',
      priority: nextPriority,
      ttlMs,
      updatedAt: payload.updatedAt || new Date().toISOString(),
    };

    if (ttlMs && ttlMs > 0) {
      this._ttlTimer = setTimeout(() => {
        this.transition(
          {
            state: this._previousSteadyState || 'idle',
            source: 'ttl',
            bubbleText: '',
          },
          { force: true }
        );
      }, ttlMs);
    }

    if (requested === 'idle') {
      this._scheduleSleep();
    } else if (this._sleepTimer) {
      clearTimeout(this._sleepTimer);
      this._sleepTimer = null;
    }

    const snap = this.getSnapshot();
    if (typeof this.onChange === 'function') {
      this.onChange(snap);
    }
    return snap;
  }

  _scheduleSleep() {
    if (this._sleepTimer) {
      clearTimeout(this._sleepTimer);
      this._sleepTimer = null;
    }
    if (!this.sleepAfterMinutes || this.sleepAfterMinutes <= 0) return;
    this._sleepTimer = setTimeout(() => {
      if (this.current.state === 'idle') {
        this.transition({ state: 'sleeping', source: 'inactivity' }, { force: true });
      }
    }, this.sleepAfterMinutes * 60 * 1000);
  }

  dispose() {
    if (this._ttlTimer) clearTimeout(this._ttlTimer);
    if (this._sleepTimer) clearTimeout(this._sleepTimer);
  }
}

module.exports = {
  HermioneStateMachine,
  loadManifest,
  resolveAssetFile,
};
