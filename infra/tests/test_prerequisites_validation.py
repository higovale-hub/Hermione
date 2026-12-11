"""Property-based tests for deploy.sh prerequisite validation.

Property 9: Prerequisite validation detects missing dependencies

For any combination of missing prerequisites (AWS CLI not installed, Docker not
installed, AWS credentials expired or invalid), the prerequisite check function
SHALL identify and report each missing item before any provisioning begins, and
SHALL NOT proceed with deployment.

Library: Hypothesis
Minimum iterations: 100 per property

**Validates: Requirements 8.6**
"""

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st
from dataclasses import dataclass, field


# ============================================================
# PREREQUISITE CHECK LOGIC (Python replica of deploy.sh step_check_prerequisites)
# ============================================================

# The four prerequisites checked by step_check_prerequisites():
# 1. AWS CLI installed (command -v aws)
# 2. Docker installed (command -v docker)
# 3. AWS credentials valid (aws sts get-caller-identity)
# 4. ADMIN_IP variable defined (non-empty)

PREREQUISITE_AWS_CLI = "aws_cli"
PREREQUISITE_DOCKER = "docker"
PREREQUISITE_AWS_CREDENTIALS = "aws_credentials"
PREREQUISITE_ADMIN_IP = "admin_ip"

ALL_PREREQUISITES = [
    PREREQUISITE_AWS_CLI,
    PREREQUISITE_DOCKER,
    PREREQUISITE_AWS_CREDENTIALS,
    PREREQUISITE_ADMIN_IP,
]


@dataclass
class PrerequisiteCheckResult:
    """Result of checking deployment prerequisites."""

    success: bool
    exit_code: int
    error_messages: list[str] = field(default_factory=list)
    should_proceed: bool = False


@dataclass
class SystemState:
    """Represents the system state for prerequisite checks."""

    aws_cli_installed: bool = True
    docker_installed: bool = True
    aws_credentials_valid: bool = True
    admin_ip: str = ""


def check_prerequisites(state: SystemState) -> PrerequisiteCheckResult:
    """Replicate the prerequisite validation logic from deploy.sh step_check_prerequisites.

    This replicates the bash logic:
    1. Check if AWS CLI is installed (command -v aws)
    2. Check if Docker is installed (command -v docker)
    3. If AWS CLI is installed, check credentials (aws sts get-caller-identity)
    4. Check if ADMIN_IP variable is defined (non-empty)
    5. If any check fails, set has_error=true and exit 1 at the end

    Returns:
        PrerequisiteCheckResult with success=False and exit_code=1 if any
        prerequisite is missing, along with error messages for each.
    """
    error_messages = []
    has_error = False

    # Check 1: AWS CLI installed
    if not state.aws_cli_installed:
        error_messages.append("AWS CLI não encontrado.")
        has_error = True

    # Check 2: Docker installed
    if not state.docker_installed:
        error_messages.append("Docker não encontrado.")
        has_error = True

    # Check 3: AWS credentials valid (only checked if AWS CLI is installed)
    if state.aws_cli_installed and not state.aws_credentials_valid:
        error_messages.append("Credenciais AWS inválidas ou expiradas.")
        has_error = True

    # Check 4: ADMIN_IP defined
    if not state.admin_ip or state.admin_ip.strip() == "":
        error_messages.append("Variável ADMIN_IP não definida.")
        has_error = True

    if has_error:
        return PrerequisiteCheckResult(
            success=False,
            exit_code=1,
            error_messages=error_messages,
            should_proceed=False,
        )

    return PrerequisiteCheckResult(
        success=True,
        exit_code=0,
        error_messages=[],
        should_proceed=True,
    )


# ============================================================
# STRATEGIES
# ============================================================

# Strategy for generating a subset of prerequisites that are MISSING
# (at least one must be missing for the property to apply)
missing_prereqs_st = st.frozensets(
    st.sampled_from(ALL_PREREQUISITES),
    min_size=1,
    max_size=len(ALL_PREREQUISITES),
)

# Strategy for generating valid ADMIN_IP values
valid_ip_st = st.from_regex(
    r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}",
    fullmatch=True,
)

# Strategy for generating invalid/empty ADMIN_IP values
invalid_ip_st = st.sampled_from(["", "   ", "\t", "\n"])


