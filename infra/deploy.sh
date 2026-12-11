#!/bin/bash
set -e

# Disable MSYS/MINGW64 path conversion (critical for AWS CLI with SSM paths like /hermione/prod/*)
export MSYS_NO_PATHCONV=1
export MSYS2_ARG_CONV_EXCL="*"

###############################################################################
# deploy.sh - Script de Deploy Automatizado do Hermione na AWS
#
# Uso:
#   ./deploy.sh                  # Deploy completo (infra + código + Lambda)
#   ./deploy.sh --update-only    # Apenas atualizar código (skip infra)
#   ./deploy.sh --lambda-only    # Apenas atualizar Lambda
#
# Variáveis de ambiente:
#   ADMIN_IP     - (Obrigatório) IP do administrador para acesso SSH
#   AWS_REGION   - (Opcional) Região AWS (default: us-east-1)
#   DOMAIN_NAME  - (Opcional) Domínio para certificado SSL
###############################################################################

# =============================================================================
# Cores para output
# =============================================================================
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# =============================================================================
# Variáveis de configuração
# =============================================================================
AWS_REGION="${AWS_REGION:-us-east-1}"
INSTANCE_TYPE="t3.micro"
KEY_NAME="hermione-prod-key"
SG_NAME="hermione-backend-sg"
INSTANCE_TAG="hermione-prod"
EIP_TAG="hermione-prod-eip"
LAMBDA_FUNCTION_NAME="hermione-alexa-skill"
PARAM_PREFIX="/hermione/prod"
ADMIN_IP="${ADMIN_IP:-}"
DOMAIN_NAME="${DOMAIN_NAME:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# =============================================================================
# Flags CLI
# =============================================================================
UPDATE_ONLY=false
LAMBDA_ONLY=false

# Parse argumentos CLI
while [[ $# -gt 0 ]]; do
  case $1 in
    --update-only)
      UPDATE_ONLY=true
      shift
      ;;
    --lambda-only)
      LAMBDA_ONLY=true
      shift
      ;;
    *)
      echo -e "${RED}ERROR: Argumento desconhecido: $1${NC}"
      echo "Uso: ./deploy.sh [--update-only] [--lambda-only]"
      exit 1
      ;;
  esac
done

# =============================================================================
# Funções auxiliares
# =============================================================================
info() {
  echo -e "${BLUE}[INFO]${NC} $1"
}

success() {
  echo -e "${GREEN}[OK]${NC} $1"
}

warn() {
  echo -e "${YELLOW}[WARN]${NC} $1"
}

error() {
  echo -e "${RED}[ERROR]${NC} $1"
}

# =============================================================================
# Step 1: Verificação de pré-requisitos
# =============================================================================
step_check_prerequisites() {
  echo -e "${BLUE}==> [1/11] Verificando pré-requisitos...${NC}"

  local has_error=false

  # Verificar AWS CLI
  if ! command -v aws &> /dev/null; then
    error "AWS CLI não encontrado."
    echo -e "    ${YELLOW}AÇÃO: Instale o AWS CLI: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html${NC}"
    has_error=true
  else
    success "AWS CLI encontrado: $(aws --version 2>&1 | head -1)"
  fi

  # Verificar Docker
  if ! command -v docker &> /dev/null; then
    error "Docker não encontrado."
    echo -e "    ${YELLOW}AÇÃO: Instale o Docker: https://docs.docker.com/get-docker/${NC}"
    has_error=true
  else
    success "Docker encontrado: $(docker --version)"
  fi

  # Verificar credenciais AWS válidas
  if command -v aws &> /dev/null; then
    if ! aws sts get-caller-identity &> /dev/null; then
      error "Credenciais AWS inválidas ou expiradas."
      echo -e "    ${YELLOW}AÇÃO: Execute 'aws configure' ou renove suas credenciais SSO com 'aws sso login'${NC}"
      has_error=true
    else
      local account_id
      account_id=$(aws sts get-caller-identity --query "Account" --output text)
      success "Credenciais AWS válidas (Account: ${account_id})"
    fi
  fi

  # Verificar variável ADMIN_IP
  if [ -z "$ADMIN_IP" ]; then
    error "Variável ADMIN_IP não definida."
    echo -e "    ${YELLOW}AÇÃO: Exporte seu IP público: export ADMIN_IP=\$(curl -s ifconfig.me)${NC}"
    echo -e "    ${YELLOW}       Ou execute: ADMIN_IP=<seu-ip> ./deploy.sh${NC}"
    has_error=true
  else
    success "ADMIN_IP definido: ${ADMIN_IP}"
  fi

  # Se algum pré-requisito falhou, abortar
  if [ "$has_error" = true ]; then
    echo ""
    error "Pré-requisitos não atendidos. Corrija os erros acima e execute novamente."
    exit 1
  fi

  echo ""
  success "Todos os pré-requisitos verificados com sucesso!"
  echo ""
}

# =============================================================================
# Step 2: Criar/verificar Security Group
# =============================================================================
step_create_security_group() {
  echo -e "${BLUE}==> [2/11] Criando Security Group...${NC}"

  # Verificar se já existe
  SG_ID=$(aws ec2 describe-security-groups \
    --filters "Name=group-name,Values=${SG_NAME}" \
    --query "SecurityGroups[0].GroupId" \
    --output text 2>/dev/null) || true

  if [ "$SG_ID" != "None" ] && [ -n "$SG_ID" ] && [ "$SG_ID" != "null" ]; then
    success "Security Group já existe: ${SG_ID}"
    return 0
  fi

  # Criar Security Group
  info "Criando Security Group '${SG_NAME}'..."
  SG_ID=$(aws ec2 create-security-group \
    --group-name "${SG_NAME}" \
    --description "Hermione Backend Security Group" \
    --output text --query "GroupId") || {
    error "Falha ao criar Security Group."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:CreateSecurityGroup)${NC}"
    exit 1
  }

  success "Security Group criado: ${SG_ID}"

  # Adicionar regras de ingresso
  info "Adicionando regras de ingresso..."

  # 443/tcp de 0.0.0.0/0 (HTTPS)
  aws ec2 authorize-security-group-ingress \
    --group-id "${SG_ID}" \
    --protocol tcp \
    --port 443 \
    --cidr "0.0.0.0/0" > /dev/null || {
    error "Falha ao adicionar regra HTTPS (443/tcp)."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:AuthorizeSecurityGroupIngress)${NC}"
    exit 1
  }
  success "Regra adicionada: 443/tcp de 0.0.0.0/0 (HTTPS)"

  # 80/tcp de 0.0.0.0/0 (HTTP redirect)
  aws ec2 authorize-security-group-ingress \
    --group-id "${SG_ID}" \
    --protocol tcp \
    --port 80 \
    --cidr "0.0.0.0/0" > /dev/null || {
    error "Falha ao adicionar regra HTTP (80/tcp)."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:AuthorizeSecurityGroupIngress)${NC}"
    exit 1
  }
  success "Regra adicionada: 80/tcp de 0.0.0.0/0 (HTTP redirect)"

  # 22/tcp de ADMIN_IP/32 (SSH restrito)
  aws ec2 authorize-security-group-ingress \
    --group-id "${SG_ID}" \
    --protocol tcp \
    --port 22 \
    --cidr "${ADMIN_IP}/32" > /dev/null || {
    error "Falha ao adicionar regra SSH (22/tcp)."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM e se ADMIN_IP (${ADMIN_IP}) é um IP válido${NC}"
    exit 1
  }
  success "Regra adicionada: 22/tcp de ${ADMIN_IP}/32 (SSH restrito)"

  # 1883/tcp de 0.0.0.0/0 (MQTT)
  aws ec2 authorize-security-group-ingress \
    --group-id "${SG_ID}" \
    --protocol tcp \
    --port 1883 \
    --cidr "0.0.0.0/0" > /dev/null || {
    error "Falha ao adicionar regra MQTT (1883/tcp)."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:AuthorizeSecurityGroupIngress)${NC}"
    exit 1
  }
  success "Regra adicionada: 1883/tcp de 0.0.0.0/0 (MQTT)"

  # Adicionar tags ao Security Group
  info "Adicionando tags ao Security Group..."
  aws ec2 create-tags \
    --resources "${SG_ID}" \
    --tags Key=Project,Value=hermione Key=Environment,Value=prod Key=ManagedBy,Value=deploy-script || {
    warn "Falha ao adicionar tags ao Security Group. Continuando..."
  }
  success "Tags adicionadas: Project=hermione, Environment=prod, ManagedBy=deploy-script"

  echo ""
  success "Security Group configurado com sucesso!"
  echo ""
}

