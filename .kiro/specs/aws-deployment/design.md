# Design Document - AWS Deployment

## Overview

Este documento descreve a arquitetura técnica e o design do deploy do Hermione na AWS. A solução utiliza uma instância EC2 executando Docker Compose para os serviços de backend, com Caddy como reverse proxy para SSL automático, e uma função Lambda atualizada para a Alexa Skill. Todo o provisionamento é gerenciado por um script bash idempotente.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         AWS Cloud                                │
│                                                                  │
│  ┌──────────────┐         ┌─────────────────────────────────┐   │
│  │ Alexa Skill  │         │         EC2 (t3.medium)         │   │
│  │   Lambda     │─HTTPS──▶│  ┌─────────────────────────┐   │   │
│  │  (Node.js)   │         │  │    Caddy (Reverse Proxy) │   │   │
│  └──────────────┘         │  │    :443 → :8000          │   │   │
│         │                 │  └───────────┬──────────────┘   │   │
│         │                 │              │                    │   │
│  ┌──────▼──────┐         │  ┌───────────▼──────────────┐   │   │
│  │  Parameter   │         │  │   FastAPI Backend :8000   │   │   │
│  │   Store      │◀────────│  └───────────┬──────────────┘   │   │
│  │/hermione/prod│         │              │                    │   │
│  └──────────────┘         │  ┌───────────┼──────────────┐   │   │
│                           │  │     Docker Compose        │   │   │
│  ┌──────────────┐         │  │  ┌────────┐ ┌────────┐   │   │   │
│  │ Elastic IP   │─────────│  │  │Postgres│ │ Redis  │   │   │   │
│  │(IP estático) │         │  │  │  :5432 │ │ :6379  │   │   │   │
│  └──────────────┘         │  │  └────────┘ └────────┘   │   │   │
│                           │  │  ┌─────────────────────┐  │   │   │
│                           │  │  │  Mosquitto :1883    │  │   │   │
│                           │  │  └─────────────────────┘  │   │   │
│                           │  └───────────────────────────┘   │   │
│                           └─────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## Components and Interfaces

### 1. EC2 Instance

| Propriedade | Valor |
|------------|-------|
| Tipo | t3.medium (2 vCPU, 4GB RAM) |
| AMI | Amazon Linux 2023 (al2023-ami-*) |
| Storage | 30GB gp3 EBS |
| Key Pair | hermione-prod-key |
| IAM Role | hermione-ec2-role |

**User-Data Script (cloud-init):**

```bash
#!/bin/bash
set -e

# Install Docker
dnf update -y
dnf install -y docker
systemctl enable docker
systemctl start docker

# Install Docker Compose plugin
DOCKER_COMPOSE_VERSION="v2.27.0"
mkdir -p /usr/local/lib/docker/cli-plugins
curl -SL "https://github.com/docker/compose/releases/download/${DOCKER_COMPOSE_VERSION}/docker-compose-linux-x86_64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose

# Install AWS CLI (already on AL2023) and jq
dnf install -y jq

# Add ec2-user to docker group
usermod -aG docker ec2-user

# Create app directory
mkdir -p /opt/hermione
chown ec2-user:ec2-user /opt/hermione
```

### 2. Caddy Reverse Proxy

Caddy é escolhido em vez de Nginx por:
- Obtenção automática de certificados Let's Encrypt sem configuração adicional
- Renovação automática transparente
- Configuração mínima (Caddyfile de poucas linhas)
- Redirect HTTP→HTTPS automático

**Caddyfile:**

```
{$DOMAIN_NAME} {
    reverse_proxy backend:8000
}
```

Se um domínio não estiver disponível, usa-se o IP com certificado auto-assinado para testes iniciais:

```
:443 {
    tls internal
    reverse_proxy backend:8000
}
```

### 3. Production Docker Compose

