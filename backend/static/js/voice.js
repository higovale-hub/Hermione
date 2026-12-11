/**
 * Hermione Voice - Audio recording and playback
 */
window.Voice = (() => {
    let mediaRecorder = null;
    let audioChunks = [];
    let isRecording = false;
    let stream = null;

    async function toggleRecording() {
        if (isRecording) {
            stopRecording();
        } else {
            await startRecording();
        }
    }

    async function startRecording() {
        try {
            stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            mediaRecorder = new MediaRecorder(stream, { mimeType: 'audio/webm' });
            audioChunks = [];

            mediaRecorder.ondataavailable = (event) => {
                if (event.data.size > 0) {
                    audioChunks.push(event.data);
                }
            };

            mediaRecorder.onstop = async () => {
                const audioBlob = new Blob(audioChunks, { type: 'audio/webm' });
                stream.getTracks().forEach(t => t.stop());
                await processRecording(audioBlob);
            };

            mediaRecorder.start();
            isRecording = true;
            updateUI(true);
        } catch (e) {
            console.error('[Voice] Microphone access denied:', e);
            window.App.toast('Permissão de microfone negada.', 'error');
        }
    }

    function stopRecording() {
        if (mediaRecorder && mediaRecorder.state === 'recording') {
            mediaRecorder.stop();
        }
        isRecording = false;
        updateUI(false);
    }

    async function processRecording(audioBlob) {
        setVoiceStatus('Transcrevendo...');

        try {
            // Send to transcription
            const formData = new FormData();
            formData.append('file', audioBlob, 'recording.webm');
            const resp = await API.uploadFile('/voice/transcribe', formData);

            if (!resp.ok) {
                const err = await resp.json().catch(() => ({}));
                throw new Error(err.detail?.message || 'Erro na transcrição');
            }

            const data = await resp.json();
            const text = data.text;

            if (!text || !text.trim()) {
                setVoiceStatus('Não entendi. Tente novamente.');
                return;
            }

            // Show transcript
            addTranscript('Você', text);
            setVoiceStatus('Processando...');

            // Send to agent
            const agentResp = await API.postJson('/conversation/message', { content: text });
            const reply = agentResp.content;

            addTranscript('Hermione', reply);

            // Also add to chat
            window.Chat.addMessage('user', text);
            window.Chat.addMessage('assistant', reply, agentResp.intent);

            // Synthesize response
            setVoiceStatus('Sintetizando voz...');
            await synthesizeAndPlay(reply);
            setVoiceStatus('Clique para falar com a Hermione');

        } catch (e) {
            console.error('[Voice] Error:', e);
            setVoiceStatus('Erro: ' + e.message);
            window.App.toast(e.message, 'error');
        }
    }

    async function synthesizeAndPlay(text) {
        try {
            const token = API.getToken();
            const resp = await fetch('/api/v1/voice/synthesize', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                },
                body: JSON.stringify({ text }),
            });

            if (!resp.ok) {
                console.warn('[Voice] TTS failed, text-only response');
                return;
            }

            const audioBlob = await resp.blob();
            const audioUrl = URL.createObjectURL(audioBlob);
            const audio = new Audio(audioUrl);
            await audio.play();
        } catch (e) {
            console.warn('[Voice] Playback error:', e);
        }
    }

    function updateUI(recording) {
        const circle = document.getElementById('voice-circle');
        const micBtn = document.getElementById('chat-mic-btn');

        if (recording) {
            circle?.classList.add('recording-pulse', 'border-red-500', 'bg-red-900/20');
            circle?.classList.remove('border-gray-600', 'bg-gray-700');
            micBtn?.classList.add('text-red-400', 'bg-red-900/30');
            micBtn?.classList.remove('text-gray-400', 'bg-gray-700');
            setVoiceStatus('Gravando... clique para parar');
        } else {
            circle?.classList.remove('recording-pulse', 'border-red-500', 'bg-red-900/20');
            circle?.classList.add('border-gray-600', 'bg-gray-700');
            micBtn?.classList.remove('text-red-400', 'bg-red-900/30');
            micBtn?.classList.add('text-gray-400', 'bg-gray-700');
        }
    }

    function setVoiceStatus(text) {
        const el = document.getElementById('voice-status');
        if (el) el.textContent = text;
    }

    function addTranscript(speaker, text) {
        const container = document.getElementById('voice-transcript');
        if (!container) return;

        const div = document.createElement('div');
        div.className = 'chat-msg p-3 rounded-lg ' +
            (speaker === 'Você' ? 'bg-gray-700' : 'bg-hermione-900/30 border border-hermione-700');
        div.innerHTML = `<span class="text-xs ${speaker === 'Você' ? 'text-gray-400' : 'text-hermione-400'}">${speaker}</span>
            <p class="mt-1 text-sm text-white">${text}</p>`;
        container.appendChild(div);
        container.scrollTop = container.scrollHeight;
    }

    return { toggleRecording, synthesizeAndPlay };
})();
