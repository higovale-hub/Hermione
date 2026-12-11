# Implementation Plan: AWS Deployment

## Overview

Plano de implementação para o deploy do Hermione na AWS. Inclui criação do docker-compose de produção, Caddyfile, scripts de secrets e deploy, atualização da Lambda, e documentação. Linguagem: Bash/Shell + YAML/Caddyfile configs.

## Tasks

- [x] 1. Criar arquivos de configuração de produção
  - [x] 1.1 Criar docker-compose.prod.yml
    - Criar arquivo `infra/docker-compose.prod.yml` com serviços: caddy, backend, postgres, redis, mosquitto
    - Incluir healthchecks para todos os serviços, volumes persistentes, restart policy "unless-stopped"
    - Backend usa `expose: 8000` (sem ports externas), sem volume de código-fonte, sem `--reload`
    - Caddy expõe portas 80 e 443, com depends_on backend (condition: service_healthy)
    - PostgreSQL e Redis não expõem portas externamente
    - Redis com `--requirepass ${REDIS_PASSWORD}`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

  - [x] 1.2 Criar Caddyfile para reverse proxy
    - Criar arquivo `infra/Caddyfile` com configuração para reverse proxy do backend
    - Suportar variável `DOMAIN_NAME` para certificado Let's Encrypt
    - Incluir fallback com `tls internal` para uso com IP (sem domínio)
    - Redirect automático HTTP→HTTPS
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [x] 1.3 Criar configuração Mosquitto para produção
    - Criar arquivo `infra/mosquitto/config/mosquitto.prod.conf` com autenticação habilitada
    - Configurar listener na porta 1883
    - Desabilitar acesso anônimo (`allow_anonymous false`)
    - _Requirements: 3.2_

- [x] 2. Implementar script de recuperação de secrets
  - [x] 2.1 Criar fetch-secrets.sh
    - Criar arquivo `infra/fetch-secrets.sh` com shebang bash e `set -e`
    - Implementar recuperação de parâmetros do SSM Parameter Store sob prefixo `/hermione/prod/`
    - Converter nomes de parâmetro para formato ENV: `/hermione/prod/param-name` → `PARAM_NAME=value`
    - Validar parâmetros obrigatórios: OPENAI_API_KEY, JWT_SECRET, DB_USER, DB_PASSWORD, REDIS_PASSWORD
    - Sair com código 1 e mensagem de erro identificando o parâmetro ausente se algum obrigatório faltar
    - Gerar `.env.prod` com permissões 600, incluindo valores computados (DATABASE_URL, REDIS_URL, MQTT vars)
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [x] 2.2 Escrever testes de propriedade para conversão de parâmetros SSM
    - **Property 3: SSM parameter conversion produces correct environment variables**
    - **Validates: Requirements 4.2, 4.4**

  - [x] 2.3 Escrever testes de propriedade para validação de parâmetros obrigatórios
    - **Property 4: Missing required variable halts startup**
    - **Validates: Requirements 4.5**

