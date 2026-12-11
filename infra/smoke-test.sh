#!/bin/bash
###############################################################################
# smoke-test.sh - Testes de integração (smoke tests) pós-deploy
#
# Verifica se o ambiente deployado está funcionando corretamente:
#   - SSH acessível
#   - Docker rodando na instância
#   - Containers saudáveis
#   - HTTPS respondendo (health check)
#   - Lambda configurada
#
# Uso:
#   ./smoke-test.sh <elastic-ip>
#   ELASTIC_IP=x.x.x.x ./smoke-test.sh
#   ADMIN_IP=$(curl -s ifconfig.me) ./smoke-test.sh <elastic-ip>
#
# Variáveis de ambiente:
#   ELASTIC_IP           - IP da instância EC2 (ou passar como argumento)
#   AWS_REGION           - Região AWS (default: us-east-1)
#   KEY_NAME             - Nome do key pair (default: hermione-prod-key)
#   LAMBDA_FUNCTION_NAME - Nome da função Lambda (default: hermione-alexa-skill)
#   SSH_TIMEOUT          - Timeout SSH em segundos (default: 10)
#
# Validates: Requirements 7.2, 8.5
###############################################################################

# =============================================================================
# Cores para output
# =============================================================================
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# =============================================================================
# Configuração
# =============================================================================
AWS_REGION="${AWS_REGION:-us-east-1}"
KEY_NAME="${KEY_NAME:-hermione-prod-key}"
LAMBDA_FUNCTION_NAME="${LAMBDA_FUNCTION_NAME:-hermione-alexa-skill}"
SSH_TIMEOUT="${SSH_TIMEOUT:-10}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KEY_FILE="${SCRIPT_DIR}/${KEY_NAME}.pem"

# Aceitar IP como argumento ou variável de ambiente
if [ -n "$1" ]; then
  ELASTIC_IP="$1"
fi

if [ -z "$ELASTIC_IP" ]; then
  echo -e "${RED}ERROR: ELASTIC_IP não definido.${NC}"
  echo ""
  echo "Uso:"
  echo "  ./smoke-test.sh <elastic-ip>"
  echo "  ELASTIC_IP=x.x.x.x ./smoke-test.sh"
  exit 1
fi

# =============================================================================
# Contadores de resultado
# =============================================================================
TOTAL=0
PASSED=0
FAILED=0
RESULTS=()

# =============================================================================
# Funções auxiliares
# =============================================================================
check_pass() {
  local name="$1"
  TOTAL=$((TOTAL + 1))
  PASSED=$((PASSED + 1))
  RESULTS+=("${GREEN}✓ PASS${NC} - $name")
  echo -e "  ${GREEN}✓ PASS${NC} - $name"
}

check_fail() {
  local name="$1"
  local detail="$2"
  TOTAL=$((TOTAL + 1))
  FAILED=$((FAILED + 1))
  RESULTS+=("${RED}✗ FAIL${NC} - $name${detail:+ ($detail)}")
  echo -e "  ${RED}✗ FAIL${NC} - $name${detail:+ ($detail)}"
}

ssh_cmd() {
  ssh -i "$KEY_FILE" \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o ConnectTimeout="$SSH_TIMEOUT" \
    -o LogLevel=ERROR \
    "ec2-user@${ELASTIC_IP}" "$@" 2>/dev/null
}

# =============================================================================
# Smoke Tests
# =============================================================================
echo ""
echo -e "${BLUE}══════════════════════════════════════════════════════════════${NC}"
echo -e "${BLUE}  Hermione - Smoke Tests                                     ${NC}"
echo -e "${BLUE}══════════════════════════════════════════════════════════════${NC}"
echo ""
echo -e "  Target: ${CYAN}${ELASTIC_IP}${NC}"
echo -e "  Region: ${CYAN}${AWS_REGION}${NC}"
echo -e "  Key:    ${CYAN}${KEY_FILE}${NC}"
echo ""
echo -e "${BLUE}──────────────────────────────────────────────────────────────${NC}"

# ---------------------------------------------------------------------------
# Test 1: SSH acessível
# ---------------------------------------------------------------------------
echo ""
echo -e "${YELLOW}[1/5] Verificando acesso SSH...${NC}"

if ssh_cmd "echo ok" | grep -q "ok"; then
  check_pass "SSH acessível na porta 22"
else
  check_fail "SSH acessível na porta 22" "Timeout ou conexão recusada"
fi

# ---------------------------------------------------------------------------
# Test 2: Docker rodando
# ---------------------------------------------------------------------------
echo ""
echo -e "${YELLOW}[2/5] Verificando Docker...${NC}"

docker_output=$(ssh_cmd "docker info --format '{{.ServerVersion}}'" 2>/dev/null)
if [ -n "$docker_output" ] && [ "$docker_output" != "" ]; then
  check_pass "Docker rodando (versão: $docker_output)"
else
  check_fail "Docker rodando" "docker info falhou ou Docker não instalado"
fi

# ---------------------------------------------------------------------------
# Test 3: Containers saudáveis
# ---------------------------------------------------------------------------
echo ""
echo -e "${YELLOW}[3/5] Verificando containers...${NC}"

