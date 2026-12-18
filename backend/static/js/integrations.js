/**
 * Hermione Web Dashboard - Integrations, Morning Briefing, Long-Term Memories & Agent Audit Log
 */
window.Integrations = (() => {
    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text == null ? '' : String(text);
        return div.innerHTML;
    }

    async function refresh() {
        const container = document.getElementById('integrations-content');
        if (!container) return;
        container.innerHTML = '<div class="text-gray-400 text-sm">Carregando integrações e auditoria...</div>';

        const [google, telegram, routines, memories, audit, knowledge] = await Promise.all([
            API.get('/integrations/google/status').catch(() => ({ connected: false })),
            API.get('/integrations/telegram/status').catch(() => ({ connected: false })),
            API.get('/routines/').catch(() => []),
            API.get('/memories').catch(() => []),
            API.get('/actions/audit?limit=20').catch(() => ({ logs: [] })),
            API.get('/knowledge').catch(() => ({ sources: [] })),
        ]);

        let briefingTime = '07:30';
        let briefingCity = 'Rio de Janeiro';
        let briefingActive = true;
        if (Array.isArray(routines)) {
            const br = routines.find((r) => r.name === 'Briefing Matinal');
            if (br) {
                briefingActive = br.is_active !== false;
                if (br.trigger && br.trigger.time) briefingTime = br.trigger.time;
                if (Array.isArray(br.actions) && br.actions[0] && br.actions[0].city) {
                    briefingCity = br.actions[0].city;
                }
            }
        }

        const logs = (audit && Array.isArray(audit.logs)) ? audit.logs : [];
        const memList = Array.isArray(memories) ? memories : [];
        const kbList = (knowledge && Array.isArray(knowledge.sources)) ? knowledge.sources : [];

        container.innerHTML = `
            <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <!-- Google Workspace -->
                <div class="bg-gray-800 border border-gray-700 rounded-xl p-5">
                    <div class="flex items-center justify-between mb-2">
                        <h3 class="font-semibold text-white">📅 Google Calendar & Gmail</h3>
                        <span class="text-xs px-2 py-0.5 rounded-full ${google.connected ? 'bg-green-900/60 text-green-300 border border-green-700' : 'bg-gray-700 text-gray-300'}">
                            ${google.connected ? 'Conectado' : 'Desconectado'}
                        </span>
                    </div>
                    <p class="text-xs text-gray-400 mb-3">
                        ${google.connected
                            ? `Conta vinculada: ${escapeHtml(google.account_email || 'Google Workspace')}`
                            : 'Conecte sua conta Google para consultar agenda, marcar reuniões e gerenciar e-mails com confirmação.'}
                    </p>
                    <div class="flex gap-2">
                        ${google.connected
                            ? '<button onclick="window.Integrations.disconnectGoogle()" class="px-3 py-1.5 rounded-lg border border-red-500/50 text-red-300 text-xs hover:bg-red-900/30">Desconectar</button>'
                            : '<button onclick="window.Integrations.connectGoogle()" class="px-3 py-1.5 rounded-lg bg-hermione-600 hover:bg-hermione-700 text-white text-xs font-medium">Conectar Google</button>'}
                    </div>
                </div>

                <!-- Telegram Bot -->
                <div class="bg-gray-800 border border-gray-700 rounded-xl p-5">
                    <div class="flex items-center justify-between mb-2">
                        <h3 class="font-semibold text-white">✈️ Telegram Bot</h3>
                        <span class="text-xs px-2 py-0.5 rounded-full ${telegram.connected ? 'bg-green-900/60 text-green-300 border border-green-700' : 'bg-gray-700 text-gray-300'}">
                            ${telegram.connected ? 'Vinculado' : 'Não vinculado'}
                        </span>
                    </div>
                    <p class="text-xs text-gray-400 mb-3">
                        ${telegram.connected
                            ? `Chat ativo: ${escapeHtml(telegram.username ? '@' + telegram.username : (telegram.chat_id || 'conectado'))}`
                            : 'Gere um código temporário e envie /vincular no bot da Hermione no Telegram.'}
                    </p>
                    <div id="telegram-code-box" class="hidden mb-3 px-3 py-2 rounded-lg bg-sky-950/60 border border-sky-700 text-sky-300 text-xs font-mono"></div>
                    <div class="flex flex-wrap gap-2">
                        ${telegram.connected
                            ? `<button onclick="window.Integrations.testTelegram()" class="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-xs font-medium">Testar aviso</button>
                               <button onclick="window.Integrations.disconnectTelegram()" class="px-3 py-1.5 rounded-lg border border-red-500/50 text-red-300 text-xs hover:bg-red-900/30">Desvincular</button>`
                            : '<button onclick="window.Integrations.generateTelegramCode()" class="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-xs font-medium">Gerar código /vincular</button>'}
                    </div>
                </div>

                <!-- Morning Briefing -->
                <div class="bg-gray-800 border border-gray-700 rounded-xl p-5">
                    <div class="flex items-center justify-between mb-3">
                        <h3 class="font-semibold text-white">☀️ Briefing Matinal Proativo</h3>
                        <label class="flex items-center gap-2 text-xs text-gray-300 cursor-pointer">
                            <input id="int-briefing-active" type="checkbox" ${briefingActive ? 'checked' : ''} class="rounded bg-gray-700 border-gray-600 text-hermione-600">
                            <span>Ativo</span>
                        </label>
                    </div>
                    <div class="grid grid-cols-2 gap-2 mb-3">
                        <input id="int-briefing-time" type="time" value="${escapeHtml(briefingTime)}" class="bg-gray-700 border border-gray-600 rounded-lg px-3 py-1.5 text-xs text-white">
                        <input id="int-briefing-city" type="text" value="${escapeHtml(briefingCity)}" placeholder="Cidade" class="bg-gray-700 border border-gray-600 rounded-lg px-3 py-1.5 text-xs text-white">
                    </div>
                    <div class="flex gap-2">
                        <button onclick="window.Integrations.saveBriefing()" class="px-3 py-1.5 rounded-lg bg-hermione-600 hover:bg-hermione-700 text-white text-xs font-medium">Salvar</button>
                        <button onclick="window.Integrations.runBriefingNow()" class="px-3 py-1.5 rounded-lg border border-hermione-500/60 text-hermione-200 text-xs hover:bg-hermione-900/40">Gerar agora</button>
                    </div>
                    <div id="int-briefing-preview" class="hidden mt-3 p-3 rounded-lg bg-gray-900/70 border border-gray-700 text-xs text-gray-200 whitespace-pre-wrap"></div>
                </div>

                <!-- Long-Term Memories -->
                <div class="bg-gray-800 border border-gray-700 rounded-xl p-5">
                    <div class="flex items-center justify-between mb-3">
                        <h3 class="font-semibold text-white">🧠 Memória da Hermione (${memList.length})</h3>
                    </div>
                    <div class="flex gap-2 mb-3">
                        <input id="int-memory-input" type="text" placeholder="Ex: Toda terça tenho academia às 19h" class="flex-1 bg-gray-700 border border-gray-600 rounded-lg px-3 py-1.5 text-xs text-white">
                        <button onclick="window.Integrations.addMemory()" class="px-3 py-1.5 rounded-lg bg-hermione-600 hover:bg-hermione-700 text-white text-xs font-medium">Salvar</button>
                    </div>
                    <div class="space-y-1.5 max-h-40 overflow-y-auto">
                        ${memList.length === 0
                            ? '<p class="text-xs text-gray-500">Nenhuma memória salva ainda.</p>'
                            : memList.map((m) => `
                                <div class="flex items-center justify-between gap-2 bg-gray-900/60 rounded-lg px-3 py-2 text-xs">
                                    <span class="text-gray-200 truncate">${escapeHtml(m.content)}</span>
                                    <button onclick="window.Integrations.deleteMemory('${escapeHtml(m.id)}')" class="text-red-400 hover:text-red-300 flex-shrink-0" title="Esquecer">✕</button>
                                </div>
                            `).join('')}
                    </div>
                </div>
            </div>

            <!-- Knowledge Base (Self-Training) -->
            <div class="mt-6 bg-gray-800 border border-gray-700 rounded-xl p-5">
                <div class="flex items-center justify-between mb-2">
                    <h3 class="font-semibold text-white">📚 Base de Conhecimento / Treinamento (${kbList.length})</h3>
                    <span class="text-xs text-gray-400">URLs, Wikis & Documentos</span>
                </div>
                <p class="text-xs text-gray-400 mb-3">Cole qualquer link (ex.: https://wiki.bambulab.com/pt-br/home) ou mande direto no chat para a Hermione consumir e aprender permanentemente.</p>
                <div class="grid grid-cols-1 md:grid-cols-3 gap-2 mb-3">
                    <input id="int-kb-url" type="url" placeholder="https://wiki.bambulab.com/pt-br/home" class="md:col-span-2 bg-gray-700 border border-gray-600 rounded-lg px-3 py-1.5 text-xs text-white">
                    <div class="flex gap-2">
                        <input id="int-kb-topic" type="text" placeholder="Tema (ex: Impressão 3D)" class="flex-1 bg-gray-700 border border-gray-600 rounded-lg px-3 py-1.5 text-xs text-white">
                        <button onclick="window.Integrations.learnUrl()" class="px-3 py-1.5 rounded-lg bg-hermione-600 hover:bg-hermione-700 text-white text-xs font-medium">Treinar</button>
                    </div>
                </div>
                <div class="space-y-1.5 max-h-48 overflow-y-auto">
                    ${kbList.length === 0
                        ? '<p class="text-xs text-gray-500">Nenhuma fonte treinada ainda.</p>'
                        : kbList.map((src) => `
                            <div class="flex items-center justify-between gap-2 bg-gray-900/60 rounded-lg px-3 py-2 text-xs">
                                <div class="min-w-0">
                                    <div class="text-gray-100 font-medium truncate">${escapeHtml(src.title)}</div>
                                    <div class="text-[11px] text-gray-400 truncate">${escapeHtml(src.topic)} • ${src.chunk_count || 0} trechos${src.source_url ? ' • ' + escapeHtml(src.source_url) : ''}</div>
                                </div>
                                <button onclick="window.Integrations.deleteKnowledge('${escapeHtml(src.id)}')" class="text-red-400 hover:text-red-300 flex-shrink-0" title="Esquecer">✕</button>
                            </div>
                        `).join('')}
                </div>
            </div>

            <!-- Action Audit Log -->
            <div class="mt-6 bg-gray-800 border border-gray-700 rounded-xl p-5">
                <div class="flex items-center justify-between mb-3">
                    <h3 class="font-semibold text-white">🛡️ Auditoria de Ações do Agente</h3>
                    <span class="text-xs text-gray-400">${logs.length} recentes</span>
                </div>
                ${logs.length === 0
                    ? '<p class="text-xs text-gray-500">Nenhuma ação registrada ainda.</p>'
                    : `<div class="space-y-2 max-h-72 overflow-y-auto">
                        ${logs.map((log) => {
                            const statusCls = log.status === 'success'
                                ? 'text-green-300 bg-green-900/40'
                                : log.status === 'pending_approval'
                                    ? 'text-amber-300 bg-amber-900/40'
                                    : 'text-red-300 bg-red-900/40';
                            return `
                                <div class="flex items-center justify-between gap-3 bg-gray-900/60 border border-gray-700/60 rounded-lg px-3 py-2 text-xs">
                                    <div class="min-w-0">
                                        <div class="font-medium text-gray-100 truncate">${escapeHtml(log.display_name || log.tool_name)}</div>
                                        <div class="text-[11px] text-gray-400 truncate">${escapeHtml(log.risk_level || 'read')}${log.duration_ms ? ` • ${log.duration_ms}ms` : ''}</div>
                                    </div>
                                    <span class="px-2 py-0.5 rounded-full text-[11px] flex-shrink-0 ${statusCls}">${escapeHtml(log.status)}</span>
                                </div>
                            `;
                        }).join('')}
                    </div>`}
            </div>
        `;
    }

    async function connectGoogle() {
        try {
            const resp = await API.get('/integrations/google/connect?services=calendar,gmail');
            if (resp && resp.authorize_url) {
                window.open(resp.authorize_url, '_blank', 'noopener');
                App.toast('Janela de autorização Google aberta!', 'info');
            }
        } catch (e) {
            App.toast('Google OAuth não configurado no servidor.', 'error');
        }
    }

    async function disconnectGoogle() {
        try {
            await API.delete('/integrations/google/disconnect');
            App.toast('Google desconectado.', 'success');
            refresh();
        } catch {
            App.toast('Erro ao desconectar Google.', 'error');
        }
    }

    async function generateTelegramCode() {
        try {
            const resp = await API.postJson('/integrations/telegram/link-code', {});
            const box = document.getElementById('telegram-code-box');
            if (box && resp.code) {
                box.textContent = `Envie no bot: /vincular ${resp.code}`;
                box.classList.remove('hidden');
            }
        } catch {
            App.toast('Erro ao gerar código Telegram.', 'error');
        }
    }

    async function testTelegram() {
        try {
            await API.postJson('/integrations/telegram/test', {});
            App.toast('Teste enviado no Telegram!', 'success');
        } catch {
            App.toast('Erro ao enviar teste no Telegram.', 'error');
        }
    }

    async function disconnectTelegram() {
        try {
            await API.delete('/integrations/telegram/disconnect');
            App.toast('Telegram desvinculado.', 'success');
            refresh();
        } catch {
            App.toast('Erro ao desvincular Telegram.', 'error');
        }
    }

    async function saveBriefing() {
        const time = (document.getElementById('int-briefing-time') || {}).value || '07:30';
        const city = (document.getElementById('int-briefing-city') || {}).value || 'Rio de Janeiro';
        const isActive = Boolean((document.getElementById('int-briefing-active') || {}).checked);
        try {
            await API.postJson('/routines/morning-briefing', { time, city, is_active: isActive });
            App.toast('Briefing Matinal salvo!', 'success');
        } catch {
            App.toast('Erro ao salvar Briefing Matinal.', 'error');
        }
    }

    async function runBriefingNow() {
        const city = (document.getElementById('int-briefing-city') || {}).value || 'Rio de Janeiro';
        try {
            const resp = await API.postJson('/routines/morning-briefing/run-now', { city, deliver: true });
            const box = document.getElementById('int-briefing-preview');
            if (box) {
                box.textContent = resp.briefing || resp.summary || JSON.stringify(resp);
                box.classList.remove('hidden');
            }
            App.toast('Briefing gerado!', 'success');
        } catch {
            App.toast('Erro ao gerar Briefing.', 'error');
        }
    }

    async function addMemory() {
        const input = document.getElementById('int-memory-input');
        const content = (input && input.value || '').trim();
        if (!content) return;
        try {
            await API.postJson('/memories', { content, category: 'fact', importance: 3 });
            input.value = '';
            App.toast('Memória salva!', 'success');
            refresh();
        } catch {
            App.toast('Erro ao salvar memória.', 'error');
        }
    }

    async function deleteMemory(id) {
        try {
            await API.delete(`/memories/${encodeURIComponent(id)}`);
            App.toast('Memória removida.', 'info');
            refresh();
        } catch {
            App.toast('Erro ao remover memória.', 'error');
        }
    }

    async function learnUrl() {
        const urlEl = document.getElementById('int-kb-url');
        const topicEl = document.getElementById('int-kb-topic');
        const url = (urlEl && urlEl.value || '').trim();
        const topic = (topicEl && topicEl.value || '').trim();
        if (!url) return;
        App.toast('Lendo página e treinando a Hermione...', 'info');
        try {
            const resp = await API.postJson('/knowledge/learn-url', {
                url,
                topic: topic || undefined,
                max_pages: 3,
            });
            if (urlEl) urlEl.value = '';
            if (topicEl) topicEl.value = '';
            App.toast(`Aprendido! ${resp.chunks_indexed || 0} trechos salvos.`, 'success');
            refresh();
        } catch {
            App.toast('Não foi possível consumir essa URL.', 'error');
        }
    }

    async function deleteKnowledge(id) {
        try {
            await API.delete(`/knowledge/${encodeURIComponent(id)}`);
            App.toast('Fonte removida da Base de Conhecimento.', 'info');
            refresh();
        } catch {
            App.toast('Erro ao remover fonte.', 'error');
        }
    }

    return {
        refresh,
        connectGoogle,
        disconnectGoogle,
        generateTelegramCode,
        testTelegram,
        disconnectTelegram,
        saveBriefing,
        runBriefingNow,
        addMemory,
        deleteMemory,
        learnUrl,
        deleteKnowledge,
    };
})();