# =============================================================================
# Step 3: Criar/verificar IAM Role + Instance Profile
# =============================================================================
step_create_iam_role() {
  echo -e "${BLUE}==> [3/11] Criando IAM Role e Instance Profile...${NC}"

  local ROLE_NAME="hermione-ec2-role"
  local PROFILE_NAME="hermione-ec2-profile"
  local POLICY_NAME="hermione-ssm-read-policy"

  # Verificar se role já existe
  if aws iam get-role --role-name "$ROLE_NAME" &> /dev/null; then
    success "IAM Role já existe: ${ROLE_NAME}"
  else
    info "Criando IAM Role: ${ROLE_NAME}"

    # Trust policy para EC2
    local TRUST_POLICY
    TRUST_POLICY=$(cat <<'EOF'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Service": "ec2.amazonaws.com"
      },
      "Action": "sts:AssumeRole"
    }
  ]
}
EOF
)

    aws iam create-role \
      --role-name "$ROLE_NAME" \
      --assume-role-policy-document "$TRUST_POLICY" \
      --description "IAM Role for Hermione EC2 instance - SSM Parameter Store access" \
      --tags Key=Project,Value=hermione Key=Environment,Value=prod Key=ManagedBy,Value=deploy-script \
      --output text > /dev/null || {
      error "Falha ao criar IAM Role."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (iam:CreateRole)${NC}"
      exit 1
    }

    success "IAM Role criada: ${ROLE_NAME}"
  fi

  # Anexar inline policy para SSM access
  info "Verificando inline policy: ${POLICY_NAME}"

  local SSM_POLICY
  SSM_POLICY=$(cat <<'EOF'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ssm:GetParameter",
        "ssm:GetParameters",
        "ssm:GetParametersByPath"
      ],
      "Resource": [
        "arn:aws:ssm:*:*:parameter/hermione/prod",
        "arn:aws:ssm:*:*:parameter/hermione/prod/*"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "kms:Decrypt"
      ],
      "Resource": "*",
      "Condition": {
        "StringEquals": {
          "kms:ViaService": "ssm.us-east-1.amazonaws.com"
        }
      }
    }
  ]
}
EOF
)

  aws iam put-role-policy \
    --role-name "$ROLE_NAME" \
    --policy-name "$POLICY_NAME" \
    --policy-document "$SSM_POLICY" || {
    error "Falha ao anexar inline policy."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (iam:PutRolePolicy)${NC}"
    exit 1
  }

  success "Inline policy configurada: ${POLICY_NAME}"

  # Criar instance profile se não existir
  if aws iam get-instance-profile --instance-profile-name "$PROFILE_NAME" &> /dev/null; then
    success "Instance Profile já existe: ${PROFILE_NAME}"
  else
    info "Criando Instance Profile: ${PROFILE_NAME}"

    aws iam create-instance-profile \
      --instance-profile-name "$PROFILE_NAME" \
      --tags Key=Project,Value=hermione Key=Environment,Value=prod Key=ManagedBy,Value=deploy-script \
      --output text > /dev/null || {
      error "Falha ao criar Instance Profile."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (iam:CreateInstanceProfile)${NC}"
      exit 1
    }

    success "Instance Profile criado: ${PROFILE_NAME}"
  fi

  # Associar role ao instance profile se não estiver associada
  local ATTACHED_ROLES
  ATTACHED_ROLES=$(aws iam get-instance-profile \
    --instance-profile-name "$PROFILE_NAME" \
    --query "InstanceProfile.Roles[?RoleName=='${ROLE_NAME}'].RoleName" \
    --output text 2>/dev/null)

  if [ -n "$ATTACHED_ROLES" ] && [ "$ATTACHED_ROLES" != "None" ]; then
    success "Role já associada ao Instance Profile"
  else
    info "Associando role ao Instance Profile..."

    aws iam add-role-to-instance-profile \
      --instance-profile-name "$PROFILE_NAME" \
      --role-name "$ROLE_NAME" || {
      error "Falha ao associar role ao Instance Profile."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (iam:AddRoleToInstanceProfile)${NC}"
      exit 1
    }

    success "Role associada ao Instance Profile"
  fi

  echo ""
  success "IAM Role e Instance Profile configurados com sucesso!"
  echo ""
}

# =============================================================================
# Step 4: Criar/verificar Key Pair
# =============================================================================
step_create_key_pair() {
  echo -e "${BLUE}==> [4/11] Criando Key Pair...${NC}"

  local key_file="$(cd "$(dirname "$0")" && pwd)/${KEY_NAME}.pem"

  # Verificar se key pair já existe na AWS
  local existing_key
  existing_key=$(aws ec2 describe-key-pairs \
    --key-names "${KEY_NAME}" \
    --query "KeyPairs[0].KeyName" \
    --output text 2>/dev/null) || existing_key=""

  if [ -n "$existing_key" ] && [ "$existing_key" != "None" ]; then
    # Key pair existe na AWS
    if [ -f "$key_file" ]; then
      success "Key Pair '${KEY_NAME}' já existe e arquivo .pem encontrado: ${key_file}"
      return 0
    else
      warn "Key Pair '${KEY_NAME}' existe na AWS, mas arquivo .pem local NÃO encontrado: ${key_file}"
      echo -e "    ${YELLOW}AÇÃO: A chave privada não pode ser recriada após a criação inicial.${NC}"
      echo -e "    ${YELLOW}       Se você perdeu o arquivo .pem, delete o key pair na AWS e execute novamente:${NC}"
      echo -e "    ${YELLOW}       aws ec2 delete-key-pair --key-name ${KEY_NAME}${NC}"
      return 0
    fi
  fi

  # Key pair não existe - criar
  info "Criando Key Pair '${KEY_NAME}'..."

  local key_material
  key_material=$(aws ec2 create-key-pair \
    --key-name "${KEY_NAME}" \
    --query "KeyMaterial" \
    --output text 2>&1) || {
    error "Falha ao criar Key Pair '${KEY_NAME}'."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:CreateKeyPair)${NC}"
    echo -e "    ${YELLOW}       Verifique se não existe um key pair com o mesmo nome em outra região.${NC}"
    exit 1
  }

  # Salvar chave privada no arquivo .pem
  echo "$key_material" > "$key_file" || {
    error "Falha ao salvar arquivo .pem em: ${key_file}"
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões de escrita no diretório: $(dirname "$key_file")${NC}"
    exit 1
  }

  # Configurar permissões 400 (somente leitura pelo dono)
  chmod 400 "$key_file" || {
    error "Falha ao configurar permissões 400 no arquivo .pem."
    echo -e "    ${YELLOW}AÇÃO: Execute manualmente: chmod 400 ${key_file}${NC}"
    exit 1
  }

  success "Key Pair '${KEY_NAME}' criado com sucesso!"
  success "Arquivo .pem salvo em: ${key_file}"
  echo ""
}

