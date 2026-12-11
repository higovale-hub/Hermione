 # PRD - Voz da Hermione (Inspirada em Mariana Torres)

## 1. Resumo Executivo

**Produto:** Sistema de Voz da Hermione  
**Tipo:** Text-to-Speech customizado com voice cloning  
**Versão:** 1.0  
**Data:** Julho 2026  

Criar uma voz sintética para a Hermione inspirada nas características vocais de Mariana Torres (dubladora brasileira conhecida por personagens como Hermione Granger, Rapunzel, entre outras). A voz deve soar natural, expressiva, em português brasileiro, e refletir os dois modos de personalidade (nerd e cientista).

---

## 2. Referência Vocal: Mariana Torres

### 2.1 Características da Voz

| Aspecto | Descrição |
|---------|-----------|
| Timbre | Feminino médio-agudo, claro e nítido |
| Tonalidade | Expressiva, com variação natural |
| Dicção | Perfeita, articulação clara de cada palavra |
| Velocidade | Média-rápida, fluida |
| Emoção | Transmite inteligência, confiança, vivacidade |
| Registro | Versátil — vai de doce a assertivo sem esforço |
| Identidade | Voz marcante, reconhecível, não-genérica |

### 2.2 Qualidades a Reproduzir

- Clareza e articulação impecável
- Naturalidade — não soa robótica ou forçada
- Expressividade emocional (alegria, irritação, curiosidade, seriedade)
- Cadência inteligente — pausas nos momentos certos
- Projeção de confiança e autoridade sem ser arrogante
- Capacidade de transmitir humor e ironia pelo tom

### 2.3 O Que NÃO Queremos

- Voz monótona sem variação (robô clássico)
- Excesso de doçura artificial (assistente genérica)
- Tom passivo/submisso
- Sotaque estrangeiro ou artificial
- Velocidade uniforme sem ritmo natural

---

## 3. Abordagem Técnica

### 3.1 Opções de Implementação

| Opção | Tecnologia | Prós | Contras |
|-------|-----------|------|---------|
| **A** | ElevenLabs Voice Design | Qualidade top, multilingual, SSML | Custo por caractere, dependência externa |
| **B** | ElevenLabs Voice Cloning | Clona voz real com amostras | Precisa de amostras legais, custo |
| **C** | Coqui TTS (open source) | Gratuito, local, privacidade | Qualidade inferior, mais setup |
| **D** | Azure Neural TTS Custom | Qualidade boa, voices PT-BR | Custo, menos expressivo |
| **E** | Fish Speech / XTTS v2 (open source) | Cloning local, zero custo | Qualidade variável, GPU necessária |

### 3.2 Recomendação: Abordagem Híbrida

```
┌─────────────────────────────────────────────────────┐
│  ESTRATÉGIA DE VOZ                                   │
│                                                       │
│  FASE 1 (MVP): ElevenLabs Voice Design               │
│  → Criar voz customizada com parâmetros ajustados    │
│  → Qualidade imediata, sem amostras necessárias      │
│                                                       │
│  FASE 2 (Evolução): Voice Cloning com amostras       │
│  → Gravar atriz com características similares        │
│  → Clonar voz com ElevenLabs Professional            │
│                                                       │
│  FASE 3 (Independência): Modelo local (XTTS v2)     │
│  → Treinar modelo próprio                            │
│  → Zero custo recorrente, privacidade total          │
└─────────────────────────────────────────────────────┘
```

---

## 4. Fase 1: ElevenLabs Voice Design

### 4.1 Parâmetros da Voz

Usando o Voice Design da ElevenLabs para criar uma voz com as características da Mariana Torres:

```json
{
  "voice_design": {
    "gender": "female",
    "age": "young_adult",
    "accent": "brazilian_portuguese",
    "accent_strength": 1.0,
    "description": "Clear, articulate, confident young woman. Intelligent and expressive with natural warmth. Not robotic or overly sweet. Can convey humor, sarcasm, and authority naturally."
  },
  "generation_settings": {
    "stability": 0.45,
    "similarity_boost": 0.75,
    "style": 0.6,
    "use_speaker_boost": true
  }
}
```

### 4.2 Configuração por Modo

**Modo Nerd 🎮:**
```json
{
  "stability": 0.35,
  "similarity_boost": 0.70,
  "style": 0.75,
  "speed": 1.1
}
```
- Mais expressiva (stability baixa = mais variação)
- Velocidade levemente acima do normal
- Mais estilo/emoção

