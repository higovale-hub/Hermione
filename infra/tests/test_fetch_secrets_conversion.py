"""Property-based tests for SSM parameter name conversion.

Tests the conversion logic in fetch-secrets.sh that transforms
AWS SSM Parameter Store paths to environment variable names:
  /hermione/prod/param-name → PARAM_NAME=<value>

The bash logic under test:
  param_name=$(echo "$line" | cut -d= -f1 | sed "s|${PARAM_PREFIX}/||" | tr '-' '_' | tr '[:lower:]' '[:upper:]')

Library: Hypothesis
Minimum iterations: 100 per property
"""

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st


# ============================================================
# CONVERSION LOGIC (Python replica of bash script)
# ============================================================

PARAM_PREFIX = "/hermione/prod"


def convert_ssm_param_to_env_name(ssm_path: str) -> str:
    """Replicate the bash conversion logic from fetch-secrets.sh.

    Steps (matching the bash pipeline):
    1. Strip the prefix "/hermione/prod/"
    2. Replace hyphens with underscores (tr '-' '_')
    3. Uppercase the entire name (tr '[:lower:]' '[:upper:]')
    """
    # Strip prefix (equivalent to: sed "s|${PARAM_PREFIX}/||")
    name = ssm_path.replace(f"{PARAM_PREFIX}/", "", 1)
    # Replace hyphens with underscores (equivalent to: tr '-' '_')
    name = name.replace("-", "_")
    # Uppercase (equivalent to: tr '[:lower:]' '[:upper:]')
    name = name.upper()
    return name


def convert_ssm_param_to_env_line(ssm_path: str, value: str) -> str:
    """Convert a full SSM parameter path + value to ENV line format.

    Input:  /hermione/prod/openai-api-key, sk-abc123
    Output: OPENAI_API_KEY=sk-abc123
    """
    env_name = convert_ssm_param_to_env_name(ssm_path)
    return f"{env_name}={value}"


# ============================================================
# STRATEGIES
# ============================================================

# Strategy for generating valid SSM parameter name segments
# SSM param names under /hermione/prod/ use lowercase letters and hyphens
param_segment = st.from_regex(r"[a-z][a-z0-9]*(-[a-z][a-z0-9]*)*", fullmatch=True).filter(
    lambda s: len(s) >= 2 and len(s) <= 40
)

# Strategy for generating parameter values (any printable string without newlines)
param_value = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P", "S"),
        blacklist_characters="\n\r",
    ),
    min_size=1,
    max_size=100,
)


# ============================================================
# PROPERTY TESTS
# ============================================================


