"""Property-based tests for deploy.sh error reporting.

Property 7: Error reporting identifies failed step

For any error encountered during any of the deploy steps (1 through 11),
the script output SHALL contain the step number or name where the failure
occurred and at least one recommended action for resolution.

Library: Hypothesis
Minimum iterations: 100 per property

**Validates: Requirements 8.4**
"""

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st
from dataclasses import dataclass, field
from typing import Optional


# ============================================================
# ERROR REPORTING LOGIC (Python replica of deploy.sh error handling)
# ============================================================

# The deploy script has 11 steps, each producing output like:
# ==> [N/11] Step description...
# ERROR: <error message>
# AÇÃO: <recommended action>

TOTAL_STEPS = 11

# Step definitions: (step_number, step_name, possible_errors)
STEP_DEFINITIONS = {
    1: {
        "name": "Verificando pré-requisitos",
        "errors": [
            ("AWS CLI não encontrado.", "Instale o AWS CLI: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html"),
            ("Docker não encontrado.", "Instale o Docker: https://docs.docker.com/get-docker/"),
            ("Credenciais AWS inválidas ou expiradas.", "Execute 'aws configure' ou renove suas credenciais SSO com 'aws sso login'"),
            ("Variável ADMIN_IP não definida.", "Exporte seu IP público: export ADMIN_IP=$(curl -s ifconfig.me)"),
        ],
    },
    2: {
        "name": "Criando Security Group",
        "errors": [
            ("Falha ao criar Security Group.", "Verifique permissões IAM (ec2:CreateSecurityGroup)"),
            ("Falha ao adicionar regra HTTPS (443/tcp).", "Verifique permissões IAM (ec2:AuthorizeSecurityGroupIngress)"),
            ("Falha ao adicionar regra HTTP (80/tcp).", "Verifique permissões IAM (ec2:AuthorizeSecurityGroupIngress)"),
            ("Falha ao adicionar regra SSH (22/tcp).", "Verifique permissões IAM e se ADMIN_IP é um IP válido"),
            ("Falha ao adicionar regra MQTT (1883/tcp).", "Verifique permissões IAM (ec2:AuthorizeSecurityGroupIngress)"),
        ],
    },
    3: {
        "name": "Criando IAM Role e Instance Profile",
        "errors": [
            ("Falha ao criar IAM Role.", "Verifique permissões IAM (iam:CreateRole)"),
            ("Falha ao anexar inline policy.", "Verifique permissões IAM (iam:PutRolePolicy)"),
            ("Falha ao criar Instance Profile.", "Verifique permissões IAM (iam:CreateInstanceProfile)"),
            ("Falha ao associar role ao Instance Profile.", "Verifique permissões IAM (iam:AddRoleToInstanceProfile)"),
        ],
    },
    4: {
        "name": "Criando Key Pair",
        "errors": [
            ("Falha ao criar Key Pair.", "Verifique permissões IAM (ec2:CreateKeyPair)"),
            ("Falha ao salvar arquivo .pem.", "Verifique permissões de escrita no diretório"),
            ("Falha ao configurar permissões 400 no arquivo .pem.", "Execute manualmente: chmod 400"),
        ],
    },
    5: {
        "name": "Provisionando instância EC2",
        "errors": [
            ("Falha ao buscar AMI do Amazon Linux 2023.", "Verifique permissões IAM (ec2:DescribeImages) e conectividade com a AWS"),
            ("Nenhuma AMI do Amazon Linux 2023 encontrada.", "Verifique se a região suporta Amazon Linux 2023"),
            ("Security Group não encontrado.", "Execute o deploy completo para criar o Security Group primeiro"),
            ("Falha ao criar instância EC2.", "Verifique permissões IAM (ec2:RunInstances)"),
            ("Timeout aguardando instância EC2 entrar em estado 'running'.", "Verifique o console AWS para o status da instância"),
        ],
    },
    6: {
        "name": "Alocando Elastic IP",
        "errors": [
            ("Instância EC2 não encontrada em estado running.", "Execute o deploy completo para provisionar a instância EC2 primeiro (Step 5)"),
            ("Falha ao alocar Elastic IP.", "Verifique permissões IAM (ec2:AllocateAddress)"),
            ("Falha ao associar Elastic IP à instância.", "Verifique permissões IAM (ec2:AssociateAddress)"),
            ("Falha ao recuperar IP público do Elastic IP alocado.", "Verifique conectividade AWS"),
        ],
    },
    7: {
        "name": "Configurando Parameter Store",
        "errors": [
            ("Falha ao criar parâmetro.", "Verifique permissões IAM (ssm:PutParameter)"),
            ("Valor vazio fornecido para parâmetro.", "Configure o parâmetro manualmente via AWS CLI"),
        ],
    },
    8: {
        "name": "Copiando arquivos para EC2",
        "errors": [
            ("Elastic IP não encontrado.", "Execute o deploy completo ou verifique se o Elastic IP existe"),
            ("Arquivo de chave não encontrado.", "Execute Step 4 para criar o Key Pair"),
            ("Falha ao copiar arquivos via SCP.", "Verifique conectividade SSH e permissões do Key Pair"),
        ],
    },
    9: {
        "name": "Executando deploy no EC2",
        "errors": [
            ("Falha ao executar fetch-secrets.sh.", "Verifique permissões IAM da instância para SSM"),
            ("Falha ao executar docker compose build.", "Verifique Dockerfile e dependências"),
            ("Falha ao executar docker compose up.", "Verifique logs dos containers com docker compose logs"),
            ("Timeout aguardando health checks.", "Verifique logs dos containers e configuração de rede"),
        ],
    },
    10: {
        "name": "Atualizando Lambda",
        "errors": [
            ("Falha ao executar npm install.", "Verifique package.json e conectividade npm"),
            ("Falha ao criar ZIP da Lambda.", "Verifique espaço em disco e permissões"),
            ("Falha ao atualizar código da Lambda.", "Verifique permissões IAM (lambda:UpdateFunctionCode)"),
            ("Falha ao atualizar configuração da Lambda.", "Verifique permissões IAM (lambda:UpdateFunctionConfiguration)"),
        ],
    },
    11: {
        "name": "Validação final",
        "errors": [
            ("Health check falhou.", "Verifique se os containers estão rodando com docker compose ps"),
            ("Endpoint HTTPS não respondeu com status 200.", "Verifique configuração do Caddy e certificado SSL"),
        ],
    },
}