- [x] 3. Checkpoint - Verificar configurações base
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Implementar deploy.sh - Verificação de pré-requisitos e infraestrutura
  - [x] 4.1 Criar deploy.sh com header, variáveis e verificação de pré-requisitos (Step 1)
    - Criar arquivo `infra/deploy.sh` com shebang bash, `set -e`, e cores para output
    - Definir variáveis de configuração: AWS_REGION, INSTANCE_TYPE, KEY_NAME, SG_NAME, INSTANCE_TAG, EIP_TAG, LAMBDA_FUNCTION_NAME, PARAM_PREFIX
    - Aceitar parâmetros CLI: `--update-only`, `--lambda-only`
    - Implementar função `step_check_prerequisites()`: verificar AWS CLI, Docker, credenciais válidas (sts get-caller-identity), variável ADMIN_IP definida
    - Exibir erro claro com ação recomendada se algum pré-requisito falhar
    - _Requirements: 8.1, 8.6_

  - [x] 4.2 Implementar criação de Security Group (Step 2)
    - Adicionar função `step_create_security_group()` no deploy.sh
    - Verificar se SG com nome `hermione-backend-sg` já existe (idempotência)
    - Criar SG se não existir, com regras: 443/tcp de 0.0.0.0/0, 80/tcp de 0.0.0.0/0, 22/tcp de ADMIN_IP/32, 1883/tcp de 0.0.0.0/0
    - Adicionar tags Project=hermione, Environment=prod, ManagedBy=deploy-script
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 8.2, 8.3_

  - [x] 4.3 Implementar criação de IAM Role e Instance Profile (Step 3)
    - Adicionar função `step_create_iam_role()` no deploy.sh
    - Verificar se role `hermione-ec2-role` já existe
    - Criar role com trust policy para ec2.amazonaws.com
    - Anexar inline policy com permissão ssm:GetParameter e ssm:GetParametersByPath em `arn:aws:ssm:*:*:parameter/hermione/prod/*`
    - Criar instance profile e associar role
    - _Requirements: 4.3, 8.2, 8.3_

  - [x] 4.4 Implementar criação de Key Pair (Step 4)
    - Adicionar função `step_create_key_pair()` no deploy.sh
    - Verificar se key pair `hermione-prod-key` já existe
    - Criar key pair e salvar .pem localmente se não existir
    - Configurar permissões 400 no arquivo .pem
    - _Requirements: 1.4, 8.2, 8.3_

  - [x] 4.5 Escrever testes de propriedade para verificação de pré-requisitos
    - **Property 9: Prerequisite validation detects missing dependencies**
    - **Validates: Requirements 8.6**

- [x] 5. Implementar deploy.sh - Provisionamento EC2 e Elastic IP
  - [x] 5.1 Implementar provisionamento EC2 (Step 5)
    - Adicionar função `step_provision_ec2()` no deploy.sh
    - Verificar se instância com tag Name=hermione-prod já existe e está running
    - Criar instância t3.medium com AMI Amazon Linux 2023 (buscar AMI mais recente), 30GB gp3, user-data para instalar Docker
    - Associar security group e instance profile
    - Aguardar status "running" com `aws ec2 wait instance-running`
    - Adicionar tags de identificação
    - _Requirements: 1.1, 1.2, 1.5, 8.2, 8.3_

  - [x] 5.2 Implementar alocação de Elastic IP (Step 6)
    - Adicionar função `step_allocate_eip()` no deploy.sh
    - Verificar se EIP com tag hermione-prod-eip já existe
    - Alocar novo EIP se não existir
    - Associar EIP à instância EC2
    - Salvar IP em variável para uso posterior
    - _Requirements: 1.3, 8.2, 8.3_

  - [x] 5.3 Implementar configuração do Parameter Store (Step 7)
    - Adicionar função `step_configure_parameters()` no deploy.sh
    - Verificar cada parâmetro obrigatório sob `/hermione/prod/`
    - Para parâmetros não existentes: solicitar valor via prompt interativo (`read -sp`)
    - Criar parâmetros com tipo SecureString para secrets, String para valores normais
    - _Requirements: 4.1, 4.4, 8.2_

- [x] 6. Implementar deploy.sh - Deploy remoto e Lambda
  - [x] 6.1 Implementar cópia de arquivos para EC2 (Step 8)
    - Adicionar função `step_copy_files()` no deploy.sh
    - Usar SCP para copiar: docker-compose.prod.yml, Caddyfile, fetch-secrets.sh, backend/, mosquitto/config
    - Destino: `/opt/hermione/` no EC2
    - Usar key pair criado na Step 4, aceitar host key automaticamente (`-o StrictHostKeyChecking=no`)
    - _Requirements: 3.1, 8.1_

  - [x] 6.2 Implementar execução de deploy no EC2 (Step 9)
    - Adicionar função `step_deploy_remote()` no deploy.sh
    - SSH para EC2: executar `fetch-secrets.sh`, `docker compose -f docker-compose.prod.yml build`, `docker compose up -d`
    - Aguardar health checks passarem (polling com timeout de 120s)
    - Exibir status de cada container
    - _Requirements: 3.2, 3.5, 3.6, 4.2_

  - [x] 6.3 Implementar atualização da Lambda (Step 10)
    - Adicionar função `step_update_lambda()` no deploy.sh
    - Navegar para `alexa-skill/`, executar `npm install --production`
    - Criar ZIP com index.js e node_modules/
    - Executar `aws lambda update-function-code` com o ZIP
    - Executar `aws lambda update-function-configuration` com HERMIONE_API_URL=https://${ELASTIC_IP}/api/v1 e timeout=10
    - Limpar ZIP temporário
    - _Requirements: 6.1, 6.2, 6.3, 6.4_

  - [x] 6.4 Implementar validação final e resumo (Step 11)
    - Adicionar função `step_validate()` no deploy.sh
    - Executar curl no endpoint `https://${ELASTIC_IP}/health` (com --insecure se self-signed)
    - Verificar resposta 200 com status "healthy"
    - Exibir resumo: Elastic IP, URL HTTPS da API, status dos serviços, ARN da Lambda
    - _Requirements: 7.2, 8.5_

  - [x] 6.5 Escrever testes de propriedade para idempotência do deploy
    - **Property 6: Deploy script idempotency**
    - **Validates: Requirements 8.2, 8.3**

  - [x] 6.6 Escrever testes de propriedade para relatório de erros
    - **Property 7: Error reporting identifies failed step**
    - **Validates: Requirements 8.4**

  - [x] 6.7 Escrever testes de propriedade para resumo de deploy
    - **Property 8: Deploy summary contains all required fields**
    - **Validates: Requirements 8.5**

