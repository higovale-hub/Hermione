# PRD - Interface Web Local da Athena

## 1. Resumo Executivo

**Produto:** Athena Web Interface  
**Tipo:** Aplicação web local (single-page)  
**Versão:** 1.0  
**Data:** Julho 2026  

Uma interface web local que consome todos os endpoints já implementados no backend FastAPI da Athena. A página permite ao usuário conversar por texto e voz, controlar dispositivos IoT, e monitorar o sistema — tudo a partir do navegador, conectado ao backend rodando em `localhost:8000`.

---

## 2. Objetivo

Criar uma interface web funcional e interativa que:
- Exponha todas as funcionalidades da API Athena em uma UI amigável
- Permita conversação por texto e voz (STT/TTS)
- Gerencie dispositivos IoT em tempo real
- Funcione localmente sem dependência de serviços externos de frontend

---

## 3. Funcionalidades (baseadas nos endpoints existentes)

### 3.1 Autenticação
**Endpoints consumidos:** POST /auth/login, POST /auth/register

| Feature | Descrição |
|---------|-----------|
| Login | Formulário de email/senha, recebe JWT |
| Registro | Criar nova conta |
| Token management | Armazena JWT no localStorage, renova automaticamente |
| Logout | Limpa token, redireciona para login |

---

### 3.2 Chat / Conversação
**Endpoints consumidos:** POST /conversation/message, WebSocket /conversation/ws

| Feature | Descrição |
|---------|-----------|
| Chat por texto | Campo de input, envia mensagem, exibe resposta |
| Chat em tempo real (WS) | Conexão WebSocket persistente para conversa fluida |
| Histórico | Exibe mensagens anteriores da sessão |
| Intent display | Mostra a intenção detectada (iot_command, conversation, etc.) |
| Indicador de digitação | Mostra quando a Athena está processando |

---

### 3.3 Voz
**Endpoints consumidos:** POST /voice/transcribe, POST /voice/synthesize

| Feature | Descrição |
|---------|-----------|
| Gravar áudio | Botão de microfone, grava via Web Audio API |
| Transcrição | Envia áudio gravado, recebe texto transcrito |
| Síntese de voz | Recebe resposta em áudio, reproduz automaticamente |
| Modo voz contínuo | Gravar → transcrever → enviar ao agent → sintetizar → reproduzir |
| Indicador visual | Animação enquanto grava/processa |

---

### 3.4 Dispositivos IoT
**Endpoints consumidos:** GET /devices/, POST /devices/command, GET /devices/{id}

| Feature | Descrição |
|---------|-----------|
| Lista de dispositivos | Cards com nome, tipo, status (online/offline) |
| Controle rápido | Botões de on/off direto na lista |
| Enviar comando | Formulário para action + params customizados |
| Detalhes do dispositivo | Modal/painel com estado completo |
| Status em tempo real | Polling ou WebSocket para atualizar estado |
| Indicadores visuais | Ícones por tipo (luz, sensor, switch), cor por status |

---

### 3.5 Health / Status do Sistema
**Endpoints consumidos:** GET /health

| Feature | Descrição |
|---------|-----------|
| Status do backend | Indicador verde/vermelho no header |
| Uptime check | Polling a cada 30s para verificar conectividade |
| Informações do sistema | Versão, serviço, tempo de resposta |

---

## 4. Requisitos de Interface

### 4.1 Layout

```
┌──────────────────────────────────────────────────────────┐
│  HEADER: Logo Athena | Status Backend | User | Logout    │
├──────────┬───────────────────────────────────────────────┤
│          │                                               │
│  SIDEBAR │              MAIN CONTENT                     │
│          │                                               │
│  • Chat  │  (muda conforme seção selecionada)           │
│  • Voz   │                                               │
│  • IoT   │                                               │
│  • Status│                                               │
│          │                                               │
├──────────┴───────────────────────────────────────────────┤
│  FOOTER: Versão | Conexão WS: ● ativo                   │
└──────────────────────────────────────────────────────────┘
```

### 4.2 Telas

1. **Login** — Formulário simples de autenticação
2. **Chat** — Interface de conversa (texto + opção de voz)
3. **Voz** — Modo dedicado de interação por voz (gravar, transcrever, ouvir resposta)
4. **Dispositivos** — Grid de cards com controles IoT
5. **Status** — Painel de saúde do sistema

### 4.3 Design

- Tema escuro (dark mode) como padrão
- Responsivo (funciona em desktop e tablet)
- Minimalista e limpo
- Cores: roxo/violeta como accent (identidade da Athena)
- Fonte: Inter ou system font

---

## 5. Requisitos Técnicos

### 5.1 Stack

| Camada | Tecnologia | Motivo |
|--------|-----------|--------|
| HTML/CSS/JS | Vanilla ou com framework leve | Simplicidade, roda local sem build complexo |
| Framework UI | **HTML + TailwindCSS (via CDN)** | Zero build, responsivo, dark mode nativo |
| JS | **Vanilla ES6+** ou Alpine.js | Leve, sem bundler necessário |
| Áudio | Web Audio API + MediaRecorder | Gravação nativa no browser |
| WebSocket | WebSocket nativo | Conexão real-time com backend |
| Servido por | **FastAPI StaticFiles** | Servido pelo próprio backend, sem server separado |

### 5.2 Arquitetura da Interface