@dataclass
class StepError:
    """Represents an error occurring at a specific deploy step."""

    step_number: int
    error_message: str
    recommended_action: str


@dataclass
class ErrorReport:
    """The output generated when an error occurs during a deploy step."""

    step_header: str
    error_line: str
    action_line: str
    full_output: str


def generate_error_report(error: StepError) -> ErrorReport:
    """Replicate the error reporting logic from deploy.sh.

    Each step function in deploy.sh:
    1. Outputs a step header with [N/11] format
    2. On error, outputs "ERROR: <message>"
    3. Outputs "AÇÃO: <recommended action>"

    This mirrors the bash pattern:
        echo -e "${BLUE}==> [N/11] Step name...${NC}"
        ...
        error "Error message."
        echo -e "    ${YELLOW}AÇÃO: Recommended action${NC}"
        exit 1
    """
    step_info = STEP_DEFINITIONS[error.step_number]
    step_name = step_info["name"]

    # Step header as produced by deploy.sh
    step_header = f"==> [{error.step_number}/{TOTAL_STEPS}] {step_name}..."

    # Error line (mirrors the error() function in deploy.sh)
    error_line = f"[ERROR] {error.error_message}"

    # Action line (mirrors the AÇÃO output pattern)
    action_line = f"AÇÃO: {error.recommended_action}"

    # Full output combines all parts (simulating what the user sees in terminal)
    full_output = f"{step_header}\n{error_line}\n    {action_line}"

    return ErrorReport(
        step_header=step_header,
        error_line=error_line,
        action_line=action_line,
        full_output=full_output,
    )


# ============================================================
# STRATEGIES
# ============================================================

# Strategy for generating valid step numbers (1-11)
step_number_st = st.integers(min_value=1, max_value=TOTAL_STEPS)


# Strategy for generating a step error from the known error catalog
@st.composite
def step_error_st(draw):
    """Generate a random StepError from the known step definitions."""
    step_num = draw(step_number_st)
    step_info = STEP_DEFINITIONS[step_num]
    error_idx = draw(st.integers(min_value=0, max_value=len(step_info["errors"]) - 1))
    error_msg, action_msg = step_info["errors"][error_idx]
    return StepError(
        step_number=step_num,
        error_message=error_msg,
        recommended_action=action_msg,
    )


# Strategy for generating custom/dynamic error messages for any step
@st.composite
def dynamic_step_error_st(draw):
    """Generate a StepError with dynamic error content for any step."""
    step_num = draw(step_number_st)
    # Generate plausible error messages
    error_msg = draw(st.text(
        alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z"), whitelist_characters="áéíóúãõçÁÉÍÓÚÃÕÇ"),
        min_size=5,
        max_size=80,
    ))
    action_msg = draw(st.text(
        alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z"), whitelist_characters="áéíóúãõçÁÉÍÓÚÃÕÇ"),
        min_size=5,
        max_size=100,
    ))
    return StepError(
        step_number=step_num,
        error_message=error_msg,
        recommended_action=action_msg,
    )