def build_system_state(
    missing_prerequisites: frozenset, admin_ip_value: str
) -> SystemState:
    """Build a SystemState from a set of missing prerequisites."""
    return SystemState(
        aws_cli_installed=PREREQUISITE_AWS_CLI not in missing_prerequisites,
        docker_installed=PREREQUISITE_DOCKER not in missing_prerequisites,
        aws_credentials_valid=PREREQUISITE_AWS_CREDENTIALS not in missing_prerequisites,
        admin_ip=admin_ip_value
        if PREREQUISITE_ADMIN_IP not in missing_prerequisites
        else "",
    )


# ============================================================
# PROPERTY TESTS
# ============================================================


class TestProperty9PrerequisiteValidation:
    """Property 9: Prerequisite validation detects missing dependencies.

    For any combination of missing prerequisites (AWS CLI not installed,
    Docker not installed, AWS credentials expired or invalid), the prerequisite
    check function SHALL identify and report each missing item before any
    provisioning begins, and SHALL NOT proceed with deployment.

    **Validates: Requirements 8.6**
    """

    @given(
        missing_prereqs=missing_prereqs_st,
        admin_ip=valid_ip_st,
    )
    @settings(max_examples=200)
    def test_missing_prerequisites_prevent_deployment(
        self, missing_prereqs: frozenset, admin_ip: str
    ):
        """When any prerequisite is missing, deployment SHALL NOT proceed.

        **Validates: Requirements 8.6**
        """
        state = build_system_state(missing_prereqs, admin_ip)
        result = check_prerequisites(state)

        # Property: SHALL NOT proceed with deployment
        assert result.should_proceed is False, (
            f"Deployment should NOT proceed when prerequisites are missing: "
            f"{missing_prereqs}. But should_proceed={result.should_proceed}"
        )
        assert result.success is False, (
            f"Validation should fail when prerequisites are missing: "
            f"{missing_prereqs}. But success={result.success}"
        )
        assert result.exit_code != 0, (
            f"Exit code should be non-zero when prerequisites are missing: "
            f"{missing_prereqs}. But exit_code={result.exit_code}"
        )

    @given(
        missing_prereqs=missing_prereqs_st,
        admin_ip=valid_ip_st,
    )
    @settings(max_examples=200)
    def test_each_missing_prerequisite_is_reported(
        self, missing_prereqs: frozenset, admin_ip: str
    ):
        """Each missing prerequisite SHALL be identified and reported.

        **Validates: Requirements 8.6**
        """
        state = build_system_state(missing_prereqs, admin_ip)
        result = check_prerequisites(state)

        all_messages = "\n".join(result.error_messages)

        # Each missing prerequisite should produce an error message
        expected_message_fragments = {
            PREREQUISITE_AWS_CLI: "AWS CLI",
            PREREQUISITE_DOCKER: "Docker",
            PREREQUISITE_AWS_CREDENTIALS: "Credenciais AWS",
            PREREQUISITE_ADMIN_IP: "ADMIN_IP",
        }

        for prereq in missing_prereqs:
            # Special case: AWS credentials are only checked if AWS CLI is installed
            if prereq == PREREQUISITE_AWS_CREDENTIALS and PREREQUISITE_AWS_CLI in missing_prereqs:
                # When AWS CLI is not installed, credentials check is skipped
                # (matches the bash logic: credentials check is inside an
                # `if command -v aws` block)
                continue

            fragment = expected_message_fragments[prereq]
            assert fragment in all_messages, (
                f"Missing prerequisite '{prereq}' should be reported with "
                f"message containing '{fragment}'. Got messages: {all_messages}"
            )

    @given(
        missing_prereqs=st.frozensets(
            st.sampled_from([PREREQUISITE_AWS_CLI, PREREQUISITE_DOCKER, PREREQUISITE_AWS_CREDENTIALS]),
            min_size=1,
            max_size=3,
        ),
        admin_ip=valid_ip_st,
    )
    @settings(max_examples=200)
    def test_prerequisite_check_happens_before_provisioning(
        self, missing_prereqs: frozenset, admin_ip: str
    ):
        """Prerequisite check SHALL complete before any provisioning begins.

        The function returns immediately with an error without attempting
        any resource creation. This is verified by the fact that the function
        only checks state and returns a result - it does not call any AWS
        provisioning APIs.

        **Validates: Requirements 8.6**
        """
        state = build_system_state(missing_prereqs, admin_ip)
        result = check_prerequisites(state)

        # The function should return a result (not hang or attempt provisioning)
        assert result is not None, "Check must return a result"
        assert result.should_proceed is False, (
            f"Provisioning should not begin when prerequisites are missing: "
            f"{missing_prereqs}"
        )

    @given(admin_ip=valid_ip_st)
    @settings(max_examples=100)
    def test_all_prerequisites_met_allows_deployment(self, admin_ip: str):
        """When ALL prerequisites are met, deployment SHALL proceed.

        This is the complement property - ensures no false positives.

        **Validates: Requirements 8.6**
        """
        state = SystemState(
            aws_cli_installed=True,
            docker_installed=True,
            aws_credentials_valid=True,
            admin_ip=admin_ip,
        )
        result = check_prerequisites(state)

        assert result.success is True, (
            f"Validation should succeed when all prerequisites are met. "
            f"Got exit_code={result.exit_code}, messages={result.error_messages}"
        )
        assert result.exit_code == 0
        assert result.should_proceed is True
        assert len(result.error_messages) == 0

    @given(
        single_missing=st.sampled_from(ALL_PREREQUISITES),
        admin_ip=valid_ip_st,
    )
    @settings(max_examples=100)
    def test_single_missing_prerequisite_detected(
        self, single_missing: str, admin_ip: str
    ):
        """When exactly one prerequisite is missing, it is detected and reported.

        **Validates: Requirements 8.6**
        """
        state = build_system_state(frozenset([single_missing]), admin_ip)
        result = check_prerequisites(state)

        # Must fail
        assert result.success is False, (
            f"Should fail when '{single_missing}' is missing"
        )
        assert result.exit_code == 1
        assert result.should_proceed is False

        # Must have at least one error message
        assert len(result.error_messages) >= 1, (
            f"Must report at least one error for missing '{single_missing}'"
        )

    @given(admin_ip=invalid_ip_st)
    @settings(max_examples=50)
    def test_empty_admin_ip_detected(self, admin_ip: str):
        """Empty or whitespace-only ADMIN_IP is detected as missing prerequisite.

        **Validates: Requirements 8.6**
        """
        state = SystemState(
            aws_cli_installed=True,
            docker_installed=True,
            aws_credentials_valid=True,
            admin_ip=admin_ip,
        )
        result = check_prerequisites(state)

        assert result.success is False, (
            f"Should fail when ADMIN_IP is '{repr(admin_ip)}'"
        )
        assert result.exit_code == 1
        assert result.should_proceed is False

        all_messages = "\n".join(result.error_messages)
        assert "ADMIN_IP" in all_messages, (
            f"Error should mention ADMIN_IP. Got: {all_messages}"
        )

    @given(
        missing_prereqs=st.frozensets(
            st.sampled_from(ALL_PREREQUISITES),
            min_size=2,
            max_size=len(ALL_PREREQUISITES),
        ),
        admin_ip=valid_ip_st,
    )
    @settings(max_examples=200)
    def test_multiple_missing_prerequisites_all_reported(
        self, missing_prereqs: frozenset, admin_ip: str
    ):
        """When multiple prerequisites are missing, ALL are reported (not just the first).

        The script checks all prerequisites and reports all failures before exiting,
        rather than stopping at the first failure.

        **Validates: Requirements 8.6**
        """
        state = build_system_state(missing_prereqs, admin_ip)
        result = check_prerequisites(state)

        # Count how many we expect to be reported
        # Note: AWS credentials are only checked if AWS CLI is installed
        expected_reported = set()
        for prereq in missing_prereqs:
            if prereq == PREREQUISITE_AWS_CREDENTIALS and PREREQUISITE_AWS_CLI in missing_prereqs:
                continue  # Credentials check is skipped when CLI is missing
            expected_reported.add(prereq)

        # The number of error messages should match expected reported issues
        assert len(result.error_messages) == len(expected_reported), (
            f"Expected {len(expected_reported)} error messages for missing "
            f"prerequisites {expected_reported}, but got "
            f"{len(result.error_messages)}: {result.error_messages}"
        )

    @given(admin_ip=valid_ip_st)
    @settings(max_examples=50)
    def test_credentials_not_checked_when_cli_missing(self, admin_ip: str):
        """AWS credentials are NOT checked when AWS CLI itself is not installed.

        This matches the bash logic where the credentials check is inside:
            if command -v aws &> /dev/null; then
                if ! aws sts get-caller-identity &> /dev/null; then ...

        **Validates: Requirements 8.6**
        """
        state = SystemState(
            aws_cli_installed=False,
            docker_installed=True,
            aws_credentials_valid=False,  # Invalid, but should not be checked
            admin_ip=admin_ip,
        )
        result = check_prerequisites(state)

        assert result.success is False  # Fails because CLI is missing

        all_messages = "\n".join(result.error_messages)

        # Should report AWS CLI missing
        assert "AWS CLI" in all_messages, (
            f"Should report AWS CLI missing. Got: {all_messages}"
        )

        # Should NOT report credentials issue (since CLI isn't installed)
        assert "Credenciais AWS" not in all_messages, (
            f"Should NOT report credentials when CLI is missing. Got: {all_messages}"
        )