- [x] 7. Checkpoint - Verificar script completo
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Testes e documentação
  - [x] 8.1 Escrever testes de propriedade para docker-compose de produção
    - **Property 1: Production compose file excludes development artifacts**
    - **Property 2: All services have restart policy**
    - **Validates: Requirements 3.1, 3.3**

  - [x] 8.2 Escrever testes de propriedade para Lambda ZIP
    - **Property 5: Lambda ZIP contains required files**
    - **Validates: Requirements 6.1**

  - [x] 8.3 Criar documentação de deploy (README)
    - Criar arquivo `infra/DEPLOY.md` com instruções completas
    - Incluir: pré-requisitos, configuração inicial do Parameter Store, execução do deploy, flags disponíveis (--update-only, --lambda-only)
    - Documentar troubleshooting para erros comuns
    - Listar todas as variáveis de configuração e seus valores padrão
    - _Requirements: 8.1, 8.4, 8.6_

- [x] 9. Integração final e wiring
  - [x] 9.1 Conectar deploy.sh com função main e orquestração dos 11 steps
    - Adicionar função `main()` no deploy.sh que orquestra todas as steps em sequência
    - Implementar lógica para `--update-only` (skip steps 1-6, executar 7-11)
    - Implementar lógica para `--lambda-only` (executar apenas step 10)
    - Exibir progresso com numeração clara: `[1/11]`, `[2/11]`, etc.
    - Garantir que erro em qualquer step exibe mensagem com número da step e ação recomendada
    - _Requirements: 8.1, 8.2, 8.3, 8.4_

  - [x] 9.2 Escrever testes de integração (smoke tests)
    - Criar script `infra/smoke-test.sh` que verifica: SSH acessível, Docker rodando, containers saudáveis, HTTPS respondendo, Lambda configurada
    - _Requirements: 7.2, 8.5_

- [x] 10. Final checkpoint - Verificar deploy completo
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marcadas com `*` são opcionais e podem ser puladas para MVP mais rápido
- Cada task referencia requisitos específicos para rastreabilidade
- Checkpoints garantem validação incremental
- Property tests validam propriedades universais de corretude
- O script deploy.sh é idempotente: pode ser executado múltiplas vezes sem efeitos colaterais
- Linguagem principal: Bash/Shell para scripts, YAML para docker-compose, Caddyfile syntax para Caddy
- Todos os scripts devem funcionar em Linux/macOS (máquina local do desenvolvedor)

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3"] },
    { "id": 1, "tasks": ["2.1"] },
    { "id": 2, "tasks": ["2.2", "2.3", "4.1"] },
    { "id": 3, "tasks": ["4.2", "4.3", "4.4"] },
    { "id": 4, "tasks": ["4.5", "5.1"] },
    { "id": 5, "tasks": ["5.2", "5.3"] },
    { "id": 6, "tasks": ["6.1", "6.3"] },
    { "id": 7, "tasks": ["6.2", "6.4"] },
    { "id": 8, "tasks": ["6.5", "6.6", "6.7", "9.1"] },
    { "id": 9, "tasks": ["8.1", "8.2", "8.3", "9.2"] }
  ]
}
```