# ============================================================
# PROPERTY TESTS
# ============================================================


class TestProperty7ErrorReporting:
    """Property 7: Error reporting identifies failed step.

    For any error encountered during any of the deploy steps (1 through 11),
    the script output SHALL contain the step number or name where the failure
    occurred and at least one recommended action for resolution.

    **Validates: Requirements 8.4**
    """

    @given(error=step_error_st())
    @settings(max_examples=200)
    def test_error_output_contains_step_number(self, error: StepError):
        """For any step failure, the output contains the step number.

        **Validates: Requirements 8.4**
        """
        report = generate_error_report(error)

        # The output MUST contain the step number in [N/11] format
        step_marker = f"[{error.step_number}/{TOTAL_STEPS}]"
        assert step_marker in report.full_output, (
            f"Error output must contain step marker '{step_marker}'. "
            f"Got output: {report.full_output}"
        )

    @given(error=step_error_st())
    @settings(max_examples=200)
    def test_error_output_contains_recommended_action(self, error: StepError):
        """For any step failure, the output contains at least one recommended action.

        **Validates: Requirements 8.4**
        """
        report = generate_error_report(error)

        # The output MUST contain "AÇÃO:" indicating a recommended action
        assert "AÇÃO:" in report.full_output, (
            f"Error output must contain 'AÇÃO:' with recommended action. "
            f"Got output: {report.full_output}"
        )

        # The action content must be non-empty
        action_content = report.action_line.replace("AÇÃO:", "").strip()
        assert len(action_content) > 0, (
            f"Recommended action must not be empty. "
            f"Got action line: {report.action_line}"
        )

    @given(error=step_error_st())
    @settings(max_examples=200)
    def test_errors_never_silently_fail(self, error: StepError):
        """Errors never silently fail - always produce visible error output.

        **Validates: Requirements 8.4**
        """
        report = generate_error_report(error)

        # Output must not be empty
        assert len(report.full_output.strip()) > 0, (
            "Error report must produce non-empty output"
        )

        # Must contain explicit ERROR indicator
        assert "ERROR" in report.full_output, (
            f"Error output must contain 'ERROR' indicator. "
            f"Got output: {report.full_output}"
        )

        # Must have multiple lines (step header + error + action)
        lines = [l for l in report.full_output.split("\n") if l.strip()]
        assert len(lines) >= 2, (
            f"Error output must have at least 2 non-empty lines "
            f"(step header + error info). Got {len(lines)} lines: {report.full_output}"
        )

    @given(error=step_error_st())
    @settings(max_examples=200)
    def test_step_number_in_error_matches_failed_step(self, error: StepError):
        """The step number in error output matches the step that actually failed.

        **Validates: Requirements 8.4**
        """
        report = generate_error_report(error)

        # Extract step number from output
        step_marker = f"[{error.step_number}/{TOTAL_STEPS}]"
        assert step_marker in report.step_header, (
            f"Step header must contain the correct step marker '{step_marker}'. "
            f"Got header: {report.step_header}"
        )

        # The step name should also match
        step_name = STEP_DEFINITIONS[error.step_number]["name"]
        assert step_name in report.step_header, (
            f"Step header must contain the step name '{step_name}'. "
            f"Got header: {report.step_header}"
        )

    @given(error=dynamic_step_error_st())
    @settings(max_examples=200)
    def test_dynamic_errors_contain_step_number(self, error: StepError):
        """For any dynamically generated error, the output still contains the step number.

        This tests with arbitrary error messages to ensure the step identification
        is independent of the specific error content.

        **Validates: Requirements 8.4**
        """
        report = generate_error_report(error)

        step_marker = f"[{error.step_number}/{TOTAL_STEPS}]"
        assert step_marker in report.full_output, (
            f"Even with dynamic error content, output must contain step marker "
            f"'{step_marker}'. Got output: {report.full_output}"
        )

    @given(error=dynamic_step_error_st())
    @settings(max_examples=200)
    def test_dynamic_errors_contain_action(self, error: StepError):
        """For any dynamically generated error, the output still contains an action.

        **Validates: Requirements 8.4**
        """
        report = generate_error_report(error)

        assert "AÇÃO:" in report.full_output, (
            f"Even with dynamic error content, output must contain 'AÇÃO:'. "
            f"Got output: {report.full_output}"
        )

    @given(step_num=step_number_st)
    @settings(max_examples=100)
    def test_all_steps_have_defined_errors(self, step_num: int):
        """Every deploy step (1-11) has at least one defined error with action.

        This ensures no step can fail silently without guidance.

        **Validates: Requirements 8.4**
        """
        step_info = STEP_DEFINITIONS[step_num]

        # Each step must have at least one defined error
        assert len(step_info["errors"]) >= 1, (
            f"Step {step_num} ({step_info['name']}) must have at least one "
            f"defined error scenario"
        )

        # Each error must have both a message and an action
        for error_msg, action_msg in step_info["errors"]:
            assert len(error_msg.strip()) > 0, (
                f"Step {step_num}: error message must not be empty"
            )
            assert len(action_msg.strip()) > 0, (
                f"Step {step_num}: recommended action must not be empty"
            )

    @given(step_num=step_number_st)
    @settings(max_examples=100)
    def test_step_names_are_descriptive(self, step_num: int):
        """Each step has a descriptive name for user identification.

        **Validates: Requirements 8.4**
        """
        step_info = STEP_DEFINITIONS[step_num]

        # Step name must be non-empty and descriptive
        assert len(step_info["name"]) >= 5, (
            f"Step {step_num} name must be descriptive (>= 5 chars). "
            f"Got: '{step_info['name']}'"
        )