# =============================================================================
# Step 5: Provisionar EC2
# =============================================================================
step_provision_ec2() {
  echo -e "${BLUE}==> [5/11] Provisionando instância EC2...${NC}"

  local PROFILE_NAME="hermione-ec2-profile"
  local INSTANCE_ID=""

  # Verificar se instância com tag Name=hermione-prod já existe e está running
  INSTANCE_ID=$(aws ec2 describe-instances \
    --filters "Name=tag:Name,Values=${INSTANCE_TAG}" \
              "Name=instance-state-name,Values=running,pending,stopped" \
    --query "Reservations[0].Instances[0].InstanceId" \
    --output text 2>/dev/null) || true

  if [ -n "$INSTANCE_ID" ] && [ "$INSTANCE_ID" != "None" ] && [ "$INSTANCE_ID" != "null" ]; then
    # Verificar se está running
    local instance_state
    instance_state=$(aws ec2 describe-instances \
      --instance-ids "$INSTANCE_ID" \
      --query "Reservations[0].Instances[0].State.Name" \
      --output text 2>/dev/null) || true

    if [ "$instance_state" = "running" ]; then
      success "Instância EC2 já existe e está running: ${INSTANCE_ID}"
      echo ""
      return 0
    elif [ "$instance_state" = "stopped" ]; then
      info "Instância EC2 encontrada mas está parada. Iniciando..."
      aws ec2 start-instances --instance-ids "$INSTANCE_ID" > /dev/null || {
        error "Falha ao iniciar instância ${INSTANCE_ID}."
        echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:StartInstances)${NC}"
        exit 1
      }
      info "Aguardando instância entrar em estado 'running'..."
      aws ec2 wait instance-running --instance-ids "$INSTANCE_ID" || {
        error "Timeout aguardando instância iniciar."
        echo -e "    ${YELLOW}AÇÃO: Verifique o console AWS para o status da instância ${INSTANCE_ID}${NC}"
        exit 1
      }
      success "Instância EC2 iniciada com sucesso: ${INSTANCE_ID}"
      echo ""
      return 0
    else
      info "Instância encontrada em estado '${instance_state}'. Aguardando..."
      aws ec2 wait instance-running --instance-ids "$INSTANCE_ID" || {
        error "Timeout aguardando instância entrar em estado 'running'."
        echo -e "    ${YELLOW}AÇÃO: Verifique o console AWS para o status da instância ${INSTANCE_ID}${NC}"
        exit 1
      }
      success "Instância EC2 pronta: ${INSTANCE_ID}"
      echo ""
      return 0
    fi
  fi

  # Instância não existe - criar nova

  # Buscar AMI mais recente do Amazon Linux 2023
  info "Buscando AMI mais recente do Amazon Linux 2023..."
  local AMI_ID
  AMI_ID=$(aws ec2 describe-images \
    --owners amazon \
    --filters "Name=name,Values=al2023-ami-*-x86_64" \
              "Name=state,Values=available" \
              "Name=architecture,Values=x86_64" \
    --query "sort_by(Images, &CreationDate)[-1].ImageId" \
    --output text 2>/dev/null) || {
    error "Falha ao buscar AMI do Amazon Linux 2023."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:DescribeImages) e conectividade com a AWS${NC}"
    exit 1
  }

  if [ -z "$AMI_ID" ] || [ "$AMI_ID" = "None" ] || [ "$AMI_ID" = "null" ]; then
    error "Nenhuma AMI do Amazon Linux 2023 encontrada na região ${AWS_REGION}."
    echo -e "    ${YELLOW}AÇÃO: Verifique se a região ${AWS_REGION} suporta Amazon Linux 2023${NC}"
    exit 1
  fi

  success "AMI encontrada: ${AMI_ID}"

  # Recuperar SG_ID se não estiver definido
  if [ -z "$SG_ID" ]; then
    SG_ID=$(aws ec2 describe-security-groups \
      --filters "Name=group-name,Values=${SG_NAME}" \
      --query "SecurityGroups[0].GroupId" \
      --output text 2>/dev/null) || true

    if [ -z "$SG_ID" ] || [ "$SG_ID" = "None" ] || [ "$SG_ID" = "null" ]; then
      error "Security Group '${SG_NAME}' não encontrado."
      echo -e "    ${YELLOW}AÇÃO: Execute o deploy completo para criar o Security Group primeiro.${NC}"
      exit 1
    fi
  fi

  # Preparar user-data script para instalar Docker
  local USER_DATA
  USER_DATA=$(cat <<'USERDATA'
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

# Install jq
dnf install -y jq

# Add ec2-user to docker group
usermod -aG docker ec2-user

# Create app directory
mkdir -p /opt/hermione
chown ec2-user:ec2-user /opt/hermione
USERDATA
)

  # Criar instância EC2
  info "Criando instância EC2 (${INSTANCE_TYPE}, AMI: ${AMI_ID})..."
  INSTANCE_ID=$(aws ec2 run-instances \
    --image-id "$AMI_ID" \
    --instance-type "$INSTANCE_TYPE" \
    --key-name "$KEY_NAME" \
    --security-group-ids "$SG_ID" \
    --iam-instance-profile "Name=${PROFILE_NAME}" \
    --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":30,"VolumeType":"gp3","DeleteOnTermination":true}}]' \
    --user-data "$USER_DATA" \
    --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=${INSTANCE_TAG}},{Key=Project,Value=hermione},{Key=Environment,Value=prod},{Key=ManagedBy,Value=deploy-script}]" \
    --query "Instances[0].InstanceId" \
    --output text) || {
    error "Falha ao criar instância EC2."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:RunInstances)${NC}"
    echo -e "    ${YELLOW}       Verifique se o Instance Profile '${PROFILE_NAME}' existe (execute step 3 primeiro)${NC}"
    echo -e "    ${YELLOW}       Verifique limites da conta para instâncias ${INSTANCE_TYPE}${NC}"
    exit 1
  }

  success "Instância criada: ${INSTANCE_ID}"

  # Aguardar instância entrar em estado "running"
  info "Aguardando instância entrar em estado 'running'..."
  aws ec2 wait instance-running --instance-ids "$INSTANCE_ID" || {
    error "Timeout aguardando instância EC2 entrar em estado 'running'."
    echo -e "    ${YELLOW}AÇÃO: Verifique o console AWS para o status da instância ${INSTANCE_ID}${NC}"
    echo -e "    ${YELLOW}       A instância pode ter falhado durante o boot. Verifique os system logs.${NC}"
    exit 1
  }

  success "Instância EC2 provisionada e running: ${INSTANCE_ID}"
  echo ""
}

# =============================================================================
# Step 6: Alocar/associar Elastic IP
# =============================================================================
step_allocate_eip() {
  echo -e "${BLUE}==> [6/11] Alocando Elastic IP...${NC}"

  local ALLOCATION_ID=""
  ELASTIC_IP=""

  # Verificar se EIP com tag Name=hermione-prod-eip já existe
  ALLOCATION_ID=$(aws ec2 describe-addresses \
    --filters "Name=tag:Name,Values=${EIP_TAG}" \
    --query "Addresses[0].AllocationId" \
    --output text 2>/dev/null) || true

  if [ -n "$ALLOCATION_ID" ] && [ "$ALLOCATION_ID" != "None" ] && [ "$ALLOCATION_ID" != "null" ]; then
    # EIP já existe - recuperar IP público
    ELASTIC_IP=$(aws ec2 describe-addresses \
      --allocation-ids "$ALLOCATION_ID" \
      --query "Addresses[0].PublicIp" \
      --output text 2>/dev/null) || true

    success "Elastic IP já existe: ${ELASTIC_IP} (Allocation: ${ALLOCATION_ID})"

    # Verificar se já está associado à instância correta
    local associated_instance
    associated_instance=$(aws ec2 describe-addresses \
      --allocation-ids "$ALLOCATION_ID" \
      --query "Addresses[0].InstanceId" \
      --output text 2>/dev/null) || true

    # Recuperar INSTANCE_ID se não estiver definido
    local INSTANCE_ID
    INSTANCE_ID=$(aws ec2 describe-instances \
      --filters "Name=tag:Name,Values=${INSTANCE_TAG}" \
                "Name=instance-state-name,Values=running" \
      --query "Reservations[0].Instances[0].InstanceId" \
      --output text 2>/dev/null) || true

    if [ -z "$INSTANCE_ID" ] || [ "$INSTANCE_ID" = "None" ] || [ "$INSTANCE_ID" = "null" ]; then
      error "Instância EC2 '${INSTANCE_TAG}' não encontrada em estado running."
      echo -e "    ${YELLOW}AÇÃO: Execute o deploy completo para provisionar a instância EC2 primeiro (Step 5).${NC}"
      exit 1
    fi

    if [ "$associated_instance" = "$INSTANCE_ID" ]; then
      success "EIP já está associado à instância correta: ${INSTANCE_ID}"
      echo ""
      return 0
    fi

    # EIP existe mas não está associado à instância correta - associar
    info "Associando EIP à instância ${INSTANCE_ID}..."
    aws ec2 associate-address \
      --allocation-id "$ALLOCATION_ID" \
      --instance-id "$INSTANCE_ID" > /dev/null || {
      error "Falha ao associar Elastic IP à instância."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:AssociateAddress)${NC}"
      echo -e "    ${YELLOW}       Verifique se a instância ${INSTANCE_ID} está em estado 'running'${NC}"
      exit 1
    }

    success "Elastic IP ${ELASTIC_IP} associado à instância ${INSTANCE_ID}"
    echo ""
    return 0
  fi

  # EIP não existe - alocar novo

  # Recuperar INSTANCE_ID
  local INSTANCE_ID
  INSTANCE_ID=$(aws ec2 describe-instances \
    --filters "Name=tag:Name,Values=${INSTANCE_TAG}" \
              "Name=instance-state-name,Values=running" \
    --query "Reservations[0].Instances[0].InstanceId" \
    --output text 2>/dev/null) || true

  if [ -z "$INSTANCE_ID" ] || [ "$INSTANCE_ID" = "None" ] || [ "$INSTANCE_ID" = "null" ]; then
    error "Instância EC2 '${INSTANCE_TAG}' não encontrada em estado running."
    echo -e "    ${YELLOW}AÇÃO: Execute o deploy completo para provisionar a instância EC2 primeiro (Step 5).${NC}"
    exit 1
  fi

  info "Alocando novo Elastic IP..."
  ALLOCATION_ID=$(aws ec2 allocate-address \
    --domain vpc \
    --query "AllocationId" \
    --output text) || {
    error "Falha ao alocar Elastic IP."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:AllocateAddress)${NC}"
    echo -e "    ${YELLOW}       Verifique o limite de Elastic IPs na conta (default: 5 por região)${NC}"
    exit 1
  }

  success "Elastic IP alocado: Allocation ID ${ALLOCATION_ID}"

  # Adicionar tags ao EIP
  info "Adicionando tags ao Elastic IP..."
  aws ec2 create-tags \
    --resources "$ALLOCATION_ID" \
    --tags Key=Name,Value="${EIP_TAG}" Key=Project,Value=hermione Key=Environment,Value=prod Key=ManagedBy,Value=deploy-script || {
    warn "Falha ao adicionar tags ao Elastic IP. Continuando..."
  }
  success "Tags adicionadas: Name=${EIP_TAG}, Project=hermione, Environment=prod, ManagedBy=deploy-script"

  # Recuperar IP público alocado
  ELASTIC_IP=$(aws ec2 describe-addresses \
    --allocation-ids "$ALLOCATION_ID" \
    --query "Addresses[0].PublicIp" \
    --output text 2>/dev/null) || {
    error "Falha ao recuperar IP público do Elastic IP alocado."
    exit 1
  }

  success "Elastic IP público: ${ELASTIC_IP}"

  # Associar EIP à instância EC2
  info "Associando Elastic IP à instância ${INSTANCE_ID}..."
  aws ec2 associate-address \
    --allocation-id "$ALLOCATION_ID" \
    --instance-id "$INSTANCE_ID" > /dev/null || {
    error "Falha ao associar Elastic IP à instância."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:AssociateAddress)${NC}"
    echo -e "    ${YELLOW}       Verifique se a instância ${INSTANCE_ID} está em estado 'running'${NC}"
    exit 1
  }

  success "Elastic IP ${ELASTIC_IP} associado à instância ${INSTANCE_ID}"
  echo ""
  success "Elastic IP configurado com sucesso!"
  echo ""
}

