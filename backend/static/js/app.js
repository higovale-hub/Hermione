/**
 * Hermione App - Main router and initialization
 */
window.App = (() => {
    let currentView = 'chat';
    let healthInterval = null;

    function init() {
        Chat.init();
        WS.connect();
        navigate('chat');
        startHealthCheck();
        addWelcomeMessage();
    }

    function navigate(view) {
        currentView = view;

        // Hide all views
        document.querySelectorAll('.view').forEach(v => v.classList.add('hidden'));

        // Show selected view
        const el = document.getElementById(`view-${view}`);
        if (el) {
            el.classList.remove('hidden');
            el.classList.add('flex');
        }

        // Update nav buttons
        document.querySelectorAll('.nav-btn').forEach(btn => btn.classList.remove('active'));
        const activeBtn = document.querySelector(`[data-nav="${view}"]`);
        if (activeBtn) activeBtn.classList.add('active');

        // View-specific actions
        if (view === 'devices') {
            Devices.startPolling();
        } else {
            Devices.stopPolling();
        }

        if (view === 'routines') {
            Routines.refresh();
        }

        if (view === 'integrations' && window.Integrations) {
            Integrations.refresh();
        }

        if (view === 'status') {
            refreshStatus();
        }
    }

    async function refreshStatus() {
        const container = document.getElementById('status-content');
        try {
            const [health, llm] = await Promise.all([
                fetch('/health').then(r => r.json()),
                API.get('/llm/status').catch(() => null),
            ]);

            const serviceCards = Object.entries(health.services || {}).map(([name, status]) => {
                const isUp = status === 'up';
                return `
                    <div class="bg-gray-800 rounded-xl border ${isUp ? 'border-green-800' : 'border-red-800'} p-4 flex items-center justify-between">
                        <div class="flex items-center gap-3">
                            <span class="w-3 h-3 rounded-full ${isUp ? 'bg-green-500' : 'bg-red-500'}"></span>
                            <span class="font-medium capitalize">${name}</span>
                        </div>
                        <span class="text-sm ${isUp ? 'text-green-400' : 'text-red-400'}">${status}</span>
                    </div>
                `;
            }).join('');

            let llmSection = '';
            if (llm) {
                const providersHtml = Object.entries(llm.providers || {}).map(([pName, info]) => {
                    const active = info.configured;
                    return `
                        <div class="bg-gray-800 rounded-xl border ${active ? 'border-hermione-700' : 'border-gray-700'} p-3 flex items-center justify-between">
                            <div>
                                <div class="font-medium capitalize text-sm">${pName}</div>
                                <div class="text-xs text-gray-400">${info.model || '-'}</div>
                            </div>
                            <span class="text-xs px-2 py-0.5 rounded ${active ? 'bg-hermione-900 text-hermione-200' : 'bg-gray-700 text-gray-400'}">
                                ${active ? 'Configurado' : 'Inativo'}
                            </span>
                        </div>
                    `;
                }).join('');

                const routingRows = Object.entries(llm.routing || {}).map(([role, chain]) => `
                    <div class="flex items-center justify-between text-xs py-1 border-b border-gray-700/60">
                        <span class="text-gray-300 font-mono">${role}</span>
                        <span class="text-hermione-300">${chain.length ? chain.join(' → ') : 'mock'}</span>
                    </div>
                `).join('');

                llmSection = `
                    <h3 class="text-sm font-medium text-gray-400 mt-6 mb-3 uppercase tracking-wider">Multi-IA & Roteamento (ativo: ${llm.provider} | modo: ${llm.mode})</h3>
                    <div class="grid grid-cols-1 md:grid-cols-2 gap-3 mb-4">${providersHtml}</div>
                    <div class="bg-gray-800 rounded-xl border border-gray-700 p-4">
                        <div class="text-xs text-gray-400 uppercase mb-2">Cadeia de Fallback por Tarefa</div>
                        ${routingRows}
                    </div>
                `;
            }

            container.innerHTML = `
                <div class="bg-gray-800 rounded-xl border border-gray-700 p-6 mb-6">
                    <div class="flex items-center gap-3 mb-2">
                        <span class="w-4 h-4 rounded-full ${health.status === 'healthy' ? 'bg-green-500' : 'bg-yellow-500'}"></span>
                        <h3 class="text-lg font-semibold">${health.status === 'healthy' ? 'Sistema Saudável' : 'Sistema Degradado'}</h3>
                    </div>
                    <p class="text-sm text-gray-400">Serviço: ${health.service} | Status: ${health.status}</p>
                </div>
                <h3 class="text-sm font-medium text-gray-400 mb-3 uppercase tracking-wider">Serviços</h3>
                <div class="space-y-3">
                    ${serviceCards}
                </div>
                ${llmSection}
            `;
        } catch (e) {
            container.innerHTML = `
                <div class="bg-red-900/20 border border-red-700 rounded-xl p-6 text-center">
                    <p class="text-red-400 font-medium">Backend não está respondendo</p>
                    <p class="text-red-500 text-sm mt-1">Verifique se o Docker está rodando (start.bat)</p>
                </div>
            `;
        }
    }

    function startHealthCheck() {
        checkHealth();
        healthInterval = setInterval(checkHealth, 30000);
    }

    async function checkHealth() {
        const indicator = document.getElementById('health-indicator');
        try {
            const resp = await fetch('/health');
            const data = await resp.json();
            if (data.status === 'healthy') {
                indicator.className = 'w-2 h-2 rounded-full bg-green-500';
                indicator.title = 'Sistema saudável';
            } else {
                indicator.className = 'w-2 h-2 rounded-full bg-yellow-500';
                indicator.title = 'Sistema degradado';
            }
        } catch {
            indicator.className = 'w-2 h-2 rounded-full bg-red-500';
            indicator.title = 'Backend offline';
        }
    }

    function addWelcomeMessage() {
        Chat.addMessage('assistant',
            'Olá! Eu sou a Hermione, sua assistente inteligente. 💜\n\nPode falar comigo por texto ou voz. Também posso controlar seus dispositivos IoT. Como posso te ajudar?');
    }

    function toast(message, type = 'info') {
        const container = document.getElementById('toast-container');
        const colors = {
            success: 'bg-green-800 border-green-600 text-green-100',
            error: 'bg-red-800 border-red-600 text-red-100',
            info: 'bg-gray-800 border-gray-600 text-gray-100',
        };

        const div = document.createElement('div');
        div.className = `toast-enter border rounded-lg px-4 py-3 text-sm shadow-lg ${colors[type] || colors.info}`;
        div.textContent = message;
        container.appendChild(div);

        setTimeout(() => {
            div.style.opacity = '0';
            div.style.transition = 'opacity 0.3s';
            setTimeout(() => div.remove(), 300);
        }, 4000);
    }

    // Boot
    document.addEventListener('DOMContentLoaded', async () => {
        if (await Auth.checkAuth()) {
            init();
        }
    });

    return { init, navigate, toast };
})();