**Modo Cientista 🔬:**
```json
{
  "stability": 0.55,
  "similarity_boost": 0.80,
  "style": 0.45,
  "speed": 0.95
}
```
- Mais estável e clara
- Velocidade levemente abaixo (pausada, precisa)
- Menos expressividade emotiva, mais sobriedade

**Modo Irritada 😤:**
```json
{
  "stability": 0.25,
  "similarity_boost": 0.65,
  "style": 0.85,
  "speed": 1.2
}
```
- Bem instável (variação de tom alta)
- Rápida
- Máximo estilo/emoção

### 4.3 Modelo de Voz

| Parâmetro | Valor |
|-----------|-------|
| Model | `eleven_multilingual_v2` |
| Language | Português (Brasil) |
| Output format | MP3 (44.1kHz) ou PCM (streaming) |
| Streaming | Sim (chunked transfer para baixa latência) |

---

## 5. Controle Emocional via SSML/Tags

### 5.1 Marcações de Emoção no Texto

Antes de enviar para TTS, o Agent Core marca emoções no texto:

```python
def annotate_emotion(text: str, mode: str, context: dict) -> dict:
    """Anota emoção e parâmetros de voz para o TTS."""
    
    emotion = detect_emotion(text, mode, context)
    
    return {
        "text": text,
        "emotion": emotion,  # happy, angry, curious, serious, sarcastic
        "voice_settings": get_settings_for_emotion(emotion, mode)
    }
```

### 5.2 Mapeamento Emoção → Parâmetros

| Emoção | Stability | Style | Speed | Uso |
|--------|-----------|-------|-------|-----|
| Neutra | 0.50 | 0.50 | 1.0 | Respostas comuns |
| Feliz/Empolgada | 0.35 | 0.70 | 1.1 | Recomendações, Flamengo ganhou |
| Irritada | 0.25 | 0.85 | 1.2 | Provocação, desaforo |
| Curiosa | 0.40 | 0.60 | 1.0 | Perguntas de volta |
| Séria/Precisa | 0.60 | 0.40 | 0.9 | Explicações científicas |
| Sarcástica | 0.30 | 0.75 | 1.05 | Ironia, críticas |
| Carinhosa | 0.55 | 0.55 | 0.95 | Empatia, conforto |

### 5.3 Pausas e Ênfase

```python
def add_speech_markers(text: str) -> str:
    """Adiciona marcadores de pausa e ênfase."""
    
    # Pausa antes de lista
    text = text.replace(":\n", ": <break time='500ms'/>\n")
    
    # Ênfase em palavras-chave
    # "NUNCA" → falado com mais intensidade
    text = re.sub(r'\b(NUNCA|SEMPRE|IMPORTANTE)\b', 
                  r'<emphasis level="strong">\1</emphasis>', text)
    
    return text
```

---

## 6. Fase 2: Voice Cloning (Evolução)

### 6.1 Requisitos para Cloning de Alta Qualidade

| Requisito | Especificação |
|-----------|--------------|
| Amostras de áudio | 30-60 minutos de fala clara |
| Qualidade | Estúdio ou semi-profissional (baixo ruído) |
| Conteúdo | Frases variadas (perguntas, afirmações, emoções) |
| Emoções | Amostras em diferentes tons emocionais |
| Formato | WAV 44.1kHz 16bit mono |
| Idioma | Português brasileiro |

### 6.2 Opções de Obtenção de Amostras

| Opção | Descrição | Viabilidade |
|-------|-----------|-------------|
| Contratar atriz de voz | Gravar sessão com atriz que tenha perfil similar | ✅ Recomendado |
| Voz sintética refinada | Usar ElevenLabs Voice Design e iterar | ✅ MVP |
| Amostras públicas | Clips de dublagens (problemas legais) | ❌ Não recomendado |

### 6.3 Script de Gravação

Se contratar uma atriz, o script deve incluir:

