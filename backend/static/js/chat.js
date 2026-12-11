/**
 * Hermione Chat - Message UI and sending
 */
window.Chat = (() => {
    let conversationId = null;

    function init() {
        // Set up WebSocket message handler
        WS.onMessage((data) => {
            hideTyping();
            addMessage('assistant', data.content, data.intent);
            if (data.conversation_id) conversationId = data.conversation_id;
        });
    }

    async function send() {
        const input = document.getElementById('chat-input');
        const text = input.value.trim();
        if (!text) return;

        input.value = '';
        addMessage('user', text);
        showTyping();

        // Try WebSocket first, fallback to HTTP
        if (WS.isConnected()) {
            WS.send(text);
        } else {
            try {
                const resp = await API.postJson('/conversation/message', {
                    content: text,
                    conversation_id: conversationId,
                });
                hideTyping();
                addMessage('assistant', resp.content, resp.intent);
                conversationId = resp.conversation_id;
            } catch (e) {
                hideTyping();
                addMessage('system', 'Erro ao enviar mensagem. Verifique a conexão.');
            }
        }
    }

    function addMessage(role, content, intent = null) {
        const container = document.getElementById('chat-messages');
        const div = document.createElement('div');
        div.className = 'chat-msg flex ' + (role === 'user' ? 'justify-end' : 'justify-start');

        let bubbleClass, textClass;
        if (role === 'user') {
            bubbleClass = 'bg-hermione-600 text-white';
            textClass = '';
        } else if (role === 'system') {
            bubbleClass = 'bg-red-900/30 border border-red-700 text-red-300';
            textClass = '';
        } else {
            bubbleClass = 'bg-gray-700 text-gray-100';
            textClass = '';
        }

        let intentBadge = '';
        if (intent && role === 'assistant') {
            const intentColors = {
                'iot_command': 'bg-green-800 text-green-300',
                'conversation': 'bg-blue-800 text-blue-300',
                'search': 'bg-yellow-800 text-yellow-300',
                'automation': 'bg-purple-800 text-purple-300',
            };
            const color = intentColors[intent] || 'bg-gray-600 text-gray-300';
            intentBadge = `<span class="inline-block mt-1 text-xs px-2 py-0.5 rounded ${color}">${intent}</span>`;
        }

        div.innerHTML = `
            <div class="max-w-[80%] ${bubbleClass} rounded-2xl px-4 py-3 ${role === 'user' ? 'rounded-br-md' : 'rounded-bl-md'}">
                <p class="text-sm whitespace-pre-wrap">${escapeHtml(content)}</p>
                ${intentBadge}
            </div>
        `;

        container.appendChild(div);
        container.scrollTop = container.scrollHeight;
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

    return { init, send, addMessage };
})();
