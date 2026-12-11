# PRD - Segurança e Controle de Acesso

## 1. Resumo Executivo

**Produto:** Athena — Hardening de Segurança  
**Tipo:** Sistema de controle de acesso e bloqueio de registro  
**Versão:** 1.0  
**Data:** Julho 2026  

Este PRD define as medidas de segurança necessárias para preparar a Athena para deploy em produção e publicação da Alexa Skill. O objetivo principal é fechar o registro público de contas, promover a conta existente a **proprietário (owner)**, e garantir que apenas o proprietário consiga acessar o sistema no primeiro momento.

---

## 2. Problema

O sistema atual apresenta vulnerabilidades críticas para deploy em produção:

- **Registro aberto:** Qualquer pessoa com acesso ao endpoint `/register` pode criar uma conta
- **Sem sistema de roles:** O model `User` não possui campo de papel/permissão
- **Alexa sem validação de owner:** A Alexa Skill aceita qualquer token válido sem verificar se é o proprietário
- **Sem proteção contra acesso não autorizado:** Uma vez publicada a Skill, qualquer usuário Alexa poderia vincular conta
- **JWT secret fraco:** O default `"change-me-in-production"` é inseguro

---

## 3. Solução

Implementar um sistema de segurança em camadas:

1. **Desabilitar registro público** — O endpoint `/register` é removido ou bloqueado
2. **Sistema de roles** — Adicionar campo `role` ao model `User` com valores: `owner`, `admin`, `user`
3. **Promover conta existente** — Migration que atribui `role = "owner"` à conta já criada
4. **Validação na Alexa** — Apenas tokens de usuários com role `owner` são aceitos
5. **Convite controlado** — Futuramente, o owner pode convidar usuários (fora do escopo v1)

---

## 4. Requisitos Funcionais

### 4.1 Bloqueio de Registro

| ID | Requisito | Prioridade |
|----|-----------|------------|
| SEC-01 | O endpoint `POST /register` deve retornar `403 Forbidden` com mensagem "Registro desabilitado" | Alta |
| SEC-02 | Adicionar flag `REGISTRATION_ENABLED=false` no config para controlar registro | Alta |
| SEC-03 | Mesmo com registro desabilitado, o login continua funcionando normalmente | Alta |

### 4.2 Sistema de Roles

| ID | Requisito | Prioridade |
|----|-----------|------------|
| SEC-04 | Adicionar campo `role` ao model `User` com enum: `owner`, `admin`, `user` | Alta |
| SEC-05 | Default para novos usuários (se registro reabilitado): `role = "user"` | Média |
| SEC-06 | Criar migration que atribui `role = "owner"` ao primeiro/único usuário existente | Alta |
| SEC-07 | Apenas um usuário pode ter `role = "owner"` no sistema | Alta |
| SEC-08 | Token JWT deve incluir `role` no payload | Alta |

### 4.3 Middleware de Autorização

| ID | Requisito | Prioridade |
|----|-----------|------------|
| SEC-09 | Criar dependency `require_owner` que valida se o user autenticado é owner | Alta |
| SEC-10 | Criar dependency `require_role(roles)` genérica para futuras expansões | Média |
| SEC-11 | Endpoints administrativos (gerenciar usuários, configurações) exigem role `owner` | Alta |

### 4.4 Segurança da Alexa Skill

| ID | Requisito | Prioridade |
|----|-----------|------------|
| SEC-12 | O endpoint `/alexa/conversation` deve validar que o token pertence ao owner | Alta |
| SEC-13 | Remover fallback para `"alexa_anonymous"` — sem token válido = rejeitar requisição | Alta |
| SEC-14 | Smart Home Skill deve verificar que o Account Linking token pertence ao owner | Alta |
| SEC-15 | Se um não-owner tentar usar a Skill, responder: "Acesso não autorizado. Esta skill é privada." | Alta |
| SEC-16 | Validar `alexa_skill_id` em todas as requisições da Alexa para prevenir spoofing | Média |

### 4.5 Hardening de Produção

| ID | Requisito | Prioridade |
|----|-----------|------------|
| SEC-17 | JWT secret deve ser gerado automaticamente (256 bits) se não definido no .env | Alta |
| SEC-18 | Rejeitar startup se `jwt_secret == "change-me-in-production"` em modo produção | Alta |
| SEC-19 | Rate limiting no endpoint `/login` (máximo 5 tentativas por IP em 15 min) | Alta |
| SEC-20 | CORS restrito apenas a domínios conhecidos em produção | Média |
| SEC-21 | Headers de segurança (HSTS, X-Content-Type-Options, X-Frame-Options) | Média |
| SEC-22 | Logging de tentativas de acesso não autorizado | Média |
| SEC-23 | Token de refresh com rotação (access token 15min, refresh token 7 dias) | Média |

---

## 5. Requisitos Não-Funcionais

| ID | Requisito |
|----|-----------|
| NFR-01 | Zero downtime na aplicação da migration de roles |
| NFR-02 | Compatibilidade total com tokens JWT já emitidos (graceful upgrade) |
| NFR-03 | Logs de segurança não devem expor dados sensíveis (senhas, tokens completos) |
| NFR-04 | Tempo de resposta dos checks de autorização < 5ms |

---

## 6. Arquitetura de Segurança

