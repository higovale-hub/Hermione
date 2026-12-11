# Deploy do Hermione na AWS

Guia completo para deploy do projeto Hermione na AWS utilizando o script automatizado `deploy.sh`.

## Arquitetura

O deploy provisiona a seguinte arquitetura na AWS:

```
┌─────────────────────────────────────────────────────────────┐
│                         AWS Cloud                            │
│                                                              │
│  ┌──────────────┐         ┌─────────────────────────────┐   │
│  │ Alexa Skill  │         │       EC2 (t3.medium)       │   │
│  │   Lambda     │─HTTPS──▶│  ┌─────────────────────┐   │   │
│  │  (Node.js)   │         │  │  Caddy (SSL + Proxy) │   │   │
│  └──────────────┘         │  │    :443 → :8000      │   │   │
│                           │  └──────────┬───────────┘   │   │
│  ┌──────────────┐         │             │               │   │
│  │  Parameter   │         │  ┌──────────▼───────────┐   │   │
│  │   Store      │◀────────│  │  FastAPI Backend      │   │   │
│  │/hermione/prod│         │  │      :8000            │   │   │
│  └──────────────┘         │  └──────────┬───────────┘   │   │
│                           │             │               │   │
│  ┌──────────────┐         │  ┌──────────┼───────────┐   │   │
│  │ Elastic IP   │─────────│  │  Docker Compose       │   │   │
│  │(IP estático) │         │  │  PostgreSQL | Redis   │   │   │
│  └──────────────┘         │  │  Mosquitto (MQTT)     │   │   │
│                           │  └──────────────────────┘   │   │
│                           └─────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

**Componentes:**

- **EC2 (t3.medium)** — Instância com Docker Compose rodando todos os serviços
- **Caddy** — Reverse proxy com SSL automático (Let's Encrypt) e redirect HTTP→HTTPS
- **FastAPI Backend** — API principal do Hermione (:8000, exposta apenas via Caddy)
- **PostgreSQL 16** — Banco de dados com volume persistente
- **Redis 7** — Cache e filas, com senha obrigatória
- **Mosquitto 2** — Broker MQTT para comunicação IoT
- **Lambda** — Função Node.js para processamento de intents da Alexa Skill
- **Parameter Store** — Armazenamento seguro de secrets e configurações

---

## Pré-requisitos

Antes de executar o deploy, certifique-se de que sua máquina local possui:

| Requisito | Versão mínima | Verificação |
|-----------|---------------|-------------|
| AWS CLI | v2+ | `aws --version` |
| Docker | 20+ | `docker --version` |
| Node.js/npm | 18+ | `node --version` |
| Credenciais AWS | — | `aws sts get-caller-identity` |
| Variável ADMIN_IP | — | `echo $ADMIN_IP` |

### Instalação dos pré-requisitos

**AWS CLI:**
```bash
# Linux/macOS
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
unzip awscliv2.zip
sudo ./aws/install

