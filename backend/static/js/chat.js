/**
 * Hermione Chat - Real-time streaming message UI and sending
 */
window.Chat = (() => {
    let conversationId = null;
    let streamingEl = null;
    let streamingText = '';
    let pendingFile = null;
    let pendingStreamApprovals = [];
    let liveToolSteps = [];

    function onFileSelected(inputEl) {
        const file = inputEl.files && inputEl.files[0];
        if (!file) return;
        pendingFile = file;
        const preview = document.getElementById('chat-attachment-preview');
        const label = document.getElementById('chat-attachment-label');
        if (preview && label) {
            const sizeKb = (file.size / 1024).toFixed(1);
            const icon = file.type.startsWith('image/') ? '📸' : '📎';
            label.textContent = `${icon} ${file.name} (${sizeKb} KB)`;
            preview.classList.remove('hidden');
        }
    }

    function clearAttachment() {
        pendingFile = null;
        const preview = document.getElementById('chat-attachment-preview');
        if (preview) preview.classList.add('hidden');
        const cam = document.getElementById('chat-camera-input');
        const doc = document.getElementById('chat-file-input');
        if (cam) cam.value = '';
        if (doc) doc.value = '';
    }

    function init() {
        // Set up WebSocket message handler (supports streaming + legacy frames)
        WS.onMessage((data) => {
            if (data.conversation_id) conversationId = data.conversation_id;

            if (data.type === 'start') {
                streamingText = '';
                streamingEl = null;
                pendingStreamApprovals = [];
                liveToolSteps = [];
                renderLiveToolSteps();
                return;
            }

            if (data.type === 'tool_call') {
                if (data.tool) {
                    const step = Object.assign({}, data.tool, {
                        tool_name: data.tool.tool_name || data.tool.name || 'tool',
                        status: 'running',
                    });
                    liveToolSteps.push(step);
                    renderLiveToolSteps();
                }
                return;
            }

            if (data.type === 'tool_result') {
                if (data.tool) {
                    const name = data.tool.tool_name || data.tool.name;
                    const idx = liveToolSteps.findIndex((s) => s.status === 'running' && (s.tool_name || s.name) === name);
                    if (idx >= 0) {
                        liveToolSteps[idx] = Object.assign({}, liveToolSteps[idx], data.tool);
                    } else {
                        liveToolSteps.push(data.tool);
                    }
                    renderLiveToolSteps();
                }
                return;
            }

            if (data.type === 'approval_required') {
                if (data.approval) {
                    pendingStreamApprovals.push(data.approval);
                }
                return;
            }

            if (data.type === 'chunk') {
                hideTyping();
                streamingText += (data.delta || '');
                if (!streamingEl) {
                    streamingEl = addMessage('assistant', streamingText, data.intent, data.personality_mode, true);
                } else {
                    const p = streamingEl.querySelector('.msg-content');
                    if (p) p.textContent = streamingText;
                    const container = document.getElementById('chat-messages');
                    container.scrollTop = container.scrollHeight;
                }
                return;
            }

            hideTyping();
            clearLiveToolSteps();
            const approvals = mergeApprovals(data.pending_approvals, pendingStreamApprovals);
            const tools = (data.tool_calls && data.tool_calls.length) ? data.tool_calls : liveToolSteps.slice();
            pendingStreamApprovals = [];
            liveToolSteps = [];

            if (data.type === 'done' && streamingEl) {
                const p = streamingEl.querySelector('.msg-content');
                if (p) p.textContent = data.content || streamingText;
                const badges = streamingEl.querySelector('.msg-badges');
                if (badges) badges.innerHTML = buildBadges(data.intent, data.personality_mode);
                if (tools.length) {
                    appendToolStepChips(streamingEl, tools);
                }
                if (approvals.length) {
                    appendApprovalCards(streamingEl, approvals);
                }
                streamingEl = null;
                streamingText = '';
                return;
            }

            streamingEl = null;
            streamingText = '';
            addMessage('assistant', data.content, data.intent, data.personality_mode, false, approvals, tools);
        });
    }

    async function send() {
        const input = document.getElementById('chat-input');
        const text = input.value.trim();
        if (!text && !pendingFile) return;

        if (pendingFile) {
            const fileToSend = pendingFile;
            clearAttachment();
            input.value = '';
            addMessage('user', text ? `📎 ${fileToSend.name}\n${text}` : `📎 ${fileToSend.name}`);
            showTyping();
            try {
                const formData = new FormData();
                formData.append('file', fileToSend);
                formData.append('content', text);
                if (conversationId) formData.append('conversation_id', conversationId);
                const rawResp = await API.uploadFile('/conversation/attachment', formData);
                if (!rawResp.ok) {
                    const errBody = await rawResp.json().catch(() => ({}));
                    throw new Error(errBody.detail || `HTTP ${rawResp.status}`);
                }
                const resp = await rawResp.json();
                hideTyping();
                addMessage('assistant', resp.content, resp.intent, resp.personality_mode, false, resp.pending_approvals || [], resp.tool_calls || []);
                if (resp.conversation_id) conversationId = resp.conversation_id;
            } catch (e) {
                hideTyping();
                addMessage('system', 'Erro ao enviar anexo. Verifique o formato (foto, PDF, planilha ou texto) e a conexão.');
            }
            return;
        }

        input.value = '';
        addMessage('user', text);
        showTyping();

        // Try WebSocket first, fallback to HTTP
        if (WS.isConnected()) {
            WS.send(JSON.stringify({
                content: text,
                conversation_id: conversationId,
                stream: true,
            }));
        } else {
            try {
                const resp = await API.postJson('/conversation/message', {
                    content: text,
                    conversation_id: conversationId,
                });
                hideTyping();
                addMessage('assistant', resp.content, resp.intent, resp.personality_mode, false, resp.pending_approvals || [], resp.tool_calls || []);
                conversationId = resp.conversation_id;
            } catch (e) {
                hideTyping();
                addMessage('system', 'Erro ao enviar mensagem. Verifique a conexão.');
            }
        }
    }

    function buildBadges(intent, personalityMode) {
        const parts = [];
        if (intent) {
            const intentColors = {
                'iot_command': 'bg-green-800 text-green-300',
                'conversation': 'bg-blue-800 text-blue-300',
                'search': 'bg-yellow-800 text-yellow-300',
                'automation': 'bg-purple-800 text-purple-300',
                'dev_task': 'bg-pink-800 text-pink-300',
            };
            const color = intentColors[intent] || 'bg-gray-600 text-gray-300';
            parts.push(`<span class="inline-block text-xs px-2 py-0.5 rounded ${color}">${escapeHtml(intent)}</span>`);
        }
        if (personalityMode) {
            const modeLabels = {
                'nerd': '🎮 Nerd',
                'scientist': '🔬 Cientista',
                'mixed': '⚡ Misto',
            };
            const label = modeLabels[personalityMode] || personalityMode;
            parts.push(`<span class="inline-block text-xs px-2 py-0.5 rounded bg-hermione-900/70 text-hermione-200 border border-hermione-700">${escapeHtml(label)}</span>`);
        }
        return parts.join(' ');
    }

    function mergeApprovals(fromFrame, fromStream) {
        const result = [];
        const seen = new Set();
        for (const list of [fromFrame || [], fromStream || []]) {
            for (const item of list) {
                if (!item) continue;
                const key = item.id || JSON.stringify(item);
                if (!seen.has(key)) {
                    seen.add(key);
                    result.push(item);
                }
            }
        }
        return result;
    }

    async function decideApproval(approvalId, approve, cardEl) {
        const buttons = cardEl.querySelectorAll('button');
        buttons.forEach((b) => { b.disabled = true; });
        const statusEl = cardEl.querySelector('.approval-status');
        if (statusEl) statusEl.textContent = approve ? 'Executando ação...' : 'Cancelando...';

        try {
            const path = `/actions/approvals/${encodeURIComponent(approvalId)}/${approve ? 'approve' : 'reject'}`;
            const resp = await API.postJson(path, {});
            const st = (resp.approval && resp.approval.status) || (approve ? 'executed' : 'rejected');
            const actionsRow = cardEl.querySelector('.approval-actions');
            if (actionsRow) actionsRow.remove();
            if (statusEl) {
                statusEl.textContent = st === 'executed'
                    ? '✅ Confirmada e executada'
                    : st === 'rejected'
                        ? '❌ Cancelada pelo usuário'
                        : '⚠️ Falhou ao executar';
            }
            if (resp.message) {
                addMessage('assistant', resp.message);
            }
        } catch (e) {
            buttons.forEach((b) => { b.disabled = false; });
            if (statusEl) statusEl.textContent = 'Erro ao processar confirmação. Tente novamente.';
        }
    }

    function appendApprovalCards(msgEl, approvals) {
        const bubble = msgEl.querySelector('.msg-bubble');
        if (!bubble || !approvals || !approvals.length) return;
        const wrap = document.createElement('div');
        wrap.className = 'mt-2 space-y-2';

        for (const ap of approvals) {
            const card = document.createElement('div');
            card.className = 'rounded-xl border border-amber-500/60 bg-amber-950/40 p-3 text-xs';
            const title = escapeHtml(ap.display_name || ap.tool_name || 'Ação externa');
            const summary = escapeHtml(ap.summary || '');
            const status = ap.status || 'pending';
            const isPending = status === 'pending';

            card.innerHTML = `
                <div class="flex items-center justify-between gap-2 mb-1">
                    <span class="font-semibold text-amber-300">🛡️ ${title}</span>
                    <span class="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 text-[10px]">Ação externa</span>
                </div>
                <p class="text-gray-100 whitespace-pre-wrap mb-2">${summary}</p>
                <div class="approval-status text-[11px] text-amber-200 mb-2">${isPending ? 'Aguardando sua confirmação' : escapeHtml(status)}</div>
                ${isPending ? `
                    <div class="approval-actions flex gap-2">
                        <button type="button" class="btn-reject flex-1 px-3 py-1.5 rounded-lg border border-red-400/50 text-red-200 hover:bg-red-900/40 transition">Cancelar</button>
                        <button type="button" class="btn-approve flex-1 px-3 py-1.5 rounded-lg bg-emerald-500 text-gray-950 font-semibold hover:bg-emerald-400 transition">Confirmar</button>
                    </div>
                ` : ''}
            `;

            if (isPending && ap.id) {
                const rejectBtn = card.querySelector('.btn-reject');
                const approveBtn = card.querySelector('.btn-approve');
                if (rejectBtn) rejectBtn.addEventListener('click', () => decideApproval(ap.id, false, card));
                if (approveBtn) approveBtn.addEventListener('click', () => decideApproval(ap.id, true, card));
            }
            wrap.appendChild(card);
        }

        bubble.appendChild(wrap);
        const container = document.getElementById('chat-messages');
        if (container) container.scrollTop = container.scrollHeight;
    }

    function emojiForToolStep(step) {
        const status = step.status || 'success';
        if (status === 'running') return '⏳';
        if (status === 'error' || status === 'failed') return '⚠️';
        const cat = (step.category || '').toLowerCase();
        const name = (step.tool_name || step.name || '').toLowerCase();
        if (cat === 'calendar' || name.includes('evento')) return '📅';
        if (cat === 'gmail' || name.includes('email')) return '📧';
        if (cat === 'memory' || name.includes('memoria')) return '🧠';
        if (cat === 'knowledge' || name.includes('aprender') || name.includes('conhecimento')) return '📚';
        if (cat === 'productivity' || name.includes('task') || name.includes('reminder') || name.includes('note')) return '✅';
        if (cat === 'iot' || name.includes('iot') || name.includes('device')) return '🏠';
        if (cat === 'nutrition' || name.includes('food') || name.includes('meal')) return '🥗';
        if (cat === 'search' || name.includes('search')) return '🔍';
        if (cat === 'proactive' || name.includes('briefing')) return '☀️';
        return '⚡';
    }

    function buildToolChipsHtml(tools) {
        return tools.map((step) => {
            const emoji = emojiForToolStep(step);
            const label = escapeHtml(step.display_name || step.tool_name || step.name || 'Ação');
            const status = step.status || 'success';
            const dur = (typeof step.duration_ms === 'number' && step.duration_ms > 0) ? ` (${Math.round(step.duration_ms)}ms)` : '';
            const suffix = status === 'running' ? '...' : dur;
            const cls = status === 'running'
                ? 'bg-hermione-900/70 border-hermione-500 text-hermione-200'
                : (status === 'error' || status === 'failed')
                    ? 'bg-amber-900/50 border-amber-500/70 text-amber-200'
                    : 'bg-gray-800/90 border-gray-600 text-gray-200';
            return `<span class="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full border ${cls}">${emoji} ${label}${suffix}</span>`;
        }).join('');
    }

    function renderLiveToolSteps() {
        const container = document.getElementById('chat-messages');
        if (!container) return;
        let bar = document.getElementById('live-tool-steps');
        if (!liveToolSteps.length) {
            if (bar) bar.remove();
            return;
        }
        if (!bar) {
            bar = document.createElement('div');
            bar.id = 'live-tool-steps';
            bar.className = 'chat-msg flex justify-start';
            container.appendChild(bar);
        }
        bar.innerHTML = `<div class="flex flex-wrap gap-1.5 max-w-[80%]">${buildToolChipsHtml(liveToolSteps)}</div>`;
        container.scrollTop = container.scrollHeight;
    }

    function clearLiveToolSteps() {
        const bar = document.getElementById('live-tool-steps');
        if (bar) bar.remove();
    }

    function appendToolStepChips(msgEl, tools) {
        const bubble = msgEl.querySelector('.msg-bubble');
        if (!bubble || !tools || !tools.length) return;
        const existing = bubble.querySelector('.msg-tool-steps');
        if (existing) existing.remove();
        const wrap = document.createElement('div');
        wrap.className = 'msg-tool-steps mb-2 flex flex-wrap gap-1.5';
        wrap.innerHTML = buildToolChipsHtml(tools);
        bubble.insertBefore(wrap, bubble.firstChild);
    }

    function addMessage(role, content, intent = null, personalityMode = null, isStreaming = false, pendingApprovals = [], toolCalls = []) {
        const container = document.getElementById('chat-messages');
        const div = document.createElement('div');
        div.className = 'chat-msg flex ' + (role === 'user' ? 'justify-end' : 'justify-start');

        let bubbleClass;
        if (role === 'user') {
            bubbleClass = 'bg-hermione-600 text-white';
        } else if (role === 'system') {
            bubbleClass = 'bg-red-900/30 border border-red-700 text-red-300';
        } else {
            bubbleClass = 'bg-gray-700 text-gray-100';
        }

        const badgesHtml = role === 'assistant' ? buildBadges(intent, personalityMode) : '';
        const badgesBlock = role === 'assistant'
            ? `<div class="msg-badges mt-1 flex flex-wrap gap-1">${isStreaming ? '<span class="text-xs text-hermione-300">digitando...</span>' : badgesHtml}</div>`
            : '';

        div.innerHTML = `
            <div class="msg-bubble max-w-[80%] ${bubbleClass} rounded-2xl px-4 py-3 ${role === 'user' ? 'rounded-br-md' : 'rounded-bl-md'}">
                <p class="msg-content text-sm whitespace-pre-wrap">${escapeHtml(content || '')}</p>
                ${badgesBlock}
            </div>
        `;

        if (role === 'assistant' && toolCalls && toolCalls.length) {
            appendToolStepChips(div, toolCalls);
        }
        if (role === 'assistant' && pendingApprovals && pendingApprovals.length) {
            appendApprovalCards(div, pendingApprovals);
        }

        container.appendChild(div);
        container.scrollTop = container.scrollHeight;
        return div;
    }

    function showTyping() {
        const container = document.getElementById('chat-messages');
        let typing = document.getElementById('typing-indicator');
        if (typing) return;

        typing = document.createElement('div');
        typing.id = 'typing-indicator';
        typing.className = 'chat-msg flex justify-start';
        typing.innerHTML = `
            <div class="bg-gray-700 rounded-2xl rounded-bl-md px-4 py-3 flex gap-1">
                <span class="typing-dot w-2 h-2 bg-gray-400 rounded-full"></span>
                <span class="typing-dot w-2 h-2 bg-gray-400 rounded-full"></span>
                <span class="typing-dot w-2 h-2 bg-gray-400 rounded-full"></span>
            </div>
        `;
        container.appendChild(typing);
        container.scrollTop = container.scrollHeight;
    }

    function hideTyping() {
        const typing = document.getElementById('typing-indicator');
        if (typing) typing.remove();
    }

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    return { init, send, addMessage, onFileSelected, clearAttachment };
})();
