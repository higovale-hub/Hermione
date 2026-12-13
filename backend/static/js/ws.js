/**
 * Hermione WebSocket - Real-time connection manager
 */
window.WS = (() => {
    let socket = null;
    let reconnectTimeout = null;
    let messageHandler = null;

    function connect() {
        const token = API.getToken();
        if (!token) return;

        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${window.location.host}/api/v1/conversation/ws?token=${encodeURIComponent(token)}&stream=true`;

        try {
            socket = new WebSocket(wsUrl);

            socket.onopen = () => {
                updateStatus(true);
                console.log('[WS] Connected');
            };

            socket.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    if (messageHandler) {
                        messageHandler(data);
                    }
                } catch (e) {
                    console.error('[WS] Parse error:', e);
                }
            };

            socket.onclose = (event) => {
                updateStatus(false);
                console.log('[WS] Disconnected:', event.code);
                // Auto-reconnect after 3s (unless intentional)
                if (event.code !== 1000 && API.isAuthenticated()) {
                    reconnectTimeout = setTimeout(connect, 3000);
                }
            };

            socket.onerror = (err) => {
                console.error('[WS] Error:', err);
                updateStatus(false);
            };
        } catch (e) {
            console.error('[WS] Connection failed:', e);
            updateStatus(false);
        }
    }

    function disconnect() {
        if (reconnectTimeout) {
            clearTimeout(reconnectTimeout);
            reconnectTimeout = null;
        }
        if (socket) {
            socket.close(1000, 'User logout');
            socket = null;
        }
        updateStatus(false);
    }

    function send(message) {
        if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send(message);
            return true;
        }
        return false;
    }

    function onMessage(handler) {
        messageHandler = handler;
    }

    function isConnected() {
        return socket && socket.readyState === WebSocket.OPEN;
    }

    function updateStatus(connected) {
        const el = document.getElementById('ws-status');
        if (connected) {
            el.innerHTML = 'WebSocket: <span class="text-green-400">●</span> conectado';
        } else {
            el.innerHTML = 'WebSocket: <span class="text-gray-400">●</span> desconectado';
        }
    }

    return { connect, disconnect, send, onMessage, isConnected };
})();