# Verificar
aws --version
```

**Docker:**
```bash
# Instale seguindo: https://docs.docker.com/get-docker/
docker --version
```

**Credenciais AWS:**
```bash
# Configurar credenciais
aws configure
# OU login via SSO
aws sso login
```

**ADMIN_IP (seu IP público):**
```bash
export ADMIN_IP=$(curl -s ifconfig.me)
echo "Seu IP: $ADMIN_IP"
```

---

## Configuração Inicial do Parameter Store

Na primeira execução, o script `deploy.sh` solicita interativamente os valores dos parâmetros que serão armazenados no AWS Systems Manager Parameter Store.

### Parâmetros configurados

| Parâmetro | Tipo | Descrição |
|-----------|------|-----------|
| `/hermione/prod/openai-api-key` | SecureString | Chave da API OpenAI |
| `/hermione/prod/anthropic-api-key` | SecureString | Chave da API Anthropic |
| `/hermione/prod/elevenlabs-api-key` | SecureString | Chave da API ElevenLabs |
| `/hermione/prod/elevenlabs-voice-id` | String | Voice ID do ElevenLabs |
| `/hermione/prod/jwt-secret` | SecureString | Secret para tokens JWT |
| `/hermione/prod/db-user` | String | Usuário do PostgreSQL |
| `/hermione/prod/db-password` | SecureString | Senha do PostgreSQL |
| `/hermione/prod/redis-password` | SecureString | Senha do Redis |
| `/hermione/prod/mqtt-username` | String | Usuário MQTT |
| `/hermione/prod/mqtt-password` | SecureString | Senha MQTT |

### Configuração manual (opcional)

Se preferir configurar os parâmetros antes do deploy:

```bash
# Exemplo: configurar a chave OpenAI
aws ssm put-parameter \
  --name "/hermione/prod/openai-api-key" \
  --type "SecureString" \
  --value "sk-sua-chave-aqui" \
  --description "Chave da API OpenAI"

# Exemplo: configurar usuário do PostgreSQL
aws ssm put-parameter \
  --name "/hermione/prod/db-user" \
  --type "String" \
  --value "hermione_admin" \
  --description "Usuário do PostgreSQL"
```

---

## Execução do Deploy

### Deploy completo (primeira vez)

Provisiona toda a infraestrutura AWS e realiza o deploy dos serviços:

```bash
cd infra/
ADMIN_IP=$(curl -s ifconfig.me) ./deploy.sh
```

O deploy completo executa 11 steps em sequência:

1. Verificação de pré-requisitos
2. Criação do Security Group
3. Criação de IAM Role e Instance Profile
4. Criação do Key Pair SSH
5. Provisionamento da instância EC2
6. Alocação do Elastic IP
7. Configuração do Parameter Store
8. Cópia de arquivos para o EC2
9. Execução do deploy remoto (build + up)
10. Atualização da Lambda Alexa
11. Validação final e resumo

### Atualizar apenas o código (--update-only)

Pula os steps de infraestrutura (1-6) e executa apenas o deploy do código:

```bash
cd infra/
./deploy.sh --update-only
```

Útil para:
- Atualizar o código do backend após mudanças
- Rebuildar containers com novas dependências
- Re-aplicar configurações sem recriar infraestrutura

### Atualizar apenas a Lambda (--lambda-only)

Executa apenas o step de atualização da Lambda Alexa:

```bash
cd infra/
./deploy.sh --lambda-only
```

Útil para:
- Atualizar o código da Alexa Skill
- Alterar variáveis de ambiente da Lambda
- Deploy rápido de mudanças apenas na Lambda

### Com domínio personalizado (SSL Let's Encrypt)

Para usar um domínio próprio em vez de IP com certificado auto-assinado:

```bash
ADMIN_IP=$(curl -s ifconfig.me) DOMAIN_NAME=hermione.seudominio.com ./deploy.sh
```

> **Nota:** O domínio deve apontar (DNS A record) para o Elastic IP da instância antes do deploy.

---

## Variáveis de Configuração

| Variável | Default | Descrição |
|----------|---------|-----------|
| `AWS_REGION` | `us-east-1` | Região AWS para provisionamento |
| `INSTANCE_TYPE` | `t3.medium` | Tipo da instância EC2 (2 vCPU, 4GB RAM) |
| `KEY_NAME` | `hermione-prod-key` | Nome do Key Pair SSH |
| `SG_NAME` | `hermione-backend-sg` | Nome do Security Group |
| `INSTANCE_TAG` | `hermione-prod` | Tag Name da instância EC2 |
| `EIP_TAG` | `hermione-prod-eip` | Tag Name do Elastic IP |
| `LAMBDA_FUNCTION_NAME` | `hermione-alexa-skill` | Nome da função Lambda |
| `PARAM_PREFIX` | `/hermione/prod` | Prefixo dos parâmetros no Parameter Store |
| `ADMIN_IP` | *(obrigatório, sem default)* | IP do administrador para acesso SSH |
| `DOMAIN_NAME` | *(opcional, vazio)* | Domínio para certificado SSL Let's Encrypt |

### Personalizando variáveis

As variáveis podem ser sobrescritas via ambiente:

```bash
# Usar outra região
AWS_REGION=sa-east-1 ADMIN_IP=$(curl -s ifconfig.me) ./deploy.sh