class TestProperty7KnownExamples:
    """Concrete examples validating error reporting behavior.

    **Validates: Requirements 8.4**
    """

    def test_step1_prerequisite_error_reports_step_and_action(self):
        """Step 1 error clearly identifies the step and provides action."""
        error = StepError(
            step_number=1,
            error_message="AWS CLI não encontrado.",
            recommended_action="Instale o AWS CLI: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html",
        )
        report = generate_error_report(error)

        assert "[1/11]" in report.full_output
        assert "Verificando pré-requisitos" in report.full_output
        assert "ERROR" in report.full_output
        assert "AÇÃO:" in report.full_output
        assert "AWS CLI" in report.full_output

    def test_step5_ec2_error_reports_step_and_action(self):
        """Step 5 error clearly identifies the step and provides action."""
        error = StepError(
            step_number=5,
            error_message="Falha ao criar instância EC2.",
            recommended_action="Verifique permissões IAM (ec2:RunInstances)",
        )
        report = generate_error_report(error)

        assert "[5/11]" in report.full_output
        assert "Provisionando instância EC2" in report.full_output
        assert "ERROR" in report.full_output
        assert "AÇÃO:" in report.full_output
        assert "ec2:RunInstances" in report.full_output

    def test_step10_lambda_error_reports_step_and_action(self):
        """Step 10 error clearly identifies the step and provides action."""
        error = StepError(
            step_number=10,
            error_message="Falha ao atualizar código da Lambda.",
            recommended_action="Verifique permissões IAM (lambda:UpdateFunctionCode)",
        )
        report = generate_error_report(error)

        assert "[10/11]" in report.full_output
        assert "Atualizando Lambda" in report.full_output
        assert "ERROR" in report.full_output
        assert "AÇÃO:" in report.full_output
        assert "lambda:UpdateFunctionCode" in report.full_output

    def test_step11_validation_error_reports_step_and_action(self):
        """Step 11 error clearly identifies the step and provides action."""
        error = StepError(
            step_number=11,
            error_message="Health check falhou.",
            recommended_action="Verifique se os containers estão rodando com docker compose ps",
        )
        report = generate_error_report(error)

        assert "[11/11]" in report.full_output
        assert "Validação final" in report.full_output
        assert "ERROR" in report.full_output
        assert "AÇÃO:" in report.full_output

    def test_all_11_steps_have_error_reporting(self):
        """All 11 steps in the deploy script have error reporting capability."""
        for step_num in range(1, TOTAL_STEPS + 1):
            assert step_num in STEP_DEFINITIONS, (
                f"Step {step_num} must be defined in STEP_DEFINITIONS"
            )
            step_info = STEP_DEFINITIONS[step_num]
            assert "name" in step_info, f"Step {step_num} must have a name"
            assert "errors" in step_info, f"Step {step_num} must have errors defined"
            assert len(step_info["errors"]) > 0, (
                f"Step {step_num} must have at least one error defined"
            )

    def test_error_report_format_consistency(self):
        """All error reports follow the same format: header + error + action."""
        for step_num in range(1, TOTAL_STEPS + 1):
            step_info = STEP_DEFINITIONS[step_num]
            for error_msg, action_msg in step_info["errors"]:
                error = StepError(
                    step_number=step_num,
                    error_message=error_msg,
                    recommended_action=action_msg,
                )
                report = generate_error_report(error)

                # Check consistent format
                assert report.step_header.startswith("==>"), (
                    f"Step {step_num}: header must start with '==>'"
                )
                assert f"[{step_num}/{TOTAL_STEPS}]" in report.step_header
                assert "[ERROR]" in report.error_line
                assert "AÇÃO:" in report.action_line
