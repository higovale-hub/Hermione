# Hermione — Plano de Testes QA

## Visão Geral

Este documento define o plano completo de testes para o projeto Hermione. Cobre testes de fumaça, autenticação, conversação, voz, IoT, gerenciamento de pessoas, aprendizagem, interface web, integração, performance e segurança.

**Base URL da API**: `http://localhost:8000/api/v1`  
**Health Check**: `http://localhost:8000/health`  
**Interface Web**: `http://localhost:8000`

---

## 1. Testes de Fumaça (Smoke Tests)

Verificações básicas de que o sistema está operacional.

| # | Teste | Método | Resultado Esperado |
|---|-------|--------|-------------------|
| S01 | Backend inicia com sucesso | `docker compose up` | Container `backend` com status `healthy` |
| S02 | Health endpoint retorna todos os serviços UP | `GET /health` | `{"status": "healthy", "services": {"database": "up", "redis": "up", "mqtt": "up"}}` |
| S03 | Tabelas do banco são criadas | Verificar logs do backend | Mensagem "Database tables created/verified" nos logs |
| S04 | Interface web carrega | Acessar `http://localhost:8000` | Página HTML renderiza com tela de login |
| S05 | Swagger docs carrega | Acessar `http://localhost:8000/docs` | Documentação interativa da API disponível |

### Como executar

```bash
# Iniciar o sistema
start.bat

# Verificar health
curl http://localhost:8000/health

# Verificar logs
logs.bat
```

---

## 2. Testes de Autenticação

| # | Teste | Método | Payload | Resultado Esperado |
|---|-------|--------|---------|-------------------|
| A01 | Registrar novo usuário | `POST /auth/register` | `{"email": "test@test.com", "password": "Senha123!", "name": "Teste"}` | Status 201, retorna dados do usuário |
| A02 | Registrar email duplicado | `POST /auth/register` | Mesmo email de A01 | Status 409, mensagem de conflito |
| A03 | Login com credenciais válidas | `POST /auth/login` | `{"email": "test@test.com", "password": "Senha123!"}` | Status 200, retorna `access_token` + `token_type: bearer` |
| A04 | Login com senha inválida | `POST /auth/login` | `{"email": "test@test.com", "password": "errada"}` | Status 401, mensagem de erro |
| A05 | Acessar endpoint protegido sem token | `GET /persons/` | Sem header Authorization | Status 401 |
| A06 | Acessar endpoint protegido com token expirado | `GET /persons/` | Token JWT expirado | Status 401 |

### Pré-condições
- Sistema rodando e saudável (S01-S02 passando)

### Script de teste rápido

```bash
# Registrar
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"qa@test.com","password":"Test123!","name":"QA"}'

# Login
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"qa@test.com","password":"Test123!"}'

# Usar token retornado
TOKEN="eyJhbG..."
curl http://localhost:8000/api/v1/persons/ -H "Authorization: Bearer $TOKEN"
```

---

## 3. Testes de Conversação

| # | Teste | Método | Payload | Resultado Esperado |
|---|-------|--------|---------|-------------------|
| C01 | Enviar mensagem de texto | `POST /conversation/message` | `{"message": "Olá, tudo bem?"}` | Status 200, resposta com `content` e `intent` |
| C02 | Conexão WebSocket com JWT válido | `WS /conversation/ws?token=JWT` | — | Conexão aceita (status 101) |
| C03 | Conexão WebSocket sem JWT | `WS /conversation/ws` | — | Conexão rejeitada (close code 1008) |
| C04 | Múltiplas mensagens mantêm contexto | WebSocket | Enviar "Meu nome é João" + "Qual meu nome?" | Segunda resposta menciona "João" |
| C05 | Mensagem vazia | `POST /conversation/message` | `{"message": ""}` | Status 422 ou resposta com erro descritivo |
| C06 | Identificação de pessoa | `POST /conversation/message` | `{"message": "É o João"}` | Resposta personalizada, `intent` inclui identificação |
| C07 | Comando de esquecimento | `POST /conversation/message` | `{"message": "Esqueça isso"}` | Resposta confirma remoção do último fato |