containers_output=$(ssh_cmd "cd /opt/hermione && docker compose -f docker-compose.prod.yml ps --format '{{.Name}}|{{.Status}}'" 2>/dev/null)

if [ -z "$containers_output" ]; then
  check_fail "Containers rodando" "Nenhum container encontrado ou docker compose falhou"
else
  all_healthy=true
  while IFS= read -r line; do
    container_name=$(echo "$line" | cut -d'|' -f1)
    container_status=$(echo "$line" | cut -d'|' -f2)

    # Verificar se o container está Up e healthy
    if echo "$container_status" | grep -qi "up"; then
      if echo "$container_status" | grep -qi "unhealthy"; then
        check_fail "Container $container_name" "unhealthy"
        all_healthy=false
      else
        check_pass "Container $container_name está rodando"
      fi
    else
      check_fail "Container $container_name" "não está rodando (status: $container_status)"
      all_healthy=false
    fi
  done <<< "$containers_output"

  if [ "$all_healthy" = true ] && [ -n "$containers_output" ]; then
    echo -e "  ${GREEN}  → Todos os containers estão saudáveis${NC}"
  fi
fi

# ---------------------------------------------------------------------------
# Test 4: HTTPS respondendo (health check)
# ---------------------------------------------------------------------------
echo ""
echo -e "${YELLOW}[4/5] Verificando HTTPS endpoint...${NC}"

http_code=$(curl -s -o /dev/null -w "%{http_code}" \
  --insecure \
  --connect-timeout 10 \
  --max-time 15 \
  "https://${ELASTIC_IP}/health" 2>/dev/null)

if [ "$http_code" = "200" ]; then
  check_pass "HTTPS respondendo com 200 em /health"

  # Tentar obter detalhes do health check
  health_body=$(curl -s --insecure --max-time 10 "https://${ELASTIC_IP}/health" 2>/dev/null)
  if echo "$health_body" | grep -qi "healthy"; then
    echo -e "  ${GREEN}  → Status: healthy${NC}"
  fi
else
  check_fail "HTTPS respondendo em /health" "HTTP status: $http_code"
fi

# ---------------------------------------------------------------------------
# Test 5: Lambda configurada
# ---------------------------------------------------------------------------
echo ""
echo -e "${YELLOW}[5/5] Verificando Lambda...${NC}"

lambda_output=$(aws lambda get-function \
  --function-name "$LAMBDA_FUNCTION_NAME" \
  --region "$AWS_REGION" \
  --query "Configuration.{State:State,LastModified:LastModified,Environment:Environment.Variables.HERMIONE_API_URL}" \
  --output json 2>/dev/null)

if [ $? -eq 0 ] && [ -n "$lambda_output" ]; then
  lambda_state=$(echo "$lambda_output" | grep -o '"State": *"[^"]*"' | cut -d'"' -f4)
  lambda_url=$(echo "$lambda_output" | grep -o '"Environment": *"[^"]*"' | cut -d'"' -f4)

  if [ "$lambda_state" = "Active" ]; then
    check_pass "Lambda '$LAMBDA_FUNCTION_NAME' está ativa"
  else
    check_fail "Lambda '$LAMBDA_FUNCTION_NAME'" "Estado: ${lambda_state:-desconhecido}"
  fi

  if [ -n "$lambda_url" ] && echo "$lambda_url" | grep -q "$ELASTIC_IP"; then
    check_pass "Lambda apontando para o Elastic IP correto"
  elif [ -n "$lambda_url" ]; then
    check_fail "Lambda URL" "URL não contém o Elastic IP esperado: $lambda_url"
  else
    echo -e "  ${YELLOW}  ⚠ Não foi possível verificar HERMIONE_API_URL${NC}"
  fi
else
  check_fail "Lambda '$LAMBDA_FUNCTION_NAME' configurada" "Função não encontrada ou sem permissão"
fi

# =============================================================================
# Resumo final
# =============================================================================
echo ""
echo -e "${BLUE}══════════════════════════════════════════════════════════════${NC}"
echo -e "${BLUE}  Resumo dos Smoke Tests                                     ${NC}"
echo -e "${BLUE}══════════════════════════════════════════════════════════════${NC}"
echo ""

for result in "${RESULTS[@]}"; do
  echo -e "  $result"
done

echo ""
echo -e "${BLUE}──────────────────────────────────────────────────────────────${NC}"

if [ "$FAILED" -eq 0 ]; then
  echo -e "  ${GREEN}✓ TODOS OS TESTES PASSARAM ($PASSED/$TOTAL)${NC}"
  echo ""
  echo -e "${BLUE}══════════════════════════════════════════════════════════════${NC}"
  echo ""
  exit 0
else
  echo -e "  ${RED}✗ $FAILED TESTE(S) FALHARAM${NC} | ${GREEN}$PASSED passaram${NC} | Total: $TOTAL"
  echo ""
  echo -e "${BLUE}══════════════════════════════════════════════════════════════${NC}"
  echo ""
  exit 1
fi
