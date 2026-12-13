/**
 * Hermione Routines - CRUD panel for smart-home automations
 */
window.Routines = (() => {
    async function refresh() {
        const listEl = document.getElementById('routines-list');
        if (!listEl) return;
        listEl.innerHTML = '<div class="text-gray-500 text-center py-8">Carregando rotinas...</div>';
        try {
            const routines = await API.get('/routines');
            render(routines);
        } catch (e) {
            listEl.innerHTML = '<div class="text-red-400 text-center py-8">Erro ao carregar rotinas.</div>';
        }
    }

    function render(routines) {
        const listEl = document.getElementById('routines-list');
        if (!routines || routines.length === 0) {
            listEl.innerHTML = `
                <div class="bg-gray-800/60 border border-gray-700 rounded-xl p-8 text-center text-gray-400">
                    Nenhuma rotina cadastrada ainda. Crie uma abaixo ou peça no chat: <em>"Crie uma rotina para ligar a luz da sala às 18h"</em>.
                </div>
            `;
            return;
        }

        listEl.innerHTML = routines.map((r) => {
            const triggerDesc = r.trigger_type === 'time'
                ? `⏰ ${r.trigger_config?.time || '--:--'} (${(r.trigger_config?.days || []).join(', ') || 'todos os dias'})`
                : `📡 ${r.trigger_config?.field || 'estado'} ${r.trigger_config?.operator || '=='} ${r.trigger_config?.value ?? ''}`;
            const actionsDesc = (r.actions || [])
                .map(a => `${a.action} → ${a.device_id}`)
                .join(' | ');
            const badge = r.enabled
                ? '<span class="text-xs px-2 py-0.5 rounded bg-green-900 text-green-300">Ativa</span>'
                : '<span class="text-xs px-2 py-0.5 rounded bg-gray-700 text-gray-400">Pausada</span>';

            return `
                <div class="bg-gray-800 border border-gray-700 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                    <div>
                        <div class="flex items-center gap-2">
                            <h3 class="font-medium text-white">${escapeHtml(r.name)}</h3>
                            ${badge}
                        </div>
                        <p class="text-xs text-gray-400 mt-1">${escapeHtml(triggerDesc)} • ${escapeHtml(actionsDesc)}</p>
                    </div>
                    <div class="flex items-center gap-2">
                        <button onclick="window.Routines.toggle('${r.id}')"
                            class="px-3 py-1.5 text-xs rounded-lg bg-gray-700 hover:bg-gray-600 text-gray-200 transition-colors">
                            ${r.enabled ? 'Pausar' : 'Ativar'}
                        </button>
                        <button onclick="window.Routines.remove('${r.id}')"
                            class="px-3 py-1.5 text-xs rounded-lg bg-red-900/50 hover:bg-red-800 text-red-200 transition-colors">
                            Excluir
                        </button>
                    </div>
                </div>
            `;
        }).join('');
    }

    async function createFromForm() {
        const name = document.getElementById('routine-name').value.trim();
        const time = document.getElementById('routine-time').value.trim();
        const deviceId = document.getElementById('routine-device').value.trim();
        const action = document.getElementById('routine-action').value;

        if (!name || !time || !deviceId) {
            App.toast('Preencha nome, horário e dispositivo da rotina.', 'error');
            return;
        }

        try {
            await API.postJson('/routines', {
                name,
                trigger_type: 'time',
                trigger_config: { time, days: [] },
                actions: [{ device_id: deviceId, action, params: {} }],
                enabled: true,
            });
            document.getElementById('routine-name').value = '';
            App.toast('Rotina criada com sucesso!', 'success');
            await refresh();
        } catch (e) {
            App.toast('Falha ao criar rotina.', 'error');
        }
    }

    async function toggle(id) {
        try {
            await API.request(`/routines/${id}/toggle`, { method: 'PATCH' });
            await refresh();
        } catch (e) {
            App.toast('Erro ao alternar rotina.', 'error');
        }
    }

    async function remove(id) {
        try {
            await API.request(`/routines/${id}`, { method: 'DELETE' });
            App.toast('Rotina removida.', 'info');
            await refresh();
        } catch (e) {
            App.toast('Erro ao remover rotina.', 'error');
        }
    }

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text || '';
        return div.innerHTML;
    }

    return { refresh, createFromForm, toggle, remove };
})();