### Pré-condições
- Usuário autenticado (A03 passando)
- OpenAI API Key configurada

---

## 4. Testes de Voz

| # | Teste | Método | Payload | Resultado Esperado |
|---|-------|--------|---------|-------------------|
| V01 | Upload de áudio para transcrição | `POST /voice/transcribe` | Arquivo WAV/WebM válido | Status 200, retorna `{"text": "..."}` |
| V02 | Sintetizar texto em áudio | `POST /voice/synthesize` | `{"text": "Olá mundo"}` | Status 200, retorna bytes MP3 (Content-Type: audio/mpeg) |
| V03 | Upload de arquivo inválido | `POST /voice/transcribe` | Arquivo .txt ou corrompido | Status 503 com mensagem de erro descritiva |
| V04 | Síntese com falha no TTS | `POST /voice/synthesize` | `{"text": "..."}` (com ElevenLabs indisponível) | Erro com mensagem de fallback |

### Pré-condições
- Usuário autenticado
- ElevenLabs API Key configurada (para V02)
- OpenAI API Key configurada (para V01 via Whisper)

### Arquivos de teste

Preparar previamente:
- `test_audio_valid.wav` — áudio claro em português (~5 segundos)
- `test_audio_noise.wav` — áudio com ruído
- `test_invalid.txt` — arquivo não-áudio

---

## 5. Testes de IoT / Dispositivos

| # | Teste | Método | Payload | Resultado Esperado |
|---|-------|--------|---------|-------------------|
| D01 | Listar dispositivos (vazio) | `GET /devices/` | — | Status 200, retorna `[]` |
| D02 | Enviar comando a dispositivo desconhecido | `POST /devices/command` | `{"device_id": "inexistente", "action": "turn_on"}` | Erro (404 ou mensagem de dispositivo não encontrado) |
| D03 | Enviar comando a dispositivo offline | `POST /devices/command` | `{"device_id": "esp32-offline", "action": "turn_on"}` | Erro indicando dispositivo offline |
| D04 | Discovery via MQTT | Publicar em `hermione/devices/esp32-test/discovery` | `{"device_id":"esp32-test","type":"light","name":"Luz Teste"}` | Dispositivo aparece em `GET /devices/` |
| D05 | Atualização de estado via MQTT | Publicar em `hermione/devices/esp32-test/state` | `{"on": true, "brightness": 75}` | Estado refletido em `GET /devices/esp32-test` |
| D06 | Publicação de dados de sensores | Publicar em `hermione/devices/esp32-test/sensors` | `{"temperature": 25.3, "humidity": 60}` | Dados armazenados e acessíveis |

### Pré-condições
- Broker MQTT rodando (porta 1883)
- Usuário autenticado

### Ferramentas para teste MQTT

```bash
# Publicar discovery
mosquitto_pub -h localhost -t "hermione/devices/esp32-test/discovery" \
  -m '{"device_id":"esp32-test","type":"light","name":"Luz Teste","capabilities":["on_off"]}'

# Publicar estado
mosquitto_pub -h localhost -t "hermione/devices/esp32-test/state" \
  -m '{"on":true,"brightness":75}'

# Monitorar todos os tópicos Hermione
mosquitto_sub -h localhost -t "hermione/#" -v
```

---

## 6. Testes de Gerenciamento de Pessoas

