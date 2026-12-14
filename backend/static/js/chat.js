/**
 * Hermione Chat - Real-time streaming message UI and sending
 */
window.Chat = (() => {
    let conversationId = null;
    let streamingEl = null;
    let streamingText = '';
    let pendingFile = null;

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
            if (data.type === 'done' && streamingEl) {
                const p = streamingEl.querySelector('.msg-content');
                if (p) p.textContent = data.content || streamingText;
                const badges = streamingEl.querySelector('.msg-badges');
                if (badges) badges.innerHTML = buildBadges(data.intent, data.personality_mode);
                streamingEl = null;
                streamingText = '';
                return;
            }

            streamingEl = null;
            streamingText = '';
            addMessage('assistant', data.content, data.intent, data.personality_mode);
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
                addMessage('assistant', resp.content, resp.intent, resp.personality_mode);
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
                addMessage('assistant', resp.content, resp.intent, resp.personality_mode);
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

    function addMessage(role, content, intent = null, personalityMode = null, isStreaming = false) {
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
            <div class="max-w-[80%] ${bubbleClass} rounded-2xl px-4 py-3 ${role === 'user' ? 'rounded-br-md' : 'rounded-bl-md'}">
                <p class="msg-content text-sm whitespace-pre-wrap">${escapeHtml(content || '')}</p>
                ${badgesBlock}
            </div>
        `;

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