# =============================================================================
# Step 7: Configurar Parameter Store
# =============================================================================
step_configure_parameters() {
  echo -e "${BLUE}==> [7/11] Configurando Parameter Store...${NC}"

  # Definir parâmetros e seus tipos
  # Formato: "nome_parametro:tipo:descricao:valor_default"
  # Se valor_default está presente, será usado sem perguntar ao usuário
  local PARAMETERS=(
    "openai-api-key:SecureString:Chave da API OpenAI:"
    "jwt-secret:SecureString:Secret para tokens JWT:auto"
    "db-user:String:Usuário do PostgreSQL:hermione"
    "db-password:SecureString:Senha do PostgreSQL:hermione123"
    "redis-password:SecureString:Senha do Redis:redis_secret_prod"
    "mqtt-username:String:Usuário MQTT:hermione"
    "mqtt-password:SecureString:Senha MQTT:mqtt_secret"
    "anthropic-api-key:SecureString:Chave da API Anthropic:not-configured"
    "elevenlabs-api-key:SecureString:Chave da API ElevenLabs:not-configured"
    "elevenlabs-voice-id:String:Voice ID do ElevenLabs:not-configured"
  )

  local created_count=0
  local existing_count=0

  for param_entry in "${PARAMETERS[@]}"; do
    # Parse do entry (format: name:type:description:default_value)
    local param_name
    local param_type
    local param_desc
    local param_default
    param_name=$(echo "$param_entry" | cut -d: -f1)
    param_type=$(echo "$param_entry" | cut -d: -f2)
    param_desc=$(echo "$param_entry" | cut -d: -f3)
    param_default=$(echo "$param_entry" | cut -d: -f4)

    local full_path="${PARAM_PREFIX}/${param_name}"

    # Verificar se parâmetro já existe
    if aws ssm get-parameter --name "$full_path" &> /dev/null; then
      success "Parâmetro já existe: ${full_path}"
      existing_count=$((existing_count + 1))
      continue
    fi

    # Determine value: use default if available, otherwise prompt
    local param_value=""

    if [ "$param_default" = "auto" ]; then
      # Auto-generate (for jwt-secret)
      param_value=$(openssl rand -hex 32 2>/dev/null || python -c "import secrets; print(secrets.token_hex(32))")
      info "Parâmetro ${param_name}: valor gerado automaticamente"
    elif [ -n "$param_default" ]; then
      # Use provided default without prompting
      param_value="$param_default"
      info "Parâmetro ${param_name}: usando valor padrão"
    else
      # No default - prompt user
      echo ""
      info "Parâmetro não encontrado: ${full_path}"
      echo -e "    Descrição: ${param_desc}"
      echo -e "    Tipo: ${param_type}"
      echo ""

      if [ "$param_type" = "SecureString" ]; then
        read -sp "    Digite o valor para ${param_name} (input oculto): " param_value
        echo ""
      else
        read -p "    Digite o valor para ${param_name}: " param_value
      fi
    fi

    # Validar que o valor não está vazio
    if [ -z "$param_value" ]; then
      error "Valor vazio fornecido para ${param_name}. Pulando..."
      warn "Você pode configurar este parâmetro manualmente depois com:"
      echo -e "    ${YELLOW}aws ssm put-parameter --name \"${full_path}\" --type \"${param_type}\" --value \"<valor>\"${NC}"
      continue
    fi

    # Criar parâmetro no Parameter Store
    aws ssm put-parameter \
      --name "$full_path" \
      --type "$param_type" \
      --value "$param_value" \
      --description "$param_desc" \
      --overwrite > /dev/null 2>&1 || {
      error "Falha ao criar parâmetro ${full_path}."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ssm:PutParameter)${NC}"
      echo -e "    ${YELLOW}       Verifique se a região ${AWS_REGION} está correta${NC}"
      exit 1
    }

    success "Parâmetro criado: ${full_path} (${param_type})"
    created_count=$((created_count + 1))
  done

  echo ""
  success "Parameter Store configurado! (${existing_count} existentes, ${created_count} criados)"
  echo ""
}

