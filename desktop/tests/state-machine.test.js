const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');

const { HermioneStateMachine, loadManifest, resolveAssetFile } = require('../src/state-machine');
const { DesktopStore, SCALE_PX } = require('../src/store');

const ASSETS_DIR = path.resolve(__dirname, '..', '..', 'assets', 'hermione');

test('loadManifest loads all 9 Hermione states from assets/hermione/states.json', () => {
  const manifest = loadManifest(ASSETS_DIR);
  assert.equal(manifest.defaultState, 'idle');
  assert.equal(manifest.transitionMs, 200);
  const expected = [
    'idle',
    'typing',
    'speaking',
    'thinking',
    'happy',
    'sad',
    'angry',
    'sleeping',
    'dragging',
  ];
  for (const key of expected) {
    assert.ok(manifest.states[key], `Missing state ${key}`);
    const resolved = resolveAssetFile(ASSETS_DIR, manifest.states[key]);
    assert.ok(fs.existsSync(path.join(ASSETS_DIR, resolved)), `Resolved asset missing for ${key}: ${resolved}`);
  }
});

test('HermioneStateMachine enforces priority and TTL auto-return', async () => {
  const events = [];
  const sm = new HermioneStateMachine(ASSETS_DIR, {
    sleepAfterMinutes: 0,
    onChange: (snap) => events.push(snap.state),
  });

  // High-priority speaking blocks lower-priority thinking unless forced
  sm.transition({ state: 'speaking', bubbleText: 'Falando...' });
  assert.equal(sm.current.state, 'speaking');
  sm.transition({ state: 'thinking' });
  assert.equal(sm.current.state, 'speaking');

  // Dragging (priority 100) overrides speaking
  sm.transition({ state: 'dragging' });
  assert.equal(sm.current.state, 'dragging');

  // Force happy with short TTL -> returns to previous steady state ('speaking')
  sm.transition({ state: 'happy', ttlMs: 40 }, { force: true });
  assert.equal(sm.current.state, 'happy');
  await new Promise((r) => setTimeout(r, 80));
  assert.equal(sm.current.state, 'speaking');

  sm.dispose();
  assert.ok(events.includes('happy'));
});

test('DesktopStore persists mascot position, scale, and settings', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hermione-desktop-test-'));
  const store1 = new DesktopStore(tmpDir);
  assert.equal(store1.getSpriteSizePx(), SCALE_PX.M);

  store1.update({
    scale: 'G',
    alwaysOnTop: false,
    position: { x: 1600, y: 740, displayId: 1 },
  });

  const store2 = new DesktopStore(tmpDir);
  const loaded = store2.getAll();
  assert.equal(loaded.scale, 'G');
  assert.equal(store2.getSpriteSizePx(), SCALE_PX.G);
  assert.equal(loaded.alwaysOnTop, false);
  assert.deepEqual(loaded.position, { x: 1600, y: 740, displayId: 1 });
  fs.rmSync(tmpDir, { recursive: true, force: true });
});