| # | Teste | Método | Payload | Resultado Esperado |
|---|-------|--------|---------|-------------------|
| P01 | Criar pessoa | `POST /persons/` | `{"name":"Maria","nicknames":["Mari"],"personality_config":{"formality":0.5,"humor":0.5,"detail_level":"normal"}}` | Status 201, retorna pessoa criada com `id` |
| P02 | Criar pessoa com nome duplicado | `POST /persons/` | Mesmo nome do P01 | Status 409, conflito |
| P03 | Listar pessoas | `GET /persons/` | — | Status 200, retorna apenas pessoas do usuário autenticado |
| P04 | Atualizar personality_config | `PUT /persons/{id}` | `{"personality_config":{"formality":0.8,"humor":0.2,"detail_level":"detailed"}}` | Status 200, config atualizada refletida |
| P05 | Deletar pessoa | `DELETE /persons/{id}` | — | Status 204, fatos associados também removidos |
| P06 | Acesso cross-account | `GET /persons/{id}` com token de outro usuário | — | Status 404 (não expõe existência) |

### Pré-condições
- Dois usuários registrados (para teste P06)
- Usuário autenticado

---

## 7. Testes do Learning Engine

| # | Teste | Método | Cenário | Resultado Esperado |
|---|-------|--------|---------|-------------------|
| L01 | Fato extraído de conversa | Conversar com pessoa identificada: "Eu gosto de café" | Fato aparece em `GET /persons/{id}/facts` |
| L02 | Confiança aumenta com repetição | Mencionar mesmo fato em 3 conversas diferentes | Campo `confidence` do fato aumenta |
| L03 | Decay de confiança | Fato sem reforço por 30+ dias | `confidence` diminui (verificar com query ao banco) |
| L04 | "Esqueça isso" | Enviar "esqueça isso" após ensinar um fato | Último fato aprendido removido de `/facts` |
| L05 | "Esqueça que gosto de café" | Enviar frase específica | Fato sobre café removido, outros mantidos |

### Pré-condições
- Pessoa criada e identificada
- OpenAI API Key configurada
- Learning Engine ativo

### Verificação

```bash
# Após conversa, verificar fatos
TOKEN="..."
PERSON_ID="..."
curl http://localhost:8000/api/v1/persons/$PERSON_ID/facts \
  -H "Authorization: Bearer $TOKEN"
```

---

## 8. Testes de Interface Web (Manuais)

| # | Teste | Ação | Resultado Esperado |
|---|-------|------|-------------------|
| W01 | Tela de login renderiza | Acessar `http://localhost:8000` | Formulário de login visível (email + senha + botão) |
| W02 | Fluxo de registro | Clicar "Registrar", preencher dados, submeter | Conta criada, redirecionado para login |
| W03 | Chat envia e recebe | Login → Chat → Digitar "Olá" → Enter | Mensagem aparece na conversa, resposta da Hermione exibida |
| W04 | Gravação de voz | Clicar microfone → Falar → Parar | Indicador visual de gravação, transcrição aparece no chat |
| W05 | Aba de dispositivos | Navegar para aba IoT | Lista de dispositivos (ou mensagem de vazio) |
| W06 | Página de status | Navegar para aba Status | Indicadores de saúde (database, redis, mqtt) |
| W07 | Dark mode renderiza corretamente | Verificar todas as telas | Cores consistentes, sem elementos ilegíveis |
| W08 | Responsivo em tablet | Redimensionar janela (768px) | Layout adapta sem quebrar, sidebar recolhe |

### Checklist de Acessibilidade

- [ ] Labels em inputs de formulário
- [ ] Botões com texto ou aria-label
- [ ] Contraste adequado (WCAG AA)
- [ ] Navegação por teclado funcional
- [ ] Focus visível em elementos interativos

---

## 9. Testes de Integração (End-to-End)

### I01 — Fluxo completo de conversação

```
1. POST /auth/register → 201
2. POST /auth/login → 200 + token
3. POST /conversation/message {"message": "Olá"} → 200 + resposta
4. Verificar que resposta contém "content" e "intent"
```

**Resultado esperado**: Todo o fluxo executa sem erros, resposta coerente.

---

### I02 — Fluxo completo de voz

```
1. Login → obter token
2. POST /voice/transcribe (enviar áudio) → texto
3. POST /conversation/message {"message": texto_transcrito} → resposta
4. POST /voice/synthesize {"text": resposta.content} → bytes MP3
5. Verificar que MP3 é válido (header ID3 ou MPEG frame)
```