# =============================================================================
# Step 8: Copiar arquivos para EC2
# =============================================================================
step_copy_files() {
  echo -e "${BLUE}==> [8/11] Copiando arquivos para EC2...${NC}"

  local SCRIPT_DIR
  SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
  local PROJECT_ROOT
  PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
  local KEY_FILE="${SCRIPT_DIR}/${KEY_NAME}.pem"
  local SSH_USER="ec2-user"
  local DEST="/opt/hermione"
  local SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -i ${KEY_FILE}"

  # Verificar se ELASTIC_IP está definido
  if [ -z "$ELASTIC_IP" ]; then
    # Tentar recuperar da AWS
    ELASTIC_IP=$(aws ec2 describe-addresses \
      --filters "Name=tag:Name,Values=${EIP_TAG}" \
      --query "Addresses[0].PublicIp" \
      --output text 2>/dev/null) || true

    if [ -z "$ELASTIC_IP" ] || [ "$ELASTIC_IP" = "None" ] || [ "$ELASTIC_IP" = "null" ]; then
      error "Elastic IP não encontrado. Execute Step 6 primeiro."
      echo -e "    ${YELLOW}AÇÃO: Execute o deploy completo ou verifique se o Elastic IP '${EIP_TAG}' existe.${NC}"
      exit 1
    fi
  fi

  # Verificar se arquivo .pem existe
  if [ ! -f "$KEY_FILE" ]; then
    error "Arquivo de chave não encontrado: ${KEY_FILE}"
    echo -e "    ${YELLOW}AÇÃO: Execute Step 4 primeiro ou verifique se o arquivo .pem existe no diretório infra/${NC}"
    exit 1
  fi

  # Verificar arquivos fonte existem
  local files_ok=true
  if [ ! -f "${SCRIPT_DIR}/docker-compose.prod.yml" ]; then
    error "Arquivo não encontrado: infra/docker-compose.prod.yml"
    files_ok=false
  fi
  if [ ! -f "${SCRIPT_DIR}/Caddyfile" ]; then
    error "Arquivo não encontrado: infra/Caddyfile"
    files_ok=false
  fi
  if [ ! -f "${SCRIPT_DIR}/fetch-secrets.sh" ]; then
    error "Arquivo não encontrado: infra/fetch-secrets.sh"
    files_ok=false
  fi
  if [ ! -d "${PROJECT_ROOT}/backend" ]; then
    error "Diretório não encontrado: backend/"
    files_ok=false
  fi
  if [ ! -d "${SCRIPT_DIR}/mosquitto/config" ]; then
    error "Diretório não encontrado: infra/mosquitto/config"
    files_ok=false
  fi

  if [ "$files_ok" = false ]; then
    echo -e "    ${YELLOW}AÇÃO: Verifique se todos os arquivos de deploy existem no repositório.${NC}"
    exit 1
  fi

  # Criar diretório destino no EC2
  info "Criando diretório ${DEST} no EC2..."
  ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" "sudo mkdir -p ${DEST}/mosquitto && sudo chown -R ec2-user:ec2-user ${DEST}" || {
    error "Falha ao criar diretório remoto ${DEST}."
    echo -e "    ${YELLOW}AÇÃO: Verifique se a instância EC2 está acessível via SSH (IP: ${ELASTIC_IP})${NC}"
    echo -e "    ${YELLOW}       Verifique se o Security Group permite SSH do seu IP${NC}"
    echo -e "    ${YELLOW}       Aguarde alguns minutos após o provisionamento para o user-data finalizar${NC}"
    exit 1
  }
  success "Diretório remoto preparado: ${DEST}"

  # Copiar docker-compose.prod.yml
  info "Copiando docker-compose.prod.yml..."
  scp ${SSH_OPTS} "${SCRIPT_DIR}/docker-compose.prod.yml" "${SSH_USER}@${ELASTIC_IP}:${DEST}/docker-compose.prod.yml" || {
    error "Falha ao copiar docker-compose.prod.yml."
    echo -e "    ${YELLOW}AÇÃO: Verifique conectividade SSH com ${ELASTIC_IP}${NC}"
    exit 1
  }
  success "docker-compose.prod.yml copiado"

  # Copiar Caddyfile
  info "Copiando Caddyfile..."
  scp ${SSH_OPTS} "${SCRIPT_DIR}/Caddyfile" "${SSH_USER}@${ELASTIC_IP}:${DEST}/Caddyfile" || {
    error "Falha ao copiar Caddyfile."
    echo -e "    ${YELLOW}AÇÃO: Verifique conectividade SSH com ${ELASTIC_IP}${NC}"
    exit 1
  }
  success "Caddyfile copiado"

  # Copiar fetch-secrets.sh
  info "Copiando fetch-secrets.sh..."
  scp ${SSH_OPTS} "${SCRIPT_DIR}/fetch-secrets.sh" "${SSH_USER}@${ELASTIC_IP}:${DEST}/fetch-secrets.sh" || {
    error "Falha ao copiar fetch-secrets.sh."
    echo -e "    ${YELLOW}AÇÃO: Verifique conectividade SSH com ${ELASTIC_IP}${NC}"
    exit 1
  }
  # Garantir permissão de execução
  ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" "chmod +x ${DEST}/fetch-secrets.sh" || {
    warn "Falha ao definir permissão de execução em fetch-secrets.sh. Continuando..."
  }
  success "fetch-secrets.sh copiado"

  # Copiar diretório backend/
  info "Copiando diretório backend/ (pode levar alguns segundos)..."
  scp -r ${SSH_OPTS} "${PROJECT_ROOT}/backend" "${SSH_USER}@${ELASTIC_IP}:${DEST}/" || {
    error "Falha ao copiar diretório backend/."
    echo -e "    ${YELLOW}AÇÃO: Verifique conectividade SSH com ${ELASTIC_IP}${NC}"
    echo -e "    ${YELLOW}       Verifique espaço em disco na instância EC2${NC}"
    exit 1
  }
  success "backend/ copiado"

  # Copiar mosquitto/config
  info "Copiando mosquitto/config..."
  scp -r ${SSH_OPTS} "${SCRIPT_DIR}/mosquitto/config" "${SSH_USER}@${ELASTIC_IP}:${DEST}/mosquitto/" || {
    error "Falha ao copiar mosquitto/config."
    echo -e "    ${YELLOW}AÇÃO: Verifique conectividade SSH com ${ELASTIC_IP}${NC}"
    exit 1
  }
  success "mosquitto/config copiado"

  echo ""
  success "Todos os arquivos copiados para ${ELASTIC_IP}:${DEST}"
  echo ""
}