```
SEÇÃO 1 — Frases neutras (10 min)
"Olá, eu sou a Hermione. Estou aqui para ajudar."
"A temperatura está em 24 graus, umidade 62 por cento."
"Pronto, luz da sala ligada."
[...mais frases informativas]

SEÇÃO 2 — Modo Nerd, casual (10 min)
"Eita, isso é crime! Bora resolver."
"Ah, nem me fala. A Disney destruiu Star Wars."
"MENGÃO! Isso é Flamengo, não time de várzea."
[...mais frases com humor e atitude]

SEÇÃO 3 — Modo Cientista, sério (10 min)
"Vou estruturar a resposta para ficar claro."
"A ciência é conclusiva nesse caso."
"Recomendo consultar um profissional para o seu caso específico."
[...mais frases didáticas e precisas]

SEÇÃO 4 — Emoções intensas (10 min)
"Opa, calma lá! Respeita." (irritada)
"Que incrível! Adorei!" (empolgada)
"Sinto muito... posso ajudar de alguma forma?" (empática)
[...variação emocional ampla]

SEÇÃO 5 — Perguntas e interjeições (5 min)
"O que você acha?"
"Hmm, interessante..."
"Sério? Me conta mais!"
"Tá, entendi. E daí?"
```

---

## 7. Fase 3: Modelo Local (XTTS v2 / Fish Speech)

### 7.1 Motivação

- Zero custo recorrente (sem API)
- Privacidade total (tudo local)
- Latência mínima (sem rede)
- Controle total sobre o modelo

### 7.2 Requisitos de Hardware

| Componente | Mínimo | Recomendado |
|-----------|--------|-------------|
| GPU | NVIDIA com 4GB VRAM | 8GB+ VRAM |
| RAM | 8GB | 16GB |
| Storage | 5GB (modelo) | 10GB |
| CPU | Qualquer moderno | Ryzen 5 / i5+ |

### 7.3 Pipeline Local

```
Texto → Pré-processamento → XTTS v2 / Fish Speech → Áudio WAV → Encode MP3 → Stream
```

### 7.4 Fine-tuning

```python
# Treinar com amostras da voz desejada
# XTTS v2 precisa de ~15 minutos de áudio limpo para fine-tune

from TTS.api import TTS

tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
tts.tts_to_file(
    text="Olá, eu sou a Hermione!",
    speaker_wav="samples/hermione_voice.wav",  # referência
    language="pt",
    file_path="output.wav"
)
```

---

## 8. Streaming de Áudio

### 8.1 Por que Streaming

Esperar o TTS gerar todo o áudio antes de enviar causa latência perceptível. Com streaming:

```
Sem streaming:  Texto completo → TTS (3s) → Áudio completo → Play
Com streaming:  Texto → TTS chunk 1 (200ms) → Play | chunk 2 → Play | ...
```

### 8.2 Implementação

```python
async def stream_tts(text: str, voice_settings: dict):
    """Gera e envia áudio em chunks."""
    
    # ElevenLabs streaming
    async with httpx.AsyncClient() as client:
        async with client.stream(
            "POST",
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream",
            json={
                "text": text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": voice_settings
            },
            headers={"xi-api-key": api_key}
        ) as response:
            async for chunk in response.aiter_bytes(chunk_size=4096):
                yield chunk
```

### 8.3 WebSocket Audio Stream

```python
@router.websocket("/voice/stream")
async def voice_stream(websocket: WebSocket):
    """Stream de áudio em tempo real via WebSocket."""
    await websocket.accept()
    
    while True:
        # Recebe texto para sintetizar
        text = await websocket.receive_text()
        
        # Stream áudio em chunks
        async for audio_chunk in stream_tts(text, voice_settings):
            await websocket.send_bytes(audio_chunk)
        
        # Sinaliza fim do áudio
        await websocket.send_text("END_AUDIO")
```

---

## 9. Adaptação por Modo de Personalidade

### 9.1 Fluxo Completo

```
Mensagem do usuário
    │
    ▼
Agent Core processa → gera resposta textual + detecta modo/emoção
    │
    ▼
Voice Adapter: seleciona configurações de voz
    │
    ├── mode: "nerd" → settings rápido, expressivo
    ├── mode: "scientist" → settings pausado, claro
    └── emotion: "angry" → settings instável, rápido
    │
    ▼
TTS Engine: gera áudio com settings aplicados
    │
    ▼
Stream áudio para o cliente
```

### 9.2 Exemplos de Saída

**"Fala! Em que posso ajudar?" (Nerd, feliz)**
→ Voz animada, ligeiramente acelerada, tom subindo no final

**"A inflação tem múltiplas causas. Vou explicar." (Cientista, neutra)**
→ Voz calma, cadenciada, pausas entre frases, tom uniforme

**"Opa, calma lá. Tá confundindo as coisas." (Nerd, irritada)**
→ Voz firme, rápida, tom mais grave, ênfase em "calma lá"

---

## 10. Custos Estimados

### ElevenLabs (Fase 1-2)