class TestProperty3SSMParameterConversion:
    """Property 3: SSM parameter conversion produces correct environment variables.

    For any set of AWS SSM parameters stored under the /hermione/prod/ prefix,
    the fetch-secrets function SHALL produce a .env.prod file where each parameter
    name is converted from /hermione/prod/param-name to PARAM_NAME=<value> format,
    with hyphens replaced by underscores and the name uppercased.

    **Validates: Requirements 4.2, 4.4**
    """

    @given(param_name=param_segment)
    @settings(max_examples=200)
    def test_prefix_is_stripped(self, param_name: str):
        """The /hermione/prod/ prefix is always stripped from the output name.

        **Validates: Requirements 4.2, 4.4**
        """
        ssm_path = f"{PARAM_PREFIX}/{param_name}"
        env_name = convert_ssm_param_to_env_name(ssm_path)

        # The prefix components should not appear in the result
        assert "hermione" not in env_name.lower(), (
            f"Prefix 'hermione' should be stripped. Got: {env_name}"
        )
        assert "prod" not in env_name.lower() or "prod" in param_name, (
            f"Prefix 'prod' should be stripped (unless part of param name). Got: {env_name}"
        )
        assert "/" not in env_name, (
            f"No slashes should remain in env name. Got: {env_name}"
        )

    @given(param_name=param_segment)
    @settings(max_examples=200)
    def test_hyphens_replaced_by_underscores(self, param_name: str):
        """All hyphens in the parameter name are replaced by underscores.

        **Validates: Requirements 4.2, 4.4**
        """
        ssm_path = f"{PARAM_PREFIX}/{param_name}"
        env_name = convert_ssm_param_to_env_name(ssm_path)

        assert "-" not in env_name, (
            f"Hyphens should be replaced by underscores. "
            f"Input: '{param_name}', Output: '{env_name}'"
        )

        # Verify that the number of underscores matches the number of hyphens in the original
        expected_underscores = param_name.count("-")
        # The param might also contain digits which don't produce underscores
        actual_underscores = env_name.count("_")
        assert actual_underscores == expected_underscores, (
            f"Expected {expected_underscores} underscores (from hyphens), "
            f"got {actual_underscores}. Input: '{param_name}', Output: '{env_name}'"
        )

    @given(param_name=param_segment)
    @settings(max_examples=200)
    def test_result_is_uppercase(self, param_name: str):
        """The entire resulting env var name is uppercase.

        **Validates: Requirements 4.2, 4.4**
        """
        ssm_path = f"{PARAM_PREFIX}/{param_name}"
        env_name = convert_ssm_param_to_env_name(ssm_path)

        assert env_name == env_name.upper(), (
            f"Env var name should be fully uppercase. "
            f"Input: '{param_name}', Output: '{env_name}'"
        )

    @given(param_name=param_segment, value=param_value)
    @settings(max_examples=200)
    def test_full_conversion_format(self, param_name: str, value: str):
        """The full conversion produces NAME=value format correctly.

        **Validates: Requirements 4.2, 4.4**
        """
        ssm_path = f"{PARAM_PREFIX}/{param_name}"
        env_line = convert_ssm_param_to_env_line(ssm_path, value)

        # Must contain exactly one = separating name from value
        parts = env_line.split("=", 1)
        assert len(parts) == 2, (
            f"Env line must have format NAME=value. Got: '{env_line}'"
        )

        env_name, env_value = parts

        # Name part validation
        assert env_name == env_name.upper(), f"Name must be uppercase. Got: '{env_name}'"
        assert "-" not in env_name, f"Name must not contain hyphens. Got: '{env_name}'"
        assert "/" not in env_name, f"Name must not contain slashes. Got: '{env_name}'"

        # Value part must be preserved exactly
        assert env_value == value, (
            f"Value must be preserved exactly. Expected: '{value}', Got: '{env_value}'"
        )

    @given(param_name=param_segment)
    @settings(max_examples=200)
    def test_conversion_is_deterministic(self, param_name: str):
        """Converting the same input always produces the same output.

        **Validates: Requirements 4.2, 4.4**
        """
        ssm_path = f"{PARAM_PREFIX}/{param_name}"

        result1 = convert_ssm_param_to_env_name(ssm_path)
        result2 = convert_ssm_param_to_env_name(ssm_path)

        assert result1 == result2, (
            f"Conversion must be deterministic. "
            f"Got different results for same input '{ssm_path}': "
            f"'{result1}' vs '{result2}'"
        )

    @given(param_name=param_segment)
    @settings(max_examples=200)
    def test_known_examples_pattern(self, param_name: str):
        """Verify the conversion matches the expected pattern for any input.

        The expected transformation is:
        - Strip /hermione/prod/ prefix
        - Replace '-' with '_'
        - Uppercase all

        **Validates: Requirements 4.2, 4.4**
        """
        ssm_path = f"{PARAM_PREFIX}/{param_name}"
        env_name = convert_ssm_param_to_env_name(ssm_path)

        # Manually compute the expected result
        expected = param_name.replace("-", "_").upper()

        assert env_name == expected, (
            f"Conversion mismatch. Input: '{param_name}', "
            f"Expected: '{expected}', Got: '{env_name}'"
        )


class TestProperty3KnownExamples:
    """Concrete examples to validate the conversion matches spec requirements.

    **Validates: Requirements 4.2, 4.4**
    """

    @pytest.mark.parametrize(
        "ssm_path,expected_name",
        [
            ("/hermione/prod/openai-api-key", "OPENAI_API_KEY"),
            ("/hermione/prod/db-password", "DB_PASSWORD"),
            ("/hermione/prod/jwt-secret", "JWT_SECRET"),
            ("/hermione/prod/redis-password", "REDIS_PASSWORD"),
            ("/hermione/prod/db-user", "DB_USER"),
            ("/hermione/prod/elevenlabs-api-key", "ELEVENLABS_API_KEY"),
            ("/hermione/prod/elevenlabs-voice-id", "ELEVENLABS_VOICE_ID"),
            ("/hermione/prod/mqtt-username", "MQTT_USERNAME"),
            ("/hermione/prod/mqtt-password", "MQTT_PASSWORD"),
            ("/hermione/prod/anthropic-api-key", "ANTHROPIC_API_KEY"),
        ],
    )
    def test_known_ssm_params(self, ssm_path: str, expected_name: str):
        """Verify known SSM parameter paths produce the expected env var names.

        **Validates: Requirements 4.2, 4.4**
        """
        result = convert_ssm_param_to_env_name(ssm_path)
        assert result == expected_name, (
            f"Expected '{expected_name}' for '{ssm_path}', got '{result}'"
        )

    @pytest.mark.parametrize(
        "ssm_path,value,expected_line",
        [
            ("/hermione/prod/openai-api-key", "sk-abc123", "OPENAI_API_KEY=sk-abc123"),
            ("/hermione/prod/db-password", "s3cr3t!", "DB_PASSWORD=s3cr3t!"),
            ("/hermione/prod/db-user", "hermione_user", "DB_USER=hermione_user"),
        ],
    )
    def test_known_full_lines(self, ssm_path: str, value: str, expected_line: str):
        """Verify known SSM parameters produce correct full env lines.

        **Validates: Requirements 4.2, 4.4**
        """
        result = convert_ssm_param_to_env_line(ssm_path, value)
        assert result == expected_line, (
            f"Expected '{expected_line}', got '{result}'"
        )