# =============================================================================
# Step 9: Executar deploy remoto no EC2
# =============================================================================
step_deploy_remote() {
  echo -e "${BLUE}==> [9/11] Executando deploy remoto no EC2...${NC}"

  local SCRIPT_DIR
  SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
  local KEY_FILE="${SCRIPT_DIR}/${KEY_NAME}.pem"
  local SSH_USER="ec2-user"
  local DEST="/opt/hermione"
  local SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -i ${KEY_FILE}"
  local COMPOSE_FILE="${DEST}/docker-compose.prod.yml"

  # Verificar se ELASTIC_IP está definido
  if [ -z "$ELASTIC_IP" ]; then
    ELASTIC_IP=$(aws ec2 describe-addresses \
      --filters "Name=tag:Name,Values=${EIP_TAG}" \
      --query "Addresses[0].PublicIp" \
      --output text 2>/dev/null) || true

    if [ -z "$ELASTIC_IP" ] || [ "$ELASTIC_IP" = "None" ] || [ "$ELASTIC_IP" = "null" ]; then
      error "Elastic IP não encontrado. Execute Step 6 primeiro."
      echo -e "    ${YELLOW}AÇÃO: Execute o deploy completo ou verifique se o Elastic IP '${EIP_TAG}' existe.${NC}"
      exit 1
    fi
  fi

  # Verificar se arquivo .pem existe
  if [ ! -f "$KEY_FILE" ]; then
    error "Arquivo de chave não encontrado: ${KEY_FILE}"
    echo -e "    ${YELLOW}AÇÃO: Execute Step 4 primeiro ou verifique se o arquivo .pem existe no diretório infra/${NC}"
    exit 1
  fi

  # --- Executar fetch-secrets.sh para carregar variáveis do Parameter Store ---
  info "Executando fetch-secrets.sh para carregar secrets do Parameter Store..."
  ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" "cd ${DEST} && ./fetch-secrets.sh" || {
    error "Falha ao executar fetch-secrets.sh no EC2."
    echo -e "    ${YELLOW}AÇÃO: Verifique se os parâmetros obrigatórios existem no Parameter Store (Step 7)${NC}"
    echo -e "    ${YELLOW}       Verifique se a IAM Role da instância tem permissão ssm:GetParametersByPath${NC}"
    echo -e "    ${YELLOW}       Conecte via SSH para debug: ssh ${SSH_OPTS} ${SSH_USER}@${ELASTIC_IP}${NC}"
    exit 1
  }
  success "Secrets carregados do Parameter Store com sucesso (.env.prod gerado)"

  # --- Build das imagens Docker ---
  info "Executando docker compose build (pode levar alguns minutos)..."
  ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" "cd ${DEST} && docker compose -f ${COMPOSE_FILE} --env-file .env.prod build" || {
    error "Falha ao executar docker compose build no EC2."
    echo -e "    ${YELLOW}AÇÃO: Verifique se o Docker está instalado e rodando na instância${NC}"
    echo -e "    ${YELLOW}       Verifique se o Dockerfile do backend está correto${NC}"
    echo -e "    ${YELLOW}       Conecte via SSH para debug: ssh ${SSH_OPTS} ${SSH_USER}@${ELASTIC_IP}${NC}"
    exit 1
  }
  success "Docker images construídas com sucesso"

  # --- Iniciar containers ---
  info "Executando docker compose up -d..."
  ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" "cd ${DEST} && docker compose -f ${COMPOSE_FILE} --env-file .env.prod up -d" || {
    error "Falha ao executar docker compose up -d no EC2."
    echo -e "    ${YELLOW}AÇÃO: Verifique se o .env.prod foi gerado corretamente${NC}"
    echo -e "    ${YELLOW}       Verifique se as portas não estão em uso por outros processos${NC}"
    echo -e "    ${YELLOW}       Conecte via SSH para debug: ssh ${SSH_OPTS} ${SSH_USER}@${ELASTIC_IP}${NC}"
    exit 1
  }
  success "Containers iniciados em modo detached"

  # --- Aguardar health checks passarem (timeout 120s) ---
  info "Aguardando health checks dos containers (timeout: 120s)..."

  local TIMEOUT=120
  local INTERVAL=5
  local elapsed=0
  local all_healthy=false

  while [ $elapsed -lt $TIMEOUT ]; do
    # Verificar status dos containers via docker compose ps
    local health_output
    health_output=$(ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" \
      "cd ${DEST} && docker compose -f ${COMPOSE_FILE} ps --format '{{.Name}}|{{.Status}}'" 2>/dev/null) || true

    if [ -z "$health_output" ]; then
      warn "Não foi possível obter status dos containers. Tentando novamente em ${INTERVAL}s..."
      sleep $INTERVAL
      elapsed=$((elapsed + INTERVAL))
      continue
    fi

    # Verificar se todos os containers estão healthy ou running
    local unhealthy_count=0
    local total_count=0

    while IFS= read -r line; do
      if [ -z "$line" ]; then
        continue
      fi
      total_count=$((total_count + 1))
      # Verificar se o status contém "(healthy)" ou está "Up" sem health check
      if echo "$line" | grep -qi "healthy"; then
        : # Container está saudável
      elif echo "$line" | grep -qi "starting"; then
        unhealthy_count=$((unhealthy_count + 1))
      elif echo "$line" | grep -qi "unhealthy"; then
        unhealthy_count=$((unhealthy_count + 1))
      fi
    done <<< "$health_output"

    if [ $total_count -gt 0 ] && [ $unhealthy_count -eq 0 ]; then
      all_healthy=true
      break
    fi

    # Exibir progresso a cada 15 segundos
    if [ $((elapsed % 15)) -eq 0 ] && [ $elapsed -gt 0 ]; then
      info "  Ainda aguardando... (${elapsed}s/${TIMEOUT}s) - ${unhealthy_count} container(s) não saudável(eis)"
    fi

    sleep $INTERVAL
    elapsed=$((elapsed + INTERVAL))
  done

  if [ "$all_healthy" = true ]; then
    success "Todos os containers estão saudáveis! (${elapsed}s)"
  else
    error "Timeout de ${TIMEOUT}s atingido. Nem todos os containers estão saudáveis."
    echo -e "    ${YELLOW}AÇÃO: Conecte via SSH e verifique os logs:${NC}"
    echo -e "    ${YELLOW}       ssh ${SSH_OPTS} ${SSH_USER}@${ELASTIC_IP}${NC}"
    echo -e "    ${YELLOW}       docker compose -f ${COMPOSE_FILE} logs${NC}"
    echo -e "    ${YELLOW}       docker compose -f ${COMPOSE_FILE} ps${NC}"

    # Exibir status atual mesmo em caso de timeout
    warn "Status atual dos containers:"
    ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" "cd ${DEST} && docker compose -f ${COMPOSE_FILE} ps" 2>/dev/null || true
    exit 1
  fi

  # --- Exibir status de todos os containers ---
  echo ""
  info "Status dos containers:"
  echo ""
  ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" "cd ${DEST} && docker compose -f ${COMPOSE_FILE} ps" || {
    warn "Falha ao exibir status dos containers."
  }

  echo ""
  success "Deploy remoto executado com sucesso no EC2 (${ELASTIC_IP})!"
  echo ""
}