| Plano | Caracteres/mês | Custo | Uso estimado |
|-------|---------------|-------|-------------|
| Starter | 30.000 | $5/mês | ~75 respostas médias |
| Creator | 100.000 | $22/mês | ~250 respostas |
| Pro | 500.000 | $99/mês | ~1250 respostas |
| Scale | 2.000.000 | $330/mês | ~5000 respostas |

**Para uso pessoal:** Plano Creator ($22/mês) cobre uso diário confortável.

### Modelo Local (Fase 3)

| Item | Custo |
|------|-------|
| GPU (se já tiver) | $0 |
| Treinamento | Tempo (não dinheiro) |
| Inferência | Eletricidade (~desprezível) |
| Amostras de voz (atriz) | R$500-2000 (sessão de gravação) |

---

## 11. Aspectos Legais

### 11.1 Voice Cloning — Cuidados

| Aspecto | Regra |
|---------|-------|
| Usar voz real de Mariana Torres | ❌ NÃO — sem autorização é ilegal |
| Criar voz "inspirada" (mesmas características) | ✅ OK — não é cópia da voz dela |
| Contratar atriz com perfil similar | ✅ OK — com contrato de cessão |
| Voice Design do zero (parâmetros) | ✅ OK — voz gerada, não clonada |
| Usar clips de dublagens para treinar | ❌ NÃO — protegidos por copyright |

### 11.2 Recomendação Legal

1. **NÃO clonar** a voz de Mariana Torres diretamente
2. **Usar como referência** as características (timbre, expressividade, clareza)
3. **Criar voz original** com ElevenLabs Voice Design ou contratar atriz
4. Se contratar atriz: **contrato de cessão de direitos de voz** para uso em IA

---

## 12. Fases de Desenvolvimento

### Fase 1 — Voice Design ElevenLabs (2 dias)
- [ ] Criar conta ElevenLabs (plano Creator)
- [ ] Usar Voice Design para gerar voz com perfil desejado
- [ ] Testar e iterar parâmetros (stability, style, speed)
- [ ] Criar presets por modo (nerd, cientista, irritada)
- [ ] Integrar no endpoint /voice/synthesize
- [ ] Testar streaming de áudio

### Fase 2 — Expressividade (3 dias)
- [ ] Implementar detecção de emoção na resposta
- [ ] Mapear emoção → parâmetros de voz
- [ ] Adicionar pausas e ênfases automáticas
- [ ] Testar fluxo: texto → emoção → TTS adaptado
- [ ] Ajustar para naturalidade (não parecer robô)

### Fase 3 — Voice Cloning (futuro, 1-2 semanas)
- [ ] Definir se contrata atriz ou refina Voice Design
- [ ] Se atriz: script de gravação + sessão de estúdio
- [ ] Upload de amostras para ElevenLabs Professional Voice Clone
- [ ] Testes A/B (Voice Design vs Clone)
- [ ] Seleção da versão final

### Fase 4 — Modelo Local (futuro, 2-3 semanas)
- [ ] Avaliar hardware disponível (GPU)
- [ ] Setup XTTS v2 ou Fish Speech
- [ ] Fine-tune com amostras aprovadas
- [ ] Benchmark de qualidade vs ElevenLabs
- [ ] Se aceitável: migrar para local
- [ ] Se não: manter ElevenLabs como primário

---

## 13. Métricas de Sucesso

| Métrica | Alvo |
|---------|------|
| Naturalidade (avaliação subjetiva 1-10) | > 8 |
| Latência até primeiro chunk de áudio | < 500ms |
| Expressividade emocional perceptível | Sim |
| Diferença audível entre modos (nerd vs cientista) | Clara |
| Não confundir com voz real de Mariana Torres | Garantido (legal) |
| Funcionar em PT-BR sem sotaque estranho | 100% |

---

## 14. Riscos e Mitigações

| Risco | Impacto | Mitigação |
|-------|---------|-----------|
| ElevenLabs não atinge qualidade desejada | Médio | Iterar parâmetros, testar múltiplas vozes geradas |
| Custo alto com uso intenso | Médio | Cache de respostas comuns, modelo local futuro |
| Questões legais (semelhança com voz real) | Alto | Voice Design original, não clone |
| Latência alta no streaming | Médio | Chunks pequenos, edge inference futura |
| Modelo local com qualidade inferior | Baixo | Manter ElevenLabs como fallback |
| Variação indesejada entre chamadas | Baixo | Stability adequado, seed fixo se necessário |