```
backend/
├── app/
│   └── main.py          # Monta StaticFiles
└── static/              # Interface web
    ├── index.html       # SPA entry point
    ├── css/
    │   └── styles.css   # Custom styles (complementa Tailwind)
    ├── js/
    │   ├── app.js       # Router e inicialização
    │   ├── api.js       # HTTP client (fetch wrapper com JWT)
    │   ├── ws.js        # WebSocket manager
    │   ├── voice.js     # Gravação e playback de áudio
    │   ├── chat.js      # UI do chat
    │   ├── devices.js   # UI dos dispositivos
    │   └── auth.js      # Login/logout/token
    └── assets/
        └── logo.svg
```

### 5.3 Servir pelo FastAPI

```python
from fastapi.staticfiles import StaticFiles

# No main.py, após registrar as rotas da API:
app.mount("/", StaticFiles(directory="static", html=True), name="static")
```

Isso permite acessar a interface em `http://localhost:8000/` enquanto a API continua disponível em `http://localhost:8000/api/v1/`.

---

## 6. Fluxos Principais

### 6.1 Fluxo de Chat por Texto
```
1. Usuário abre a página → verifica JWT no localStorage
2. Se não tem token → redireciona para login
3. Se tem token → conecta WebSocket com token
4. Usuário digita mensagem → envia via WebSocket
5. Backend processa → retorna JSON {content, intent}
6. Interface exibe resposta no chat
7. Se quiser áudio: chama /voice/synthesize com o texto
```

### 6.2 Fluxo de Voz
```
1. Usuário clica no botão de microfone
2. Browser solicita permissão de microfone (uma vez)
3. Grava áudio via MediaRecorder (WebM/WAV)
4. Ao parar: envia arquivo para POST /voice/transcribe
5. Recebe texto transcrito
6. Envia texto para o agent (WebSocket ou POST /message)
7. Recebe resposta textual
8. Envia texto para POST /voice/synthesize
9. Recebe áudio MP3 → reproduz via Audio API
```

### 6.3 Fluxo de Controle IoT
```
1. Ao entrar na aba IoT: GET /devices/ → lista dispositivos
2. Exibe cards com status e controles
3. Usuário clica "Ligar" → POST /devices/command {action: "turn_on"}
4. Resposta confirma envio
5. Polling GET /devices/{id} atualiza estado no card
```

---

## 7. Requisitos Não-Funcionais

| Requisito | Meta |
|-----------|------|
| Tempo de carregamento | < 1s (tudo local, CDN para Tailwind) |
| Zero build step | Abrir o HTML no browser ou servir via FastAPI |
| Sem node_modules | Tudo via CDN ou inline |
| Compatibilidade | Chrome, Firefox, Edge (desktop) |
| Acessibilidade | Semântica HTML5, aria-labels, keyboard nav |
| Offline parcial | UI carrega sem backend, mostra status "desconectado" |

---

## 8. Fases de Desenvolvimento

### Fase 1 — Estrutura e Auth (2 dias)
- [ ] index.html com layout (header, sidebar, main, footer)
- [ ] TailwindCSS via CDN, dark mode
- [ ] Tela de login funcional
- [ ] api.js com fetch wrapper + JWT
- [ ] Proteção de rotas (redirect se sem token)

### Fase 2 — Chat (2 dias)
- [ ] Interface de chat (bolhas de mensagem)
- [ ] Conexão WebSocket com autenticação
- [ ] Envio/recebimento de mensagens em tempo real
- [ ] Exibição de intent
- [ ] Indicador de "processando"

### Fase 3 — Voz (2 dias)
- [ ] Botão de microfone com gravação
- [ ] Envio para transcrição
- [ ] Playback de resposta sintetizada
- [ ] Modo voz contínuo (loop completo)
- [ ] Visualização de áudio (waveform simples)

### Fase 4 — IoT (2 dias)
- [ ] Grid de cards de dispositivos
- [ ] Controles de on/off
- [ ] Envio de comandos customizados
- [ ] Polling para atualização de estado
- [ ] Indicadores visuais por tipo/status

### Fase 5 — Polish (1 dia)
- [ ] Status do sistema no header
- [ ] Notificações toast (sucesso/erro)
- [ ] Animações suaves
- [ ] Responsividade mobile
- [ ] Testes manuais end-to-end

---

## 9. Métricas de Sucesso

| Métrica | Alvo |
|---------|------|
| Todas as features da API acessíveis via UI | 100% |
| Funciona sem build step | Sim |
| Latência percebida (UI → resposta) | < 2s |
| Funciona no Chrome/Firefox/Edge | Sim |
| Modo voz completo funcionando | STT → Agent → TTS loop |

---

## 10. Dependências

- Backend Athena rodando em localhost:8000
- Endpoints de auth implementados (/auth/login, /auth/register)
- Endpoints de conversação, voz e devices funcionais
- Browser moderno com suporte a WebSocket e MediaRecorder
- Conexão com internet (para CDN do Tailwind — ou inline)

---

## 11. Decisões Técnicas

| Decisão | Justificativa |
|---------|--------------|
| Vanilla JS (sem React/Vue) | Simplicidade, zero build, roda direto do FastAPI |
| TailwindCSS via CDN | Dark mode fácil, responsivo, sem setup |
| Servido pelo FastAPI (StaticFiles) | Um único servidor, sem CORS extra |
| WebSocket para chat | Baixa latência, experiência de conversa fluida |
| Polling para IoT | Simples de implementar, suficiente para MVP |
| localStorage para JWT | Padrão simples para app local |
