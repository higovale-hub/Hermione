(() => {
  const api = window.hermioneOverlay;
  if (!api) return;

  const mascotWrap = document.getElementById('mascot-wrap');
  const spriteA = document.getElementById('sprite-a');
  const spriteB = document.getElementById('sprite-b');
  const zzzBadge = document.getElementById('zzz-badge');
  const bubble = document.getElementById('bubble');
  const bubblePill = document.getElementById('bubble-state-pill');
  const bubbleText = document.getElementById('bubble-text');
  const bubbleClose = document.getElementById('bubble-close');
  const quickForm = document.getElementById('quick-form');
  const quickInput = document.getElementById('quick-input');

  let activeLayer = 'a';
  let currentAssetUrl = '';
  let config = {
    scalePx: 180,
    muteBubbles: false,
    pauseAnimations: false,
    assetsBaseUrl: '',
  };
  let isBubbleOpen = false;
  let isDragging = false;
  let pointerDown = false;
  let downX = 0;
  let downY = 0;
  let movedDuringPress = false;
  let lastInteractive = false;
  let clickTimer = null;

  // Offscreen alpha canvas for exact silhouette hit-testing (selective click-through RF-10)
  const hitCanvas = document.createElement('canvas');
  hitCanvas.width = 128;
  hitCanvas.height = 128;
  const hitCtx = hitCanvas.getContext('2d', { willReadFrequently: true });
  let hitCanvasReady = false;

  function updateHitCanvas(imgEl) {
    try {
      hitCtx.clearRect(0, 0, hitCanvas.width, hitCanvas.height);
      hitCtx.drawImage(imgEl, 0, 0, hitCanvas.width, hitCanvas.height);
      hitCanvasReady = true;
    } catch (_) {
      hitCanvasReady = false;
    }
  }

  function isPointOverMascotSilhouette(clientX, clientY) {
    const rect = mascotWrap.getBoundingClientRect();
    if (
      clientX < rect.left ||
      clientX > rect.right ||
      clientY < rect.top ||
      clientY > rect.bottom
    ) {
      return false;
    }
    if (!hitCanvasReady) return true;
    const nx = Math.floor(((clientX - rect.left) / rect.width) * hitCanvas.width);
    const ny = Math.floor(((clientY - rect.top) / rect.height) * hitCanvas.height);
    if (nx < 0 || ny < 0 || nx >= hitCanvas.width || ny >= hitCanvas.height) {
      return false;
    }
    try {
      const alpha = hitCtx.getImageData(nx, ny, 1, 1).data[3];
      return alpha > 20;
    } catch (_) {
      return true;
    }
  }

  function isPointOverBubble(clientX, clientY) {
    if (!isBubbleOpen || bubble.classList.contains('hidden')) return false;
    const rect = bubble.getBoundingClientRect();
    return (
      clientX >= rect.left &&
      clientX <= rect.right &&
      clientY >= rect.top &&
      clientY <= rect.bottom
    );
  }

  function setInteractive(interactive) {
    if (interactive === lastInteractive) return;
    lastInteractive = interactive;
    api.setInteractive(interactive);
  }

  function crossfadeTo(url) {
    if (!url || url === currentAssetUrl) return;
    currentAssetUrl = url;
    const incoming = activeLayer === 'a' ? spriteB : spriteA;
    const outgoing = activeLayer === 'a' ? spriteA : spriteB;

    incoming.onload = () => {
      updateHitCanvas(incoming);
      incoming.classList.add('active');
      outgoing.classList.remove('active');
      activeLayer = activeLayer === 'a' ? 'b' : 'a';
    };
    incoming.src = url;
  }

  function applyState(snap) {
    if (!snap) return;
    document.documentElement.style.setProperty(
      '--transition-ms',
      `${snap.transitionMs || 200}ms`
    );

    const baseUrl = config.assetsBaseUrl || '';
    if (baseUrl && snap.assetFile) {
      crossfadeTo(`${baseUrl}/${snap.assetFile}`);
    }

    const animClasses = [
      'anim-breathe',
      'anim-type',
      'anim-speak',
      'anim-think',
      'anim-bounce',
      'anim-droop',
      'anim-shake',
      'anim-sleep',
      'anim-tilt',
    ];
    mascotWrap.classList.remove(...animClasses);
    mascotWrap.classList.add(`anim-${snap.animation || 'breathe'}`);

    if (snap.state === 'sleeping') {
      zzzBadge.classList.remove('hidden');
    } else {
      zzzBadge.classList.add('hidden');
    }

    bubblePill.textContent = snap.label || snap.state || 'Ociosa';
    if (snap.bubbleText && snap.bubbleText.trim()) {
      bubbleText.textContent = snap.bubbleText.trim();
      if (!config.muteBubbles && snap.source !== 'inactivity') {
        openBubble(false);
      }
    }
  }

  function openBubble(focusInput = true) {
    isBubbleOpen = true;
    bubble.classList.remove('hidden');
    if (focusInput) {
      setTimeout(() => quickInput.focus(), 40);
    }
  }

  function closeBubble() {
    isBubbleOpen = false;
    bubble.classList.add('hidden');
    setInteractive(false);
  }

  // Selective click-through tracking (RF-10)
  window.addEventListener('mousemove', (e) => {
    if (isDragging) {
      api.dragMove(e.screenX, e.screenY);
      return;
    }
    if (pointerDown) {
      const dist = Math.hypot(e.screenX - downX, e.screenY - downY);
      if (dist > 5) {
        movedDuringPress = true;
        isDragging = true;
        mascotWrap.classList.add('dragging');
        api.dragStart(downX, downY);
        api.dragMove(e.screenX, e.screenY);
        return;
      }
    }
    const over =
      isPointOverBubble(e.clientX, e.clientY) ||
      isPointOverMascotSilhouette(e.clientX, e.clientY);
    setInteractive(over);
  });

  mascotWrap.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    if (!isPointOverMascotSilhouette(e.clientX, e.clientY)) return;
    pointerDown = true;
    movedDuringPress = false;
    downX = e.screenX;
    downY = e.screenY;
    api.wakeUp();
  });

  window.addEventListener('mouseup', () => {
    if (isDragging) {
      isDragging = false;
      pointerDown = false;
      mascotWrap.classList.remove('dragging');
      api.dragEnd();
      return;
    }
    if (pointerDown) {
      pointerDown = false;
      if (!movedDuringPress) {
        if (clickTimer) {
          clearTimeout(clickTimer);
          clickTimer = null;
          // Double-click -> restore main window (RF-13)
          closeBubble();
          api.restoreMain();
        } else {
          clickTimer = setTimeout(() => {
            clickTimer = null;
            // Single-click -> toggle compact floating bubble (RF-13)
            if (isBubbleOpen) {
              closeBubble();
            } else {
              openBubble(true);
            }
          }, 230);
        }
      }
    }
  });

  // Right-click -> full native Windows context menu (RF-13)
  window.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    if (
      isPointOverBubble(e.clientX, e.clientY) ||
      isPointOverMascotSilhouette(e.clientX, e.clientY)
    ) {
      api.openContextMenu();
    }
  });

  bubbleClose.addEventListener('click', () => closeBubble());

  quickForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const cmd = quickInput.value.trim();
    if (!cmd) return;
    quickInput.value = '';
    bubbleText.textContent = `Enviado: "${cmd}"`;
    api.sendQuickCommand(cmd);
  });

  api.onConfigUpdate((nextCfg) => {
    config = { ...config, ...(nextCfg || {}) };
    if (config.scalePx) {
      document.documentElement.style.setProperty('--sprite-size', `${config.scalePx}px`);
    }
    document.body.classList.toggle('paused', Boolean(config.pauseAnimations));
  });

  api.onStateUpdate((snap) => applyState(snap));

  api.onVisibilityChange((visible) => {
    // Pause animations when overlay is hidden (RNF-01)
    document.body.classList.toggle('paused', !visible || Boolean(config.pauseAnimations));
    if (!visible) closeBubble();
  });
})();