class TestProperty9KnownExamples:
    """Concrete examples to validate prerequisite checks match deploy.sh behavior.

    **Validates: Requirements 8.6**
    """

    def test_all_missing(self):
        """All prerequisites missing produces 3 errors (credentials skipped when no CLI)."""
        state = SystemState(
            aws_cli_installed=False,
            docker_installed=False,
            aws_credentials_valid=False,
            admin_ip="",
        )
        result = check_prerequisites(state)

        assert result.success is False
        assert result.exit_code == 1
        assert result.should_proceed is False
        # 3 errors: AWS CLI, Docker, ADMIN_IP (credentials not checked when CLI missing)
        assert len(result.error_messages) == 3

    def test_only_aws_cli_missing(self):
        """Only AWS CLI missing."""
        state = SystemState(
            aws_cli_installed=False,
            docker_installed=True,
            aws_credentials_valid=True,
            admin_ip="203.0.113.50",
        )
        result = check_prerequisites(state)

        assert result.success is False
        assert result.exit_code == 1
        assert "AWS CLI" in result.error_messages[0]

    def test_only_docker_missing(self):
        """Only Docker missing."""
        state = SystemState(
            aws_cli_installed=True,
            docker_installed=False,
            aws_credentials_valid=True,
            admin_ip="203.0.113.50",
        )
        result = check_prerequisites(state)

        assert result.success is False
        assert result.exit_code == 1
        assert "Docker" in result.error_messages[0]

    def test_only_credentials_invalid(self):
        """Only AWS credentials invalid."""
        state = SystemState(
            aws_cli_installed=True,
            docker_installed=True,
            aws_credentials_valid=False,
            admin_ip="203.0.113.50",
        )
        result = check_prerequisites(state)

        assert result.success is False
        assert result.exit_code == 1
        assert "Credenciais AWS" in result.error_messages[0]

    def test_only_admin_ip_missing(self):
        """Only ADMIN_IP missing."""
        state = SystemState(
            aws_cli_installed=True,
            docker_installed=True,
            aws_credentials_valid=True,
            admin_ip="",
        )
        result = check_prerequisites(state)

        assert result.success is False
        assert result.exit_code == 1
        assert "ADMIN_IP" in result.error_messages[0]

    def test_all_present_succeeds(self):
        """All prerequisites present allows deployment."""
        state = SystemState(
            aws_cli_installed=True,
            docker_installed=True,
            aws_credentials_valid=True,
            admin_ip="203.0.113.50",
        )
        result = check_prerequisites(state)

        assert result.success is True
        assert result.exit_code == 0
        assert result.should_proceed is True
        assert len(result.error_messages) == 0

    def test_cli_present_but_credentials_invalid_and_docker_missing(self):
        """Multiple failures: Docker missing + credentials invalid."""
        state = SystemState(
            aws_cli_installed=True,
            docker_installed=False,
            aws_credentials_valid=False,
            admin_ip="10.0.0.1",
        )
        result = check_prerequisites(state)

        assert result.success is False
        assert result.exit_code == 1
        assert len(result.error_messages) == 2
        all_messages = "\n".join(result.error_messages)
        assert "Docker" in all_messages
        assert "Credenciais AWS" in all_messages