```yaml
# docker-compose.prod.yml
services:
  caddy:
    image: caddy:2-alpine
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile
      - caddy_data:/data
      - caddy_config:/config
    depends_on:
      backend:
        condition: service_healthy
    restart: unless-stopped

  backend:
    build: ./backend
    expose:
      - "8000"
    env_file:
      - .env.prod
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      mosquitto:
        condition: service_healthy
    healthcheck:
      test: ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://localhost:8000/health')\""]
      interval: 30s
      timeout: 10s
      retries: 5
      start_period: 20s
    restart: unless-stopped

  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: hermione
      POSTGRES_USER: ${DB_USER}
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${DB_USER} -d hermione"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 10s
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    command: redis-server --requirepass ${REDIS_PASSWORD}
    volumes:
      - redis_data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "-a", "${REDIS_PASSWORD}", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 5s
    restart: unless-stopped

  mosquitto:
    image: eclipse-mosquitto:2
    ports:
      - "1883:1883"
    volumes:
      - ./mosquitto/config:/mosquitto/config
      - mosquitto_data:/mosquitto/data
    healthcheck:
      test: ["CMD-SHELL", "mosquitto_sub -t '$$SYS/broker/uptime' -C 1 -W 3"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 5s
    restart: unless-stopped

volumes:
  postgres_data:
  redis_data:
  mosquitto_data:
  caddy_data:
  caddy_config:
```

**Diferenças da versão local:**
- Sem volumes de código-fonte (`../backend:/app` removido)
- Sem `--reload` no uvicorn (usa CMD padrão do Dockerfile)
- Backend usa `expose` em vez de `ports` (acesso apenas via Caddy)
- Caddy adicionado como reverse proxy na frente
- Redis com senha obrigatória
- PostgreSQL com credenciais do Parameter Store
- Portas 5432 e 6379 não expostas externamente

### 4. Networking

```
┌─────────────────────────────────────────┐
│            VPC (default)                 │
│                                          │
│  ┌────────────────────────────────────┐  │
│  │      Subnet (pública)              │  │
│  │                                    │  │
│  │  ┌──────────────────────────────┐  │  │
│  │  │   Security Group (Backend)   │  │  │
│  │  │                              │  │  │
│  │  │  Inbound:                    │  │  │
│  │  │   443/tcp  ← 0.0.0.0/0      │  │  │
│  │  │   80/tcp   ← 0.0.0.0/0      │  │  │
│  │  │   22/tcp   ← ADMIN_IP/32    │  │  │
│  │  │   1883/tcp ← 0.0.0.0/0      │  │  │
│  │  │                              │  │  │
│  │  │  Outbound:                   │  │  │
│  │  │   All traffic ← 0.0.0.0/0   │  │  │
│  │  └──────────────────────────────┘  │  │
│  │                                    │  │
│  │  ┌──────────────────────────────┐  │  │
│  │  │   EC2 + Elastic IP           │  │  │
│  │  └──────────────────────────────┘  │  │
│  └────────────────────────────────────┘  │
└─────────────────────────────────────────┘
```

A VPC default da AWS é utilizada para simplificar. A instância fica em uma subnet pública com Internet Gateway já configurado. A Lambda acessa o backend via internet pública (sem VPC attachment na Lambda), o que simplifica significativamente a configuração.

### 5. AWS Systems Manager Parameter Store

**Estrutura de parâmetros:**

| Caminho | Tipo | Descrição |
|---------|------|-----------|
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

**Script de recuperação de secrets (fetch-secrets.sh):**

```bash
#!/bin/bash
set -e

PARAM_PREFIX="/hermione/prod"
ENV_FILE="/opt/hermione/.env.prod"

# Fetch all parameters under prefix
params=$(aws ssm get-parameters-by-path \
  --path "$PARAM_PREFIX" \
  --with-decryption \
  --query "Parameters[*].{Name:Name,Value:Value}" \
  --output json)

# Validate required parameters
REQUIRED_PARAMS=("openai-api-key" "jwt-secret" "db-user" "db-password" "redis-password")

for param in "${REQUIRED_PARAMS[@]}"; do
  value=$(echo "$params" | jq -r ".[] | select(.Name == \"${PARAM_PREFIX}/${param}\") | .Value")
  if [ -z "$value" ] || [ "$value" == "null" ]; then
    echo "ERROR: Required parameter ${PARAM_PREFIX}/${param} not found in Parameter Store"
    exit 1
  fi
done

# Generate .env.prod file
echo "# Auto-generated from AWS Parameter Store - $(date -Iseconds)" > "$ENV_FILE"
echo "$params" | jq -r '.[] | .Name + "=" + .Value' | while read -r line; do
  # Convert /hermione/prod/param-name to PARAM_NAME=value
  param_name=$(echo "$line" | cut -d= -f1 | sed "s|${PARAM_PREFIX}/||" | tr '-' '_' | tr '[:lower:]' '[:upper:]')
  param_value=$(echo "$line" | cut -d= -f2-)
  echo "${param_name}=${param_value}" >> "$ENV_FILE"
done

# Add computed values
ELASTIC_IP=$(curl -s http://169.254.169.254/latest/meta-data/public-ipv4)
echo "DATABASE_URL=postgresql+asyncpg://\${DB_USER}:\${DB_PASSWORD}@postgres:5432/hermione" >> "$ENV_FILE"
echo "REDIS_URL=redis://:\${REDIS_PASSWORD}@redis:6379" >> "$ENV_FILE"
echo "MQTT_BROKER_HOST=mosquitto" >> "$ENV_FILE"
echo "MQTT_BROKER_PORT=1883" >> "$ENV_FILE"
echo "CORS_ORIGINS=[\"https://${ELASTIC_IP}\",\"https://hermione.example.com\"]" >> "$ENV_FILE"
echo "DEBUG=false" >> "$ENV_FILE"

chmod 600 "$ENV_FILE"
echo "Environment file generated successfully at ${ENV_FILE}"
```