# =============================================================================
# Step 10: Atualizar Lambda
# =============================================================================
step_update_lambda() {
  echo -e "${BLUE}==> [10/11] Atualizando Lambda Alexa Skill...${NC}"

  local ALEXA_SKILL_DIR="${SCRIPT_DIR}/../alexa-skill"
  local LAMBDA_ZIP=""

  # Verificar se diretório alexa-skill existe
  if [ ! -d "$ALEXA_SKILL_DIR" ]; then
    error "Diretório alexa-skill não encontrado em: ${ALEXA_SKILL_DIR}"
    echo -e "    ${YELLOW}AÇÃO: Verifique se o diretório 'alexa-skill/' existe na raiz do projeto.${NC}"
    exit 1
  fi

  # Verificar se index.js existe
  if [ ! -f "${ALEXA_SKILL_DIR}/index.js" ]; then
    error "Arquivo index.js não encontrado em: ${ALEXA_SKILL_DIR}/index.js"
    echo -e "    ${YELLOW}AÇÃO: Verifique se o código da Lambda (index.js) existe no diretório alexa-skill/.${NC}"
    exit 1
  fi

  # Verificar se npm está disponível
  if ! command -v npm &> /dev/null; then
    error "npm não encontrado."
    echo -e "    ${YELLOW}AÇÃO: Instale o Node.js/npm: https://nodejs.org/${NC}"
    exit 1
  else
    success "npm encontrado: $(npm --version)"
  fi

  # Instalar dependências de produção
  info "Instalando dependências de produção (npm install --production)..."
  (cd "$ALEXA_SKILL_DIR" && npm install --production) || {
    error "Falha ao executar npm install no diretório alexa-skill."
    echo -e "    ${YELLOW}AÇÃO: Verifique se o package.json está correto e se há conectividade com o npm registry.${NC}"
    exit 1
  }
  success "Dependências instaladas com sucesso."

  # Criar ZIP temporário com index.js e node_modules/
  LAMBDA_ZIP="$(pwd)/hermione-lambda-deploy.zip"
  rm -f "$LAMBDA_ZIP" 2>/dev/null
  info "Criando pacote ZIP da Lambda: ${LAMBDA_ZIP}"

  if command -v zip &> /dev/null; then
    (cd "$ALEXA_SKILL_DIR" && zip -r "$LAMBDA_ZIP" index.js node_modules/) || {
      error "Falha ao criar ZIP da Lambda."
      echo -e "    ${YELLOW}AÇÃO: Verifique se index.js e node_modules/ existem.${NC}"
      rm -f "$LAMBDA_ZIP" 2>/dev/null
      exit 1
    }
  elif command -v python &> /dev/null; then
    LAMBDA_ZIP_WIN=$(cd "$(dirname "$LAMBDA_ZIP")" && pwd -W 2>/dev/null || pwd)/$(basename "$LAMBDA_ZIP")
    (cd "$ALEXA_SKILL_DIR" && python -c "
import zipfile, os
out = r'''${LAMBDA_ZIP_WIN}'''
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
    zf.write('index.js')
    for root, dirs, files in os.walk('node_modules'):
        for f in files:
            filepath = os.path.join(root, f)
            zf.write(filepath)
print(f'ZIP created: {out}')
") || {
      error "Falha ao criar ZIP da Lambda via Python."
      rm -f "$LAMBDA_ZIP" 2>/dev/null
      exit 1
    }
  else
    error "Nem 'zip' nem 'python' encontrados. Instale um dos dois."
    echo -e "    ${YELLOW}AÇÃO: No Git Bash, instale zip: pacman -S zip${NC}"
    rm -f "$LAMBDA_ZIP" 2>/dev/null
    exit 1
  fi
  success "ZIP criado: $(du -h "$LAMBDA_ZIP" | cut -f1)"

  # Convert path to Windows format for AWS CLI on MINGW64
  LAMBDA_ZIP_NATIVE=$(cd "$(dirname "$LAMBDA_ZIP")" && pwd -W 2>/dev/null || pwd)/$(basename "$LAMBDA_ZIP")

  # Check if Lambda function exists, create if not
  if ! aws lambda get-function --function-name "$LAMBDA_FUNCTION_NAME" &>/dev/null; then
    info "Lambda '${LAMBDA_FUNCTION_NAME}' não existe. Criando..."

    # Get or create Lambda execution role
    local LAMBDA_ROLE_ARN
    LAMBDA_ROLE_ARN=$(aws iam get-role --role-name "hermione-lambda-role" --query "Role.Arn" --output text 2>/dev/null) || {
      info "Criando IAM Role para Lambda..."
      aws iam create-role \
        --role-name "hermione-lambda-role" \
        --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' \
        --output text > /dev/null
      aws iam attach-role-policy \
        --role-name "hermione-lambda-role" \
        --policy-arn "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
      LAMBDA_ROLE_ARN=$(aws iam get-role --role-name "hermione-lambda-role" --query "Role.Arn" --output text)
      # Wait for IAM propagation
      sleep 10
    }

    aws lambda create-function \
      --function-name "$LAMBDA_FUNCTION_NAME" \
      --runtime "nodejs18.x" \
      --role "$LAMBDA_ROLE_ARN" \
      --handler "index.handler" \
      --zip-file "fileb://${LAMBDA_ZIP_NATIVE}" \
      --timeout 10 \
      --memory-size 128 \
      --output text > /dev/null || {
      error "Falha ao criar Lambda '${LAMBDA_FUNCTION_NAME}'."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (lambda:CreateFunction)${NC}"
      rm -f "$LAMBDA_ZIP" 2>/dev/null
      exit 1
    }
    success "Lambda '${LAMBDA_FUNCTION_NAME}' criada com sucesso."
  else
    # Atualizar código da Lambda
    info "Atualizando código da Lambda '${LAMBDA_FUNCTION_NAME}'..."
    aws lambda update-function-code \
      --function-name "$LAMBDA_FUNCTION_NAME" \
      --zip-file "fileb://${LAMBDA_ZIP_NATIVE}" \
      --output text > /dev/null || {
      error "Falha ao atualizar código da Lambda '${LAMBDA_FUNCTION_NAME}'."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (lambda:UpdateFunctionCode)${NC}"
      echo -e "    ${YELLOW}       Verifique se a função '${LAMBDA_FUNCTION_NAME}' existe na região ${AWS_REGION}${NC}"
      rm -f "$LAMBDA_ZIP" 2>/dev/null
      exit 1
    }
    success "Código da Lambda atualizado com sucesso."
  fi

  # Aguardar Lambda ficar pronta antes de atualizar configuração
  info "Aguardando Lambda ficar pronta para atualização de configuração..."
  aws lambda wait function-updated \
    --function-name "$LAMBDA_FUNCTION_NAME" 2>/dev/null || {
    warn "Timeout aguardando Lambda ficar pronta. Tentando atualizar configuração mesmo assim..."
  }

  # Verificar se ELASTIC_IP está disponível
  if [ -z "$ELASTIC_IP" ]; then
    # Tentar recuperar do EIP existente
    ELASTIC_IP=$(aws ec2 describe-addresses \
      --filters "Name=tag:Name,Values=${EIP_TAG}" \
      --query "Addresses[0].PublicIp" \
      --output text 2>/dev/null) || true

    if [ -z "$ELASTIC_IP" ] || [ "$ELASTIC_IP" = "None" ] || [ "$ELASTIC_IP" = "null" ]; then
      error "ELASTIC_IP não disponível. Não é possível configurar HERMIONE_API_URL."
      echo -e "    ${YELLOW}AÇÃO: Execute o deploy completo para alocar o Elastic IP primeiro (Step 6).${NC}"
      rm -f "$LAMBDA_ZIP" 2>/dev/null
      exit 1
    fi
  fi

  # Atualizar configuração da Lambda (variáveis de ambiente e timeout)
  info "Atualizando configuração da Lambda (HERMIONE_API_URL e timeout)..."
  info "  HERMIONE_API_URL=https://${ELASTIC_IP}/api/v1"
  info "  Timeout=10s"

  aws lambda update-function-configuration \
    --function-name "$LAMBDA_FUNCTION_NAME" \
    --environment "Variables={HERMIONE_API_URL=https://${ELASTIC_IP}/api/v1}" \
    --timeout 10 \
    --output text > /dev/null || {
    error "Falha ao atualizar configuração da Lambda."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (lambda:UpdateFunctionConfiguration)${NC}"
    echo -e "    ${YELLOW}       Verifique se a função '${LAMBDA_FUNCTION_NAME}' existe na região ${AWS_REGION}${NC}"
    rm -f "$LAMBDA_ZIP" 2>/dev/null
    exit 1
  }
  success "Configuração da Lambda atualizada: HERMIONE_API_URL=https://${ELASTIC_IP}/api/v1, timeout=10s"

  # Limpar ZIP temporário
  rm -f "$LAMBDA_ZIP" 2>/dev/null
  info "ZIP temporário removido."

  # Info sobre permissões da Lambda (Req 6.3)
  info "Nota: As permissões da Lambda (IAM Role) devem ser verificadas manualmente no console AWS."
  info "  A Lambda precisa de permissão básica de execução (logs:CreateLogGroup, logs:CreateLogStream, logs:PutLogEvents)."

  echo ""
  success "Lambda '${LAMBDA_FUNCTION_NAME}' atualizada com sucesso!"
  echo ""
}

# =============================================================================
# Step 11: Validação final e resumo
# =============================================================================
step_validate() {
  echo -e "${BLUE}==> [11/11] Validação final e resumo...${NC}"

  local KEY_FILE="${SCRIPT_DIR}/${KEY_NAME}.pem"
  local SSH_USER="ec2-user"
  local SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -i ${KEY_FILE}"
  local HEALTH_URL="https://${ELASTIC_IP}/health"
  local API_URL="https://${ELASTIC_IP}/api/v1"

  # Verificar se ELASTIC_IP está disponível
  if [ -z "$ELASTIC_IP" ]; then
    ELASTIC_IP=$(aws ec2 describe-addresses \
      --filters "Name=tag:Name,Values=${EIP_TAG}" \
      --query "Addresses[0].PublicIp" \
      --output text 2>/dev/null) || true

    if [ -z "$ELASTIC_IP" ] || [ "$ELASTIC_IP" = "None" ] || [ "$ELASTIC_IP" = "null" ]; then
      error "ELASTIC_IP não disponível para validação."
      echo -e "    ${YELLOW}AÇÃO: Execute o deploy completo para alocar o Elastic IP primeiro (Step 6).${NC}"
      exit 1
    fi
    HEALTH_URL="https://${ELASTIC_IP}/health"
    API_URL="https://${ELASTIC_IP}/api/v1"
  fi

  # -------------------------------------------------------------------------
  # Validar health check (Req 7.2)
  # -------------------------------------------------------------------------
  info "Verificando health check em ${HEALTH_URL}..."

  local http_code=""
  local response_body=""

  response_body=$(curl --insecure -s -w "\n%{http_code}" "${HEALTH_URL}" 2>/dev/null) || {
    error "Falha ao conectar com ${HEALTH_URL}."
    echo -e "    ${YELLOW}AÇÃO: Verifique se os containers estão rodando na instância EC2.${NC}"
    echo -e "    ${YELLOW}       Verifique se o Security Group permite tráfego na porta 443.${NC}"
    echo -e "    ${YELLOW}       Execute: ssh -i infra/${KEY_NAME}.pem ec2-user@${ELASTIC_IP} 'docker compose -f /opt/hermione/docker-compose.prod.yml ps'${NC}"
    exit 1
  }

  # Extrair HTTP code (última linha) e body (restante)
  http_code=$(echo "$response_body" | tail -1)
  response_body=$(echo "$response_body" | sed '$d')

  if [ "$http_code" != "200" ]; then
    error "Health check retornou HTTP ${http_code} (esperado: 200)."
    echo -e "    ${YELLOW}Resposta: ${response_body}${NC}"
    echo -e "    ${YELLOW}AÇÃO: Verifique logs dos containers: ssh -i infra/${KEY_NAME}.pem ec2-user@${ELASTIC_IP} 'docker compose -f /opt/hermione/docker-compose.prod.yml logs'${NC}"
    exit 1
  fi

  # Verificar se resposta contém "healthy"
  if echo "$response_body" | grep -q "healthy"; then
    success "Health check OK: HTTP 200, status healthy"
  else
    warn "Health check retornou HTTP 200 mas status não contém 'healthy'."
    echo -e "    ${YELLOW}Resposta: ${response_body}${NC}"
  fi

  # -------------------------------------------------------------------------
  # Obter status dos serviços via SSH (docker compose ps)
  # -------------------------------------------------------------------------
  info "Obtendo status dos serviços no EC2..."

  local services_status=""
  services_status=$(ssh ${SSH_OPTS} "${SSH_USER}@${ELASTIC_IP}" \
    "cd /opt/hermione && docker compose -f docker-compose.prod.yml ps --format 'table {{.Name}}\t{{.Status}}'" 2>/dev/null) || {
    warn "Não foi possível obter status dos containers via SSH."
    services_status="(indisponível)"
  }

  # -------------------------------------------------------------------------
  # Obter ARN da Lambda
  # -------------------------------------------------------------------------
  info "Obtendo ARN da Lambda '${LAMBDA_FUNCTION_NAME}'..."

  local lambda_arn=""
  lambda_arn=$(aws lambda get-function \
    --function-name "${LAMBDA_FUNCTION_NAME}" \
    --query "Configuration.FunctionArn" \
    --output text 2>/dev/null) || {
    warn "Não foi possível obter ARN da Lambda '${LAMBDA_FUNCTION_NAME}'."
    lambda_arn="(indisponível)"
  }

  # -------------------------------------------------------------------------
  # Exibir resumo final (Req 8.5)
  # -------------------------------------------------------------------------
  echo ""
  echo -e "${GREEN}╔══════════════════════════════════════════════════════════════╗${NC}"
  echo -e "${GREEN}║                 DEPLOY CONCLUÍDO COM SUCESSO                ║${NC}"
  echo -e "${GREEN}╠══════════════════════════════════════════════════════════════╣${NC}"
  echo -e "${GREEN}║${NC}                                                              ${GREEN}║${NC}"
  echo -e "${GREEN}║${NC}  ${BLUE}Elastic IP:${NC}    ${ELASTIC_IP}                          ${GREEN}║${NC}"
  echo -e "${GREEN}║${NC}  ${BLUE}API URL:${NC}       ${API_URL}    ${GREEN}║${NC}"
  echo -e "${GREEN}║${NC}  ${BLUE}Health Check:${NC}  ${HEALTH_URL}  ${GREEN}║${NC}"
  echo -e "${GREEN}║${NC}  ${BLUE}Lambda ARN:${NC}    ${lambda_arn}  ${GREEN}║${NC}"
  echo -e "${GREEN}║${NC}                                                              ${GREEN}║${NC}"
  echo -e "${GREEN}╠══════════════════════════════════════════════════════════════╣${NC}"
  echo -e "${GREEN}║${NC}  ${BLUE}Status dos Serviços:${NC}                                       ${GREEN}║${NC}"
  echo -e "${GREEN}╠══════════════════════════════════════════════════════════════╣${NC}"

  if [ "$services_status" != "(indisponível)" ]; then
    echo "$services_status" | while IFS= read -r line; do
      echo -e "${GREEN}║${NC}  ${line}"
    done
  else
    echo -e "${GREEN}║${NC}  ${YELLOW}(status dos containers indisponível)${NC}"
  fi

  echo -e "${GREEN}║${NC}                                                              ${GREEN}║${NC}"
  echo -e "${GREEN}╚══════════════════════════════════════════════════════════════╝${NC}"
  echo ""
  success "Deploy finalizado! Acesse: ${API_URL}"
  echo ""
}

