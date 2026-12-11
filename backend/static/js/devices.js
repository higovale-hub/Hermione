/**
 * Hermione Devices - IoT device management UI
 */
window.Devices = (() => {
    let pollInterval = null;

    async function refresh() {
        const grid = document.getElementById('devices-grid');
        try {
            const devices = await API.get('/devices/');

            if (!devices || devices.length === 0) {
                grid.innerHTML = `
                    <div class="text-center py-12 col-span-full">
                        <svg class="w-12 h-12 mx-auto text-gray-600 mb-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 3v2m6-2v2M9 19v2m6-2v2M5 9H3m2 6H3m18-6h-2m2 6h-2M7 19h10a2 2 0 002-2V7a2 2 0 00-2-2H7a2 2 0 00-2 2v10a2 2 0 002 2z"/>
                        </svg>
                        <p class="text-gray-500">Nenhum dispositivo conectado</p>
                        <p class="text-gray-600 text-sm mt-1">Conecte um ESP32 ao MQTT broker</p>
                    </div>
                `;
                return;
            }

            grid.innerHTML = devices.map(device => renderDevice(device)).join('');
        } catch (e) {
            grid.innerHTML = `<div class="text-red-400 col-span-full">Erro ao carregar dispositivos: ${e.message}</div>`;
        }
    }

    function renderDevice(device) {
        const isOnline = device.status === 'online';
        const statusColor = isOnline ? 'bg-green-500' : 'bg-gray-500';
        const statusText = isOnline ? 'Online' : 'Offline';
        const borderColor = isOnline ? 'border-gray-600' : 'border-gray-700';

        const icon = getDeviceIcon(device.type);
        const state = device.state || {};
        const relay = state.relay || 'off';
        const brightness = state.brightness;

        return `
            <div class="device-card bg-gray-800 rounded-xl border ${borderColor} p-4">
                <div class="flex items-start justify-between mb-3">
                    <div class="flex items-center gap-2">
                        <span class="text-2xl">${icon}</span>
                        <div>
                            <h3 class="font-medium text-white text-sm">${device.name}</h3>
                            <p class="text-xs text-gray-500">${device.device_id}</p>
                        </div>
                    </div>
                    <span class="flex items-center gap-1">
                        <span class="w-2 h-2 rounded-full ${statusColor}"></span>
                        <span class="text-xs text-gray-400">${statusText}</span>
                    </span>
                </div>

                ${relay ? `<p class="text-xs text-gray-400 mb-3">Estado: <span class="${relay === 'on' ? 'text-green-400' : 'text-gray-500'}">${relay}</span></p>` : ''}

                <div class="flex gap-2 mt-2">
                    <button onclick="window.Devices.sendCommand('${device.device_id}', 'turn_on')"
                        class="flex-1 text-xs py-2 px-3 rounded-lg ${isOnline ? 'bg-green-700 hover:bg-green-600 text-white' : 'bg-gray-700 text-gray-500 cursor-not-allowed'}" ${!isOnline ? 'disabled' : ''}>
                        Ligar
                    </button>
                    <button onclick="window.Devices.sendCommand('${device.device_id}', 'turn_off')"
                        class="flex-1 text-xs py-2 px-3 rounded-lg ${isOnline ? 'bg-red-700 hover:bg-red-600 text-white' : 'bg-gray-700 text-gray-500 cursor-not-allowed'}" ${!isOnline ? 'disabled' : ''}>
                        Desligar
                    </button>
                    <button onclick="window.Devices.sendCommand('${device.device_id}', 'status')"
                        class="text-xs py-2 px-3 rounded-lg ${isOnline ? 'bg-gray-700 hover:bg-gray-600 text-gray-300' : 'bg-gray-700 text-gray-500 cursor-not-allowed'}" ${!isOnline ? 'disabled' : ''}>
                        Status
                    </button>
                </div>
            </div>
        `;
    }

    function getDeviceIcon(type) {
        const icons = {
            'light': '💡',
            'switch': '🔌',
            'sensor': '🌡️',
            'camera': '📷',
            'fan': '🌀',
            'lock': '🔒',
        };
        return icons[type] || '📟';
    }

    async function sendCommand(deviceId, action, params = {}) {
        try {
            const result = await API.postJson('/devices/command', {
                device_id: deviceId,
                action: action,
                params: params,
            });

            if (result.success) {
                window.App.toast(`Comando "${action}" enviado para ${deviceId}`, 'success');
                // Refresh after a short delay to see updated state
                setTimeout(refresh, 1000);
            } else {
                window.App.toast(result.message, 'error');
            }
        } catch (e) {
            window.App.toast('Erro ao enviar comando: ' + e.message, 'error');
        }
    }

    function startPolling() {
        refresh();
        pollInterval = setInterval(refresh, 10000); // Every 10s
    }

    function stopPolling() {
        if (pollInterval) {
            clearInterval(pollInterval);
            pollInterval = null;
        }
    }

    return { refresh, sendCommand, startPolling, stopPolling };
})();