### 6. Lambda Alexa Update

O deploy da Lambda segue este fluxo:

```
alexa-skill/
├── index.js         ─┐
├── package.json      │──▶ npm install ──▶ ZIP ──▶ aws lambda update-function-code
└── node_modules/    ─┘
```

**Configuração da Lambda após update:**

```bash
# Atualizar variável de ambiente
aws lambda update-function-configuration \
  --function-name hermione-alexa-skill \
  --environment "Variables={HERMIONE_API_URL=https://${ELASTIC_IP}/api/v1}" \
  --timeout 10
```

O timeout da Lambda é configurado para 10 segundos (margin sobre o timeout HTTP de 8s do axios no código).

### 7. IAM Roles

**EC2 Instance Profile (hermione-ec2-role):**

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ssm:GetParameter",
        "ssm:GetParametersByPath"
      ],
      "Resource": "arn:aws:ssm:*:*:parameter/hermione/prod/*"
    }
  ]
}
```

**Lambda Role (hermione-lambda-role):**

Mantém a trust policy existente (`infra/trust-policy.json`) com permissões básicas de execução (logs). Não precisa de VPC attachment pois acessa o backend via internet pública.

### 8. Deploy Script - Fluxo

```
┌─────────────────────────────────────────────────────────────┐
│                   deploy.sh - Fluxo                          │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  1. Verificar pré-requisitos                                │
│     ├── AWS CLI instalado e configurado                     │
│     ├── Docker instalado localmente                         │
│     ├── Credenciais AWS válidas (sts get-caller-identity)   │
│     └── Variáveis obrigatórias definidas (ADMIN_IP, etc.)   │
│                                                              │
│  2. Criar/verificar Security Group                           │
│     ├── Verificar se SG existe (describe-security-groups)   │
│     ├── Criar se não existir                                │
│     └── Verificar/adicionar regras de ingresso              │
│                                                              │
│  3. Criar/verificar IAM Role + Instance Profile             │
│     ├── Verificar se role existe                            │
│     ├── Criar role + policy se não existir                  │
│     └── Criar instance profile se necessário                │
│                                                              │
│  4. Criar/verificar Key Pair                                 │
│     ├── Verificar se key pair existe                        │
│     ├── Criar e salvar .pem se não existir                  │
│     └── Setar permissões 400 no .pem                        │
│                                                              │
│  5. Provisionar EC2                                          │
│     ├── Verificar se instância tagged existe                │
│     ├── Criar instância com user-data se não existir        │
│     └── Aguardar status "running"                           │
│                                                              │
│  6. Alocar/associar Elastic IP                               │
│     ├── Verificar se EIP tagged existe                      │
│     ├── Alocar se não existir                               │
│     └── Associar à instância                                │
│                                                              │
│  7. Configurar Parameter Store                               │
│     ├── Verificar cada parâmetro                            │
│     ├── Criar/atualizar parâmetros faltantes                │
│     └── Solicitar valores via prompt se não fornecidos      │
│                                                              │
│  8. Copiar arquivos para EC2                                 │
│     ├── SCP docker-compose.prod.yml                         │
│     ├── SCP Caddyfile                                       │
│     ├── SCP fetch-secrets.sh                                │
│     ├── SCP backend/ (código fonte)                         │
│     └── SCP mosquitto/config                                │
│                                                              │
│  9. Executar deploy no EC2                                   │
│     ├── SSH: executar fetch-secrets.sh                       │
│     ├── SSH: docker compose build                           │
│     ├── SSH: docker compose up -d                           │
│     └── SSH: aguardar health checks passarem                │
│                                                              │
│  10. Atualizar Lambda                                        │
│     ├── cd alexa-skill && npm install --production          │
│     ├── Criar ZIP (index.js + node_modules)                 │
│     ├── aws lambda update-function-code                     │
│     └── aws lambda update-function-configuration            │
│                                                              │
│  11. Validação final                                         │
│     ├── curl https://${ELASTIC_IP}/health                   │
│     └── Exibir resumo (IP, URL, status, Lambda ARN)         │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