# =============================================================================
# Execução principal
# =============================================================================
main() {
  echo ""
  echo -e "${BLUE}╔══════════════════════════════════════════════════════════════╗${NC}"
  echo -e "${BLUE}║          Hermione AWS Deploy Script                         ║${NC}"
  echo -e "${BLUE}╚══════════════════════════════════════════════════════════════╝${NC}"
  echo ""

  if [ "$UPDATE_ONLY" = true ]; then
    info "Modo: --update-only (skip infra, executar steps 1, 7-11)"
    info "  Steps ignorados: 2 (SG), 3 (IAM), 4 (Key Pair), 5 (EC2), 6 (EIP)"
  elif [ "$LAMBDA_ONLY" = true ]; then
    info "Modo: --lambda-only (executar steps 1 e 10 apenas)"
    info "  Steps ignorados: 2-9, 11"
  else
    info "Modo: deploy completo (steps 1-11)"
  fi

  info "Região: ${AWS_REGION}"
  echo ""

  # ─────────────────────────────────────────────────────────────────────────
  # Step 1: Pré-requisitos (SEMPRE executado em todos os modos)
  # ─────────────────────────────────────────────────────────────────────────
  step_check_prerequisites || {
    error "[1/11] Falha na verificação de pré-requisitos."
    echo -e "    ${YELLOW}AÇÃO: Corrija os pré-requisitos listados acima e execute novamente.${NC}"
    exit 1
  }

  # ─────────────────────────────────────────────────────────────────────────
  # Steps 2-6: Infraestrutura (skip se --update-only ou --lambda-only)
  # ─────────────────────────────────────────────────────────────────────────
  if [ "$UPDATE_ONLY" = false ] && [ "$LAMBDA_ONLY" = false ]; then

    # Step 2: Security Group
    step_create_security_group || {
      error "[2/11] Falha ao criar/verificar Security Group."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM e tente novamente.${NC}"
      exit 1
    }

    # Step 3: IAM Role + Instance Profile
    step_create_iam_role || {
      error "[3/11] Falha ao criar/verificar IAM Role."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (iam:CreateRole, iam:PutRolePolicy) e tente novamente.${NC}"
      exit 1
    }

    # Step 4: Key Pair
    step_create_key_pair || {
      error "[4/11] Falha ao criar/verificar Key Pair."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:CreateKeyPair) e tente novamente.${NC}"
      exit 1
    }

    # Step 5: Provisionar EC2
    step_provision_ec2 || {
      error "[5/11] Falha ao provisionar instância EC2."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:RunInstances), limites da conta e tente novamente.${NC}"
      exit 1
    }

    # Step 6: Elastic IP
    step_allocate_eip || {
      error "[6/11] Falha ao alocar/associar Elastic IP."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ec2:AllocateAddress, ec2:AssociateAddress) e tente novamente.${NC}"
      exit 1
    }

  else
    if [ "$LAMBDA_ONLY" = false ]; then
      info "Pulando steps 2-6 (infraestrutura) - modo --update-only"
    else
      info "Pulando steps 2-6 (infraestrutura) - modo --lambda-only"
    fi
    echo ""
  fi

  # ─────────────────────────────────────────────────────────────────────────
  # Steps 7-9: Configuração e deploy remoto (skip se --lambda-only)
  # ─────────────────────────────────────────────────────────────────────────
  if [ "$LAMBDA_ONLY" = false ]; then

    # Step 7: Parameter Store
    step_configure_parameters || {
      error "[7/11] Falha ao configurar Parameter Store."
      echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (ssm:PutParameter, ssm:GetParameter) e tente novamente.${NC}"
      exit 1
    }

    # Step 8: Copiar arquivos para EC2
    step_copy_files || {
      error "[8/11] Falha ao copiar arquivos para EC2."
      echo -e "    ${YELLOW}AÇÃO: Verifique conectividade SSH, arquivo .pem e Elastic IP, e tente novamente.${NC}"
      exit 1
    }

    # Step 9: Deploy remoto
    step_deploy_remote || {
      error "[9/11] Falha ao executar deploy remoto no EC2."
      echo -e "    ${YELLOW}AÇÃO: Conecte via SSH para debug e verifique logs dos containers.${NC}"
      exit 1
    }

  else
    info "Pulando steps 7-9 (configuração e deploy remoto) - modo --lambda-only"
    echo ""
  fi

  # ─────────────────────────────────────────────────────────────────────────
  # Step 10: Atualizar Lambda (executado em TODOS os modos)
  # ─────────────────────────────────────────────────────────────────────────
  step_update_lambda || {
    error "[10/11] Falha ao atualizar Lambda."
    echo -e "    ${YELLOW}AÇÃO: Verifique permissões IAM (lambda:UpdateFunctionCode, lambda:UpdateFunctionConfiguration) e tente novamente.${NC}"
    exit 1
  }

  # ─────────────────────────────────────────────────────────────────────────
  # Step 11: Validação final (skip se --lambda-only)
  # ─────────────────────────────────────────────────────────────────────────
  if [ "$LAMBDA_ONLY" = false ]; then

    step_validate || {
      error "[11/11] Falha na validação final."
      echo -e "    ${YELLOW}AÇÃO: Verifique se todos os serviços estão rodando e o health check está acessível.${NC}"
      exit 1
    }

  else
    info "Pulando step 11 (validação) - modo --lambda-only"
    echo ""
    success "Lambda atualizada com sucesso no modo --lambda-only!"
    echo ""
  fi
}

main "$@"