# Instância maior para mais carga
INSTANCE_TYPE=t3.large ADMIN_IP=$(curl -s ifconfig.me) ./deploy.sh
```

---

## Troubleshooting

### Step 1 — Verificação de Pré-requisitos

| Erro | Causa | Solução |
|------|-------|---------|
| `AWS CLI não encontrado` | AWS CLI não instalado | Instale: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html |
| `Docker não encontrado` | Docker não instalado | Instale: https://docs.docker.com/get-docker/ |
| `Credenciais AWS inválidas ou expiradas` | Credenciais não configuradas ou expiradas | Execute `aws configure` ou `aws sso login` |
| `Variável ADMIN_IP não definida` | IP público não fornecido | Execute: `export ADMIN_IP=$(curl -s ifconfig.me)` |

### Step 2 — Security Group

| Erro | Causa | Solução |
|------|-------|---------|
| `Falha ao criar Security Group` | Permissões IAM insuficientes | Verifique que o usuário tem permissão `ec2:CreateSecurityGroup` |
| `Falha ao adicionar regra` | CIDR inválido ou permissão negada | Verifique se ADMIN_IP é um IP válido e permissão `ec2:AuthorizeSecurityGroupIngress` |

### Step 3 — IAM Role

| Erro | Causa | Solução |
|------|-------|---------|
| `Falha ao criar IAM Role` | Permissões IAM insuficientes | Verifique permissão `iam:CreateRole` |
| `Falha ao criar Instance Profile` | Profile já existe com outro nome | Verifique com `aws iam list-instance-profiles` |
| `Falha ao associar role` | Role já associada a outro profile | Remova associação existente ou use profile existente |

### Step 4 — Key Pair

| Erro | Causa | Solução |
|------|-------|---------|
| `Key Pair existe mas .pem não encontrado` | Arquivo .pem perdido | Delete o key pair: `aws ec2 delete-key-pair --key-name hermione-prod-key` e execute novamente |
| `Falha ao criar Key Pair` | Permissão negada ou nome duplicado | Verifique permissão `ec2:CreateKeyPair` |

### Step 5 — EC2

| Erro | Causa | Solução |
|------|-------|---------|
| `Nenhuma AMI encontrada` | Região não suporta Amazon Linux 2023 | Mude a região com `AWS_REGION=us-east-1` |
| `Falha ao criar instância EC2` | Limite de instâncias ou permissão | Verifique limites da conta e permissão `ec2:RunInstances` |
| `Timeout aguardando instância` | Instância falhou no boot | Verifique logs no console: EC2 → Instância → Actions → Monitor → Get System Log |

### Step 6 — Elastic IP

| Erro | Causa | Solução |
|------|-------|---------|
| `Falha ao alocar Elastic IP` | Limite de 5 EIPs por região | Libere EIPs não utilizados ou solicite aumento de limite |
| `Falha ao associar EIP` | Instância não está running | Aguarde instância iniciar ou verifique Step 5 |

### Step 7 — Parameter Store

| Erro | Causa | Solução |
|------|-------|---------|
| `Falha ao criar parâmetro` | Permissão `ssm:PutParameter` ausente | Adicione permissão SSM ao usuário IAM |
| Valor vazio fornecido | Enter pressionado sem digitar valor | Re-execute ou configure manualmente com `aws ssm put-parameter` |

### Step 8 — Cópia de Arquivos (SCP)

| Erro | Causa | Solução |
|------|-------|---------|
| `Connection refused` | SSH não está pronto no EC2 | Aguarde 1-2 minutos após criação e tente `--update-only` |
| `Permission denied (publickey)` | Arquivo .pem incorreto ou permissões | Verifique: `chmod 400 hermione-prod-key.pem` |
| `Host key verification failed` | — | O script usa `-o StrictHostKeyChecking=no` automaticamente |

### Step 9 — Deploy Remoto

| Erro | Causa | Solução |
|------|-------|---------|
| `fetch-secrets.sh falhou` | Parâmetro obrigatório ausente no Parameter Store | Verifique: `aws ssm get-parameters-by-path --path /hermione/prod` |
| `docker compose build falhou` | Dockerfile com erro ou dependência quebrada | Teste localmente: `docker compose -f docker-compose.prod.yml build` |
| `Health check timeout` | Serviço não iniciou a tempo | SSH no EC2 e verifique logs: `docker compose logs` |

### Step 10 — Lambda

| Erro | Causa | Solução |
|------|-------|---------|
| `npm install falhou` | Dependência Node.js com problema | Verifique `alexa-skill/package.json` e teste localmente |
| `update-function-code falhou` | Lambda não existe ou permissão negada | Verifique nome da Lambda e permissão `lambda:UpdateFunctionCode` |

### Step 11 — Validação Final

| Erro | Causa | Solução |
|------|-------|---------|
| `Health check falhou` | Serviços não estão saudáveis | SSH no EC2: `docker compose ps` e `docker compose logs` |
| Certificado auto-assinado (warning) | Normal quando sem domínio | O script usa `--insecure` automaticamente. Configure `DOMAIN_NAME` para SSL válido |

---

## Comandos Úteis Pós-Deploy

### Acesso SSH ao EC2

```bash
ssh -i infra/hermione-prod-key.pem ec2-user@<ELASTIC_IP>
```

### Verificar status dos containers

```bash
ssh -i infra/hermione-prod-key.pem ec2-user@<ELASTIC_IP> \
  "cd /opt/hermione && docker compose -f docker-compose.prod.yml ps"
