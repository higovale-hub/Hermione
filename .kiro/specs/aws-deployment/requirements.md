# Documento de Requisitos - Deploy AWS Hermione

## Introdução

Este documento define os requisitos para o deploy do projeto Hermione na AWS. O escopo inclui o provisionamento de uma instância EC2 executando Docker Compose com todos os serviços (FastAPI, PostgreSQL, Redis, Mosquitto), a atualização da função Lambda existente para a Alexa Skill, configuração de rede para comunicação Lambda-EC2, e gestão de segurança e secrets.

## Glossário

- **Script_de_Deploy**: Script de automação shell que provisiona e configura todos os recursos AWS necessários para o deploy
- **Instância_EC2**: Máquina virtual AWS EC2 que executa o Docker Compose com os serviços backend do Hermione
- **Security_Group_Backend**: Grupo de segurança AWS que controla o acesso de rede à instância EC2
- **Elastic_IP**: Endereço IP estático associado à instância EC2 para endpoint estável
- **Lambda_Alexa**: Função AWS Lambda em Node.js que processa intents da Alexa Skill e encaminha para o backend
- **Parameter_Store**: AWS Systems Manager Parameter Store utilizado para armazenar variáveis de ambiente e secrets
- **Certificado_SSL**: Certificado TLS/SSL que garante HTTPS para o endpoint da API backend
- **Docker_Compose_Produção**: Configuração docker-compose adaptada para ambiente de produção (sem volumes de desenvolvimento, sem --reload)

## Requisitos

### Requisito 1: Provisionamento da Instância EC2

**User Story:** Como desenvolvedor, quero provisionar uma instância EC2 com Docker instalado, para que os serviços do Hermione possam ser executados em produção.

#### Critérios de Aceitação

1. WHEN o Script_de_Deploy é executado, THE Script_de_Deploy SHALL criar uma instância EC2 com Amazon Linux 2023 ou Ubuntu 22.04 com suporte a Docker e Docker Compose.
2. WHEN a Instância_EC2 é criada, THE Script_de_Deploy SHALL instalar Docker Engine e Docker Compose na instância via user-data ou provisionamento remoto.
3. WHEN a Instância_EC2 está provisionada, THE Script_de_Deploy SHALL associar um Elastic_IP à instância para garantir endpoint estável.
4. WHEN a Instância_EC2 é criada, THE Script_de_Deploy SHALL criar e associar um par de chaves SSH para acesso administrativo.
5. THE Instância_EC2 SHALL utilizar um tipo de instância com mínimo de 2 vCPU e 4GB de RAM para suportar todos os containers.

### Requisito 2: Configuração de Security Groups

**User Story:** Como desenvolvedor, quero configurar Security Groups adequados, para que o acesso à instância seja controlado e seguro.

#### Critérios de Aceitação

1. WHEN a Instância_EC2 é provisionada, THE Script_de_Deploy SHALL criar um Security_Group_Backend com regra de entrada na porta 8000 (TCP) para tráfego HTTPS da API.
2. WHEN a Instância_EC2 é provisionada, THE Script_de_Deploy SHALL criar uma regra de entrada na porta 1883 (TCP) para tráfego MQTT no Security_Group_Backend.
3. WHEN a Instância_EC2 é provisionada, THE Script_de_Deploy SHALL criar uma regra de entrada na porta 22 (TCP) restrita ao IP do administrador no Security_Group_Backend.
4. WHEN a Instância_EC2 é provisionada, THE Script_de_Deploy SHALL criar uma regra de entrada na porta 443 (TCP) para tráfego HTTPS público no Security_Group_Backend.
5. THE Security_Group_Backend SHALL negar todo tráfego de entrada que não corresponda às regras explicitamente definidas.

### Requisito 3: Docker Compose em Produção

**User Story:** Como desenvolvedor, quero executar os serviços via Docker Compose com configurações de produção, para que o ambiente seja estável e performático.

#### Critérios de Aceitação

1. WHEN o deploy é realizado na Instância_EC2, THE Script_de_Deploy SHALL criar um arquivo Docker_Compose_Produção sem volumes de código-fonte montados e sem flag --reload no uvicorn.
2. WHEN o Docker_Compose_Produção é executado, THE Instância_EC2 SHALL iniciar os serviços backend (FastAPI), postgres (PostgreSQL 16), redis (Redis 7) e mosquitto (Mosquitto 2).
3. WHEN o Docker_Compose_Produção inicia, THE Instância_EC2 SHALL configurar restart policy "unless-stopped" para todos os containers.
4. WHEN o serviço postgres inicia, THE Instância_EC2 SHALL utilizar volume persistente para dados do PostgreSQL.
5. WHEN o Docker_Compose_Produção é executado, THE Instância_EC2 SHALL carregar variáveis de ambiente a partir do Parameter_Store antes de iniciar os containers.
6. IF o healthcheck de qualquer serviço falhar após 5 tentativas, THEN THE Instância_EC2 SHALL reiniciar o container com falha automaticamente.

### Requisito 4: Gestão de Secrets e Variáveis de Ambiente

**User Story:** Como desenvolvedor, quero armazenar secrets e variáveis de ambiente de forma segura na AWS, para que credenciais sensíveis não fiquem em texto plano no código.

#### Critérios de Aceitação