**Resultado esperado**: Áudio → texto → resposta → áudio funciona sem falhas.

---

### I03 — Fluxo completo IoT

```
1. Publicar MQTT discovery: hermione/devices/esp32-int/discovery
2. GET /devices/ → verificar que esp32-int aparece
3. POST /devices/command {"device_id": "esp32-int", "action": "turn_on"}
4. Verificar MQTT: mensagem recebida em hermione/devices/esp32-int/command
```

**Resultado esperado**: Dispositivo descoberto via MQTT responde a comandos via API.

---

### I04 — Fluxo completo de memória

```
1. POST /persons/ {"name": "Carlos"} → 201
2. POST /conversation/message {"message": "É o Carlos. Eu gosto de rock."}
3. GET /persons/{id}/facts → verificar fato sobre "rock"
4. DELETE /persons/{id}/facts/{fact_id} → 204
5. GET /persons/{id}/facts → fato removido
```

**Resultado esperado**: Aprendizagem funciona end-to-end e fatos são gerenciáveis.

---

## 10. Testes de Performance

| # | Teste | Método | Meta | Ferramenta |
|---|-------|--------|------|-----------|
| PF01 | Tempo de resposta — conversação texto | `POST /conversation/message` | < 2 segundos | `curl -w '%{time_total}'` ou k6 |
| PF02 | Tempo de resposta — voz completa (STT + Agent + TTS) | Fluxo I02 | < 3 segundos | Script com medição de tempo |
| PF03 | Tempo de resposta — health check | `GET /health` | < 500ms | `curl -w '%{time_total}'` |
| PF04 | Conexões WebSocket concorrentes | 10 WS simultâneos | Todas mantêm conexão estável | `wscat` ou script Node.js |

### Script de teste de carga básico

```bash
# Health check performance
for i in $(seq 1 10); do
  curl -s -o /dev/null -w "%{time_total}\n" http://localhost:8000/health
done

# Conversation performance
time curl -X POST http://localhost:8000/api/v1/conversation/message \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message": "Qual o clima hoje?"}'
```

### Critérios de Aceitação

| Métrica | Aceitável | Ideal |
|---------|-----------|-------|
| Resposta texto | < 2s | < 1.5s |
| Resposta voz completa | < 3s | < 2.5s |
| Health check | < 500ms | < 200ms |
| WebSocket conexões simultâneas | 10 | 50+ |

---

## 11. Testes de Segurança

| # | Teste | Método | Resultado Esperado |
|---|-------|--------|-------------------|
| SEC01 | JWT expiração é respeitada | Usar token após tempo de expiração (30min) | Status 401 |
| SEC02 | CORS impede origens não autorizadas | Request de origem não listada | Header `Access-Control-Allow-Origin` ausente, request bloqueado |
| SEC03 | Senha com hash (bcrypt) | Verificar no banco de dados | Campo password contém hash bcrypt (`$2b$...`), nunca plaintext |
| SEC04 | Tópicos MQTT protegidos | Tentar publicar sem autenticação do backend | Dispositivos só recebem comandos do backend autenticado |
| SEC05 | Resistência a SQL injection | Enviar payloads maliciosos nos inputs | Nenhuma query executada; SQLAlchemy usa queries parametrizadas |
| SEC06 | Token JWT inválido rejeitado | Enviar token adulterado (signature alterada) | Status 401 |
| SEC07 | Rate limiting (se implementado) | Enviar 100+ requests em 1 segundo | Requests rejeitados após limite (429) |

### Payloads de teste SQL Injection

```json
// Testar em todos os campos de input
{"email": "'; DROP TABLE users; --", "password": "test"}
{"message": "'; SELECT * FROM users; --"}
{"name": "Robert'; DROP TABLE persons; --"}
```

**Resultado esperado**: Nenhuma query SQL é executada; erros de validação retornados.

### Verificação de hash de senha