```

### Ver logs dos containers

```bash
ssh -i infra/hermione-prod-key.pem ec2-user@<ELASTIC_IP> \
  "cd /opt/hermione && docker compose -f docker-compose.prod.yml logs -f --tail=100"
```

### Reiniciar serviços

```bash
ssh -i infra/hermione-prod-key.pem ec2-user@<ELASTIC_IP> \
  "cd /opt/hermione && docker compose -f docker-compose.prod.yml restart"
```

### Verificar health check manualmente

```bash
curl -k https://<ELASTIC_IP>/health
```

---

## Segurança

- **SSH restrito:** Porta 22 aberta apenas para o IP do administrador (ADMIN_IP)
- **Secrets encriptados:** Parameter Store usa SecureString com KMS default da AWS
- **Portas internas:** PostgreSQL (5432) e Redis (6379) não são expostos externamente
- **Redis com senha:** Autenticação obrigatória em produção
- **HTTPS obrigatório:** Caddy redireciona HTTP→HTTPS automaticamente
- **IAM least privilege:** EC2 tem acesso apenas a leitura do SSM no path `/hermione/prod/*`
- **Key pair local:** Arquivo `.pem` com permissões 400 (somente leitura pelo dono)

---

## Idempotência

O script é **idempotente**: pode ser executado múltiplas vezes sem efeitos colaterais. Em cada step, ele verifica se o recurso já existe antes de criar:

- Security Group já existe → pula criação
- IAM Role já existe → pula criação
- Key Pair já existe → pula criação
- EC2 já running → pula provisionamento
- Elastic IP já associado → pula alocação
- Parâmetros já configurados → pula configuração

Isso permite re-executar o script com segurança em caso de falha parcial.