### 6.1 Fluxo de Autenticação (Pós-implementação)

```
┌──────────┐      ┌─────────┐      ┌──────────────┐
│  Cliente  │─────▶│  Login  │─────▶│  Verificar   │
│ (Web/App) │      │ /login  │      │  Credenciais │
└──────────┘      └─────────┘      └──────┬───────┘
                                           │
                                    ┌──────▼───────┐
                                    │ Gerar JWT    │
                                    │ com role     │
                                    └──────┬───────┘
                                           │
                                    ┌──────▼───────┐
                                    │ Retornar     │
                                    │ access_token │
                                    └──────────────┘
```

### 6.2 Fluxo Alexa (Pós-implementação)

```
┌───────┐      ┌───────────┐      ┌─────────────────┐
│ Alexa │─────▶│ Custom    │─────▶│ Backend         │
│ Echo  │      │ Skill     │      │ /alexa/convo    │
└───────┘      └───────────┘      └────────┬────────┘
                                           │
                                    ┌──────▼───────┐
                                    │ Resolve      │
                                    │ Token        │
                                    └──────┬───────┘
                                           │
                                    ┌──────▼───────┐
                                    │ Verificar    │
                                    │ role=owner   │
                                    └──────┬───────┘
                                           │
                              ┌─────────────┴──────────────┐
                              │                            │
                       ┌──────▼──────┐            ┌───────▼───────┐
                       │ ✓ Processar │            │ ✗ "Acesso     │
                       │ Requisição  │            │ não autorizado"│
                       └─────────────┘            └───────────────┘
```

### 6.3 Modelo de Dados (Alteração)

```python
class UserRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    USER = "user"

class User(Base):
    # ... campos existentes ...
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, default=UserRole.USER.value
    )
```

---

## 7. Plano de Migration

### Passo 1: Adicionar coluna `role`
```sql
ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'user';
```

### Passo 2: Promover owner
```sql
UPDATE users SET role = 'owner' WHERE id = (
    SELECT id FROM users ORDER BY created_at ASC LIMIT 1
);
```

> **Nota:** Se houver apenas uma conta (cenário atual), ela automaticamente vira owner.

---

## 8. Configurações de Ambiente

Novas variáveis de ambiente necessárias:

```env
# Segurança
REGISTRATION_ENABLED=false
JWT_SECRET=<gerar-com-openssl-rand-hex-32>
ENVIRONMENT=production

# Rate Limiting
LOGIN_RATE_LIMIT_MAX=5
LOGIN_RATE_LIMIT_WINDOW_MINUTES=15

# Alexa Security
ALEXA_SKILL_ID=amzn1.ask.skill.xxxxx
ALEXA_OWNER_ONLY=true
```

---

## 9. Fases de Implementação

### Fase 1 — Crítica (Deploy-ready)
- [ ] SEC-01: Bloquear registro
- [ ] SEC-04, SEC-06: Sistema de roles + migration owner
- [ ] SEC-08: Role no JWT
- [ ] SEC-09: Dependency `require_owner`
- [ ] SEC-12, SEC-13: Validação owner na Alexa
- [ ] SEC-17, SEC-18: JWT secret seguro
- [ ] SEC-19: Rate limiting no login

### Fase 2 — Reforço
- [ ] SEC-14, SEC-16: Smart Home Skill validação
- [ ] SEC-20, SEC-21: CORS + headers de segurança
- [ ] SEC-22: Logging de segurança
- [ ] SEC-23: Refresh tokens

### Fase 3 — Expansão (futuro)
- [ ] Sistema de convites (owner convida novos usuários)
- [ ] Roles granulares (admin pode controlar IoT mas não alterar config)
- [ ] 2FA para o owner
- [ ] Audit log completo

---

## 10. Riscos e Mitigações

| Risco | Impacto | Mitigação |
|-------|---------|-----------|
| Token JWT existente não tem role | Usuário perde acesso | Graceful upgrade: se token não tem role, buscar no DB |
| Owner perde acesso | Sistema inacessível | Script de recovery via CLI (reset password com acesso ao servidor) |
| Alexa Skill rejeitada na certificação | Não publica | Seguir todas as políticas de segurança da Amazon |
| Brute force no login | Conta comprometida | Rate limiting + logging + alerta |

---

## 11. Critérios de Aceite

1. ✅ Endpoint `/register` retorna 403 quando `REGISTRATION_ENABLED=false`
2. ✅ Conta existente tem `role = "owner"` após migration
3. ✅ JWT inclui claim `role` após login
4. ✅ Alexa Skill recusa usuários não-owner com mensagem clara
5. ✅ Aplicação recusa iniciar com JWT secret default em produção
6. ✅ Rate limiting funciona no `/login`
7. ✅ Todos os endpoints sensíveis exigem role `owner`
8. ✅ Testes automatizados cobrem todos os cenários de acesso negado

---

## 12. Referências

- [OWASP Authentication Cheatsheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html)
- [Alexa Account Linking](https://developer.amazon.com/en-US/docs/alexa/account-linking/understand-account-linking.html)
- [FastAPI Security](https://fastapi.tiangolo.com/tutorial/security/)
- PRD_ALEXA_INTEGRATION.md — Integração com Alexa
- PRD.md — Visão geral do produto