```sql
-- Conectar ao PostgreSQL
docker exec -it infra-postgres-1 psql -U hermione -d hermione

-- Verificar que senhas estão com hash
SELECT email, password FROM users LIMIT 5;
-- Deve retornar algo como: $2b$12$...
```

### Verificação de CORS

```bash
# Request de origem não autorizada
curl -H "Origin: http://malicious-site.com" \
  -H "Access-Control-Request-Method: POST" \
  -X OPTIONS http://localhost:8000/api/v1/auth/login

# Verificar headers da resposta — não deve ter Allow-Origin para esta origem
```

---

## 12. Matriz de Prioridade

| Prioridade | Categoria | Justificativa |
|-----------|-----------|--------------|
| 🔴 Alta | Smoke Tests (S01-S05) | Sem isso, nada funciona |
| 🔴 Alta | Autenticação (A01-A06) | Segurança básica |
| 🔴 Alta | Segurança (SEC01-SEC07) | Proteção de dados |
| 🟡 Média | Conversação (C01-C07) | Core do produto |
| 🟡 Média | Integração (I01-I04) | Fluxos críticos |
| 🟡 Média | Pessoas (P01-P06) | Funcionalidade importante |
| 🟢 Normal | Voz (V01-V04) | Depende de APIs externas |
| 🟢 Normal | IoT (D01-D06) | Requer hardware/simulação |
| 🟢 Normal | Performance (PF01-PF04) | Otimização |
| 🔵 Baixa | Interface Web (W01-W08) | Testes manuais |
| 🔵 Baixa | Learning Engine (L01-L05) | Feature avançada |

---

## 13. Ambiente de Testes

### Setup necessário

1. Docker Desktop rodando
2. Projeto iniciado via `start.bat`
3. Health check retornando `healthy`
4. Chaves de API configuradas no `.env`:
   - `OPENAI_API_KEY` (para testes de conversação e voz)
   - `ELEVENLABS_API_KEY` + `ELEVENLABS_VOICE_ID` (para testes de TTS)

### Ferramentas recomendadas

| Ferramenta | Uso |
|-----------|-----|
| `curl` / `httpie` | Testes manuais de API |
| Postman / Insomnia | Testes interativos com coleções |
| `pytest` | Testes automatizados Python |
| `mosquitto_pub` / `mosquitto_sub` | Testes MQTT |
| `wscat` | Testes WebSocket |
| DevTools (Browser) | Testes de interface web |
| `k6` / `locust` | Testes de carga |

### Dados de teste padrão

```json
{
  "test_user": {
    "email": "qa@hermione.test",
    "password": "QaTest123!",
    "name": "QA Tester"
  },
  "test_person": {
    "name": "Pessoa Teste",
    "nicknames": ["Teste"],
    "personality_config": {
      "formality": 0.5,
      "humor": 0.5,
      "detail_level": "normal"
    }
  },
  "test_device": {
    "device_id": "esp32-qa-test",
    "type": "light",
    "name": "Luz QA"
  }
}
```

---

## 14. Critérios de Aprovação

### Para release MVP

- ✅ Todos os Smoke Tests passando (S01-S05)
- ✅ Todos os testes de Autenticação passando (A01-A06)
- ✅ Testes de Conversação C01-C05 passando
- ✅ Testes de Segurança SEC01-SEC06 passando
- ✅ Health check < 500ms (PF03)
- ✅ Pelo menos 1 fluxo de integração completo (I01)

### Para release completa

- ✅ Todos os testes automatizáveis passando
- ✅ Testes manuais de interface aprovados
- ✅ Performance dentro dos limites definidos
- ✅ Nenhum bug de segurança aberto
- ✅ Fluxo de voz completo funcionando (I02)
- ✅ Fluxo IoT completo funcionando (I03)

---

## 15. Registro de Execução

| Data | Executor | Categorias Testadas | Resultado | Observações |
|------|----------|--------------------|-----------| ------------|
| | | | | |
| | | | | |
| | | | | |

> Preencher a cada rodada de testes executada.