1. WHEN o Script_de_Deploy é executado, THE Script_de_Deploy SHALL armazenar as chaves OPENAI_API_KEY, ELEVENLABS_API_KEY, JWT_SECRET e credenciais do PostgreSQL no Parameter_Store como SecureString.
2. WHEN o Docker_Compose_Produção inicia na Instância_EC2, THE Instância_EC2 SHALL recuperar os secrets do Parameter_Store e injetá-los como variáveis de ambiente nos containers.
3. THE Script_de_Deploy SHALL criar uma IAM Role para a Instância_EC2 com permissão de leitura no Parameter_Store (ssm:GetParameter, ssm:GetParametersByPath).
4. THE Parameter_Store SHALL organizar os parâmetros sob o prefixo "/hermione/prod/" para isolamento por ambiente.
5. IF uma variável obrigatória não estiver disponível no Parameter_Store, THEN THE Instância_EC2 SHALL interromper o processo de inicialização dos containers e registrar o erro em log.

### Requisito 5: Certificado SSL/HTTPS

**User Story:** Como desenvolvedor, quero que o endpoint da API backend utilize HTTPS, para que a comunicação entre clientes e servidor seja criptografada.

#### Critérios de Aceitação

1. WHEN a Instância_EC2 é provisionada, THE Script_de_Deploy SHALL configurar um reverse proxy (Nginx ou Caddy) com terminação SSL na porta 443.
2. WHEN o Certificado_SSL é configurado, THE Instância_EC2 SHALL obter certificado TLS via Let's Encrypt utilizando o Elastic_IP ou domínio associado.
3. WHEN um request HTTP chega na porta 80, THE Instância_EC2 SHALL redirecionar para HTTPS na porta 443.
4. WHEN o Certificado_SSL está próximo da expiração (30 dias), THE Instância_EC2 SHALL renovar o certificado automaticamente.
5. WHEN a Lambda_Alexa envia um request à API, THE Instância_EC2 SHALL aceitar a conexão HTTPS e validar o certificado TLS.

### Requisito 6: Atualização da Função Lambda Alexa

**User Story:** Como desenvolvedor, quero atualizar a Lambda da Alexa Skill para apontar para o backend EC2, para que comandos de voz sejam processados pelo servidor de produção.

#### Critérios de Aceitação

1. WHEN o Script_de_Deploy é executado, THE Script_de_Deploy SHALL empacotar o código da alexa-skill (index.js e node_modules) em arquivo ZIP e fazer upload para a Lambda_Alexa.
2. WHEN a Lambda_Alexa é atualizada, THE Script_de_Deploy SHALL configurar a variável de ambiente HERMIONE_API_URL com o endpoint HTTPS do Elastic_IP ou domínio da Instância_EC2.
3. WHEN a Lambda_Alexa é atualizada, THE Script_de_Deploy SHALL verificar que a IAM Role da Lambda possui permissão para invocar endpoints HTTPS externos (acesso de rede via VPC ou internet pública).
4. WHEN a Lambda_Alexa recebe um intent da Alexa, THE Lambda_Alexa SHALL encaminhar o request ao endpoint HTTPS do backend com timeout de 8 segundos.
5. IF a Lambda_Alexa não conseguir conectar ao backend dentro de 8 segundos, THEN THE Lambda_Alexa SHALL retornar mensagem de erro amigável ao usuário via Alexa.

### Requisito 7: Conectividade Lambda-EC2

**User Story:** Como desenvolvedor, quero que a Lambda consiga acessar o backend no EC2, para que a integração Alexa-Hermione funcione em produção.

#### Critérios de Aceitação

1. WHEN a Lambda_Alexa envia request HTTP ao backend, THE Security_Group_Backend SHALL permitir tráfego de entrada na porta 443 originado da Lambda_Alexa.
2. WHEN a conectividade é configurada, THE Script_de_Deploy SHALL validar a comunicação executando um health check do endpoint HTTPS a partir de um teste local.
3. THE Lambda_Alexa SHALL acessar o backend via internet pública utilizando o Elastic_IP com HTTPS.
4. WHEN o Script_de_Deploy configura a rede, THE Script_de_Deploy SHALL garantir que o Security_Group_Backend permite tráfego HTTPS (porta 443) de qualquer origem (0.0.0.0/0) para que a Lambda possa se conectar.

### Requisito 8: Script de Deploy Automatizado

**User Story:** Como desenvolvedor, quero um script de deploy automatizado, para que o provisionamento e atualização do ambiente sejam reprodutíveis e consistentes.

#### Critérios de Aceitação

1. THE Script_de_Deploy SHALL ser implementado como script shell (bash) executável a partir da máquina local do desenvolvedor com AWS CLI configurado.
2. WHEN o Script_de_Deploy é executado pela primeira vez, THE Script_de_Deploy SHALL provisionar todos os recursos AWS (EC2, Security Group, Elastic IP, Parameter Store, Lambda) de forma idempotente.
3. WHEN o Script_de_Deploy é executado novamente, THE Script_de_Deploy SHALL atualizar apenas os recursos que mudaram sem recriar a infraestrutura existente.
4. WHEN o Script_de_Deploy encontra um erro em qualquer etapa, THE Script_de_Deploy SHALL exibir mensagem de erro clara indicando a etapa que falhou e as ações recomendadas.
5. THE Script_de_Deploy SHALL exibir no final da execução um resumo com: Elastic IP, URL da API HTTPS, status dos serviços e ARN da Lambda atualizada.
6. WHEN o Script_de_Deploy é executado, THE Script_de_Deploy SHALL verificar pré-requisitos (AWS CLI configurado, Docker instalado localmente, credenciais AWS válidas) antes de iniciar o provisionamento.