### 9. Interfaces

#### Deploy Script CLI Interface

```bash
# Uso básico
./deploy.sh

# Com variáveis
ADMIN_IP=203.0.113.50 ./deploy.sh

# Apenas atualizar código (skip infra)
./deploy.sh --update-only

# Apenas atualizar Lambda
./deploy.sh --lambda-only
```

**Variáveis de configuração do script:**

```bash
# deploy.sh - Configuração
AWS_REGION="${AWS_REGION:-us-east-1}"
INSTANCE_TYPE="t3.medium"
KEY_NAME="hermione-prod-key"
SG_NAME="hermione-backend-sg"
INSTANCE_TAG="hermione-prod"
EIP_TAG="hermione-prod-eip"
LAMBDA_FUNCTION_NAME="hermione-alexa-skill"
PARAM_PREFIX="/hermione/prod"
ADMIN_IP="${ADMIN_IP:-}"  # Required - developer's IP for SSH
DOMAIN_NAME="${DOMAIN_NAME:-}"  # Optional - for proper SSL cert
```

#### Fetch Secrets Interface

```bash
# Input: AWS Parameter Store parameters under /hermione/prod/
# Output: /opt/hermione/.env.prod file with KEY=VALUE pairs

# Parameter name mapping:
#   /hermione/prod/openai-api-key    → OPENAI_API_KEY=<value>
#   /hermione/prod/jwt-secret        → JWT_SECRET=<value>
#   /hermione/prod/db-password       → DB_PASSWORD=<value>
```

#### Health Check Endpoint

O backend expõe `/health` que retorna status de todos os serviços:

```json
{
  "status": "healthy",
  "services": {
    "database": "connected",
    "redis": "connected",
    "mqtt": "connected"
  }
}
```

## Data Models

### Tagging Strategy

Todos os recursos AWS são tagueados para identificação idempotente:

```json
{
  "Tags": [
    {"Key": "Project", "Value": "hermione"},
    {"Key": "Environment", "Value": "prod"},
    {"Key": "ManagedBy", "Value": "deploy-script"}
  ]
}
```

### Estrutura de Diretórios no EC2

```
/opt/hermione/
├── docker-compose.prod.yml
├── Caddyfile
├── fetch-secrets.sh
├── .env.prod                  # Gerado pelo fetch-secrets.sh
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
└── mosquitto/
    └── config/
        └── mosquitto.conf
```

## Error Handling

### Deploy Script

O script utiliza `set -e` para parar na primeira falha. Cada etapa é envolvida em uma função com tratamento específico:

```bash
step_create_security_group() {
  echo "==> [2/11] Criando Security Group..."
  
  # Verificar se já existe
  SG_ID=$(aws ec2 describe-security-groups \
    --filters "Name=group-name,Values=${SG_NAME}" \
    --query "SecurityGroups[0].GroupId" \
    --output text 2>/dev/null)
  
  if [ "$SG_ID" != "None" ] && [ -n "$SG_ID" ]; then
    echo "    Security Group já existe: ${SG_ID}"
    return 0
  fi
  
  # Criar
  SG_ID=$(aws ec2 create-security-group \
    --group-name "${SG_NAME}" \
    --description "Hermione Backend Security Group" \
    --output text --query "GroupId") || {
    echo "ERROR: Falha ao criar Security Group."
    echo "AÇÃO: Verifique permissões IAM (ec2:CreateSecurityGroup)"
    exit 1
  }
  
  echo "    Security Group criado: ${SG_ID}"
}
```

### Falha na Recuperação de Secrets

Se uma variável obrigatória não estiver no Parameter Store, o script `fetch-secrets.sh` retorna exit code 1 e o docker-compose não é iniciado:

```bash
# No startup script do EC2
if ! /opt/hermione/fetch-secrets.sh; then
  echo "CRITICAL: Falha ao carregar secrets. Containers NÃO iniciados."
  echo "Verifique: aws ssm get-parameters-by-path --path /hermione/prod"
  exit 1
fi
```

### Lambda Timeout

O código da Lambda já possui tratamento de erro para timeout (catch no axios). O deploy configura:
- Lambda timeout: 10s (margem sobre os 8s do axios)
- Axios timeout: 8000ms (configurado no index.js)

## Considerações de Segurança

1. **SSH restrito**: Porta 22 aberta apenas para o IP do administrador
2. **Secrets encriptados**: Parameter Store com tipo SecureString usa KMS default
3. **Portas internas**: PostgreSQL (5432) e Redis (6379) não expostos externamente
4. **Redis com senha**: Obrigatório em produção
5. **HTTPS obrigatório**: Caddy redireciona HTTP para HTTPS automaticamente
6. **IAM least privilege**: EC2 role com acesso apenas a SSM read no path específico
7. **Key pair local**: Arquivo .pem com permissões 400

## Testing Strategy

A estratégia de testes para o deploy AWS combina testes de propriedade (para lógica pura do script) com testes de integração (para verificação de infraestrutura real):

- **Property-based tests**: Validam a lógica de geração de arquivos (docker-compose, .env), parsing de parâmetros SSM, validação de pré-requisitos, e idempotência do script. São executados localmente com mocks dos serviços AWS.
- **Integration tests**: Verificam a infraestrutura provisionada (instância EC2 rodando, security groups corretos, Lambda atualizada, health check passando). Executados após deploy real.
- **Smoke tests**: Verificações simples pós-deploy (SSH acessível, Docker rodando, serviços saudáveis, HTTPS respondendo).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Production compose file excludes development artifacts

*For any* generated production docker-compose file, the file content SHALL NOT contain source code volume mounts (paths matching `../` or host-to-container code mounts) and SHALL NOT contain the `--reload` flag in any service command.

**Validates: Requirements 3.1**

### Property 2: All services have restart policy

*For any* service defined in the production docker-compose file, that service SHALL have a `restart` policy set to `"unless-stopped"`.

**Validates: Requirements 3.3**

### Property 3: SSM parameter conversion produces correct environment variables

*For any* set of AWS SSM parameters stored under the `/hermione/prod/` prefix, the fetch-secrets function SHALL produce a `.env.prod` file where each parameter name is converted from `/hermione/prod/param-name` to `PARAM_NAME=<value>` format, with hyphens replaced by underscores and the name uppercased.

**Validates: Requirements 4.2, 4.4**

### Property 4: Missing required variable halts startup

*For any* subset of required environment variables (OPENAI_API_KEY, JWT_SECRET, DB_USER, DB_PASSWORD, REDIS_PASSWORD) where at least one variable is absent from Parameter Store, the fetch-secrets script SHALL exit with a non-zero code and output an error message identifying the missing parameter by name.

**Validates: Requirements 4.5**

### Property 5: Lambda ZIP contains required files

*For any* valid alexa-skill directory containing `index.js` and a `node_modules/` directory with installed dependencies, the packaging step SHALL produce a ZIP file that contains `index.js` at the root level and all files from `node_modules/`.

**Validates: Requirements 6.1**

### Property 6: Deploy script idempotency

*For any* initial state of AWS resources (no resources exist, partial resources exist, or all resources already exist), running the deploy script SHALL converge to the same desired final state without errors and without recreating resources that already match the desired configuration.

**Validates: Requirements 8.2, 8.3**

### Property 7: Error reporting identifies failed step

*For any* error encountered during any of the deploy steps (1 through 11), the script output SHALL contain the step number or name where the failure occurred and at least one recommended action for resolution.

**Validates: Requirements 8.4**

### Property 8: Deploy summary contains all required fields

*For any* successful execution of the deploy script, the final summary output SHALL contain: the Elastic IP address, the full HTTPS API URL, the status of each running service, and the ARN of the updated Lambda function.

**Validates: Requirements 8.5**

### Property 9: Prerequisite validation detects missing dependencies

*For any* combination of missing prerequisites (AWS CLI not installed, Docker not installed, AWS credentials expired or invalid), the prerequisite check function SHALL identify and report each missing item before any provisioning begins, and SHALL NOT proceed with deployment.

**Validates: Requirements 8.6**
