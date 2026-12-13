# Guia de Publicação na AWS (Amplify Hosting + Backend FastAPI)

Este guia publica o **App Flutter Web (PWA instalável)** da Hermione no **AWS Amplify Hosting** conectado ao repositório GitHub (`https://github.com/higovale-hub/Hermione`), no mesmo fluxo utilizado no projeto *Controle de Clientes*.

> **Arquitetura em Produção:**
> - **Frontend / App PWA (`https://main.<app-id>.amplifyapp.com/`):** hospedado no **AWS Amplify Hosting** via [`amplify.yml`](../amplify.yml) (build automático a cada `git push` na branch `main`, com HTTPS e instalável no celular/PC).
> - **Backend API + Multi-IA + Nutrição + IoT (`https://api.seu-dominio.com`):** hospedado na **AWS EC2** via [`infra/deploy.sh`](../infra/deploy.sh) + [`infra/docker-compose.prod.yml`](../infra/docker-compose.prod.yml) (Caddy com HTTPS automático, FastAPI, PostgreSQL 16 com backups diários, Redis 7 e Mosquitto TLS 8883).

---

## Passo 1 — Publicar o Backend FastAPI na AWS (se ainda não subiu)

Se o backend ainda não está em uma URL HTTPS pública:
1. Configure a AWS CLI (`aws configure`) e siga [`infra/DEPLOY.md`](../infra/DEPLOY.md) executando `./infra/deploy.sh`.
2. Anote a URL pública HTTPS do backend (ex.: `https://api.hermione.seu-dominio.com` ou o domínio/IP com TLS configurado no `Caddyfile`).
3. No `.env.prod` do backend na EC2, garanta que o CORS de produção permita a URL do Amplify (você obterá o domínio exato no Passo 2):
   ```env
   ENVIRONMENT=production
   CORS_ORIGINS_PRODUCTION=["https://main.<SEU-APP-ID>.amplifyapp.com"]
   ```

---

## Passo 2 — Conectar o Repositório no AWS Amplify Hosting

1. Acesse o **Console AWS → AWS Amplify → Create new app**.
2. Escolha **GitHub** como provedor e autorize o repositório **`higovale-hub/Hermione`**.
3. Selecione a branch **`main`**.
4. O Amplify detectará automaticamente o arquivo **`amplify.yml`** na raiz do repositório (`baseDirectory: app/build/web`).
5. Expanda **Advanced settings → Environment variables** e adicione:
   | Variável | Exemplo de Valor |
   |---|---|
   | `API_BASE_URL` | `https://api.hermione.seu-dominio.com` |
   | `WS_BASE_URL` | `wss://api.hermione.seu-dominio.com` |
6. Clique em **Save and deploy**.
   - O 1º build leva ~3 minutos (baixa o Flutter SDK `stable` em `.flutter-sdk/` e gera `app/build/web`).
   - Os próximos builds reutilizam o cache do Amplify e concluem bem mais rápido.
7. Ao concluir, o Amplify gera sua URL HTTPS pública (ex.: `https://main.xxxxxxxxxxxx.amplifyapp.com/`).

---

## Passo 3 — Regra de Rewrite para Rotas SPA (Flutter Web)

No Console do Amplify → **Hosting → Rewrites and redirects**, adicione uma regra para rotas internas funcionarem ao recarregar a página:
- **Source address:** `</^[^.]+$|\.(?!(css|gif|ico|jpg|js|json|png|svg|txt|wasm|woff2|ttf|otf)$)([^.]+$)/>`
- **Target address:** `/index.html`
- **Type:** `200 (Rewrite)`

---

## Passo 4 — Liberar o Domínio do Amplify no CORS do Backend

Atualize `CORS_ORIGINS_PRODUCTION` no backend (SSM Parameter Store / `.env.prod` da EC2) com a URL gerada pelo Amplify:
```env
CORS_ORIGINS_PRODUCTION=["https://main.xxxxxxxxxxxx.amplifyapp.com"]
```
Reinicie o container `backend` (`docker compose -f docker-compose.prod.yml restart backend`).

---

## Passo 5 — Instalar a Hermione como App no Celular (PWA)

1. Abra a URL do Amplify (`https://main.xxxxxxxxxxxx.amplifyapp.com/`) no **Chrome (Android)** ou **Safari (iPhone)**.
2. No Android: toque no menu `⋮` → **Adicionar à tela inicial / Instalar app**.
3. No iPhone: toque em **Compartilhar** → **Adicionar à Tela de Início**.
4. Faça login com sua conta cadastrada (ex.: `higovale@gmail.com`).

---

## Testar o Build Web (PWA) Localmente Antes de Subir

```powershell
cd app
C:\Users\higov\develop\flutter\bin\flutter.bat build web --release --dart-define=API_BASE_URL=http://localhost:8000 --dart-define=WS_BASE_URL=ws://localhost:8000
# Para abrir direto no Chrome em desenvolvimento:
C:\Users\higov\develop\flutter\bin\flutter.bat run -d chrome --dart-define=API_BASE_URL=http://localhost:8000 --dart-define=WS_BASE_URL=ws://localhost:8000
```
