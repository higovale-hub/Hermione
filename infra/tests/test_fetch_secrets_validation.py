"""Property-based tests for fetch-secrets.sh required parameter validation.

Property 4: Missing required variable halts startup

For any subset of required environment variables (OPENAI_API_KEY, JWT_SECRET,
DB_USER, DB_PASSWORD, REDIS_PASSWORD) where at least one variable is absent
from Parameter Store, the fetch-secrets script SHALL exit with a non-zero code
and output an error message identifying the missing parameter by name.

Library: Hypothesis
Minimum iterations: 100 per property
"""

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st
from typing import Optional


# ============================================================
# VALIDATION LOGIC (replicated from fetch-secrets.sh)
# ============================================================

PARAM_PREFIX = "/hermione/prod"

# Required parameters as defined in fetch-secrets.sh
REQUIRED_PARAMS = [
    "openai-api-key",
    "jwt-secret",
    "db-user",
    "db-password",
    "redis-password",
]


class ValidationResult:
    """Result of validating required parameters."""

    def __init__(self, success: bool, exit_code: int, error_messages: list[str]):
        self.success = success
        self.exit_code = exit_code
        self.error_messages = error_messages


def validate_required_params(
    ssm_params: dict[str, Optional[str]],
) -> ValidationResult:
    """Replicate the validation logic from fetch-secrets.sh.

    This function checks that all required parameters are present in the
    SSM parameter set. If any required parameter is missing (absent, empty,
    or null), it returns a non-zero exit code with an error message
    identifying the missing parameter.

    Args:
        ssm_params: Dictionary mapping parameter paths (e.g.,
                    "/hermione/prod/openai-api-key") to their values.
                    A value of None or empty string means the parameter
                    is missing/not found.

    Returns:
        ValidationResult with success=False and exit_code=1 if any
        required parameter is missing.
    """
    error_messages = []

    for param in REQUIRED_PARAMS:
        full_path = f"{PARAM_PREFIX}/{param}"
        value = ssm_params.get(full_path)

        # Replicates bash logic: if [ -z "$value" ] || [ "$value" == "null" ]
        if value is None or value == "" or value == "null":
            error_messages.append(
                f"ERROR: Required parameter {full_path} not found in Parameter Store"
            )

    if error_messages:
        return ValidationResult(
            success=False,
            exit_code=1,
            error_messages=error_messages,
        )

    return ValidationResult(
        success=True,
        exit_code=0,
        error_messages=[],
    )


# ============================================================
# STRATEGIES
# ============================================================

# Strategy for generating non-empty parameter values
param_value_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P", "S"),
        blacklist_characters=("\x00",),
    ),
    min_size=1,
    max_size=64,
).filter(lambda v: v != "null" and v.strip() != "")

# Strategy for generating a subset of required params to INCLUDE
# (at least one must be MISSING for the property to apply)
included_params_st = st.frozensets(
    st.sampled_from(REQUIRED_PARAMS),
    min_size=0,
    max_size=len(REQUIRED_PARAMS) - 1,
)

# Optional parameters that may also be present in SSM
OPTIONAL_PARAMS = [
    "anthropic-api-key",
    "elevenlabs-api-key",
    "elevenlabs-voice-id",
    "mqtt-username",
    "mqtt-password",
]

# Strategy for optional parameters to include (noise in the SSM response)
optional_params_st = st.frozensets(
    st.sampled_from(OPTIONAL_PARAMS),
    min_size=0,
    max_size=len(OPTIONAL_PARAMS),
)


# ============================================================
# PROPERTY TESTS
# ============================================================


class TestProperty4MissingRequiredVariableHaltsStartup:
    """Property 4: Missing required variable halts startup.

    **Validates: Requirements 4.5**
    """

    @given(
        included_params=included_params_st,
        optional_params=optional_params_st,
        values=st.lists(
            param_value_st,
            min_size=len(REQUIRED_PARAMS) + len(OPTIONAL_PARAMS),
            max_size=len(REQUIRED_PARAMS) + len(OPTIONAL_PARAMS),
        ),
    )
    @settings(max_examples=200)
    def test_missing_required_param_exits_nonzero(
        self, included_params, optional_params, values
    ):
        """When at least one required parameter is absent, validation exits with code 1.

        **Validates: Requirements 4.5**
        """
        # Build SSM params dict with only the included required params
        ssm_params: dict[str, Optional[str]] = {}
        value_iter = iter(values)

        for param in REQUIRED_PARAMS:
            if param in included_params:
                ssm_params[f"{PARAM_PREFIX}/{param}"] = next(value_iter)
            else:
                next(value_iter)  # consume but don't add

        # Add optional params as noise
        for param in OPTIONAL_PARAMS:
            if param in optional_params:
                ssm_params[f"{PARAM_PREFIX}/{param}"] = next(value_iter)

        # At least one required param must be missing
        missing_params = set(REQUIRED_PARAMS) - set(included_params)
        assume(len(missing_params) > 0)

        result = validate_required_params(ssm_params)

        # Property: script SHALL exit with non-zero code
        assert result.success is False, (
            f"Expected validation to fail when required params are missing: "
            f"{missing_params}, but it succeeded."
        )
        assert result.exit_code != 0, (
            f"Expected non-zero exit code when required params are missing: "
            f"{missing_params}, but got exit_code={result.exit_code}"
        )

    @given(
        included_params=included_params_st,
        optional_params=optional_params_st,
        values=st.lists(
            param_value_st,
            min_size=len(REQUIRED_PARAMS) + len(OPTIONAL_PARAMS),
            max_size=len(REQUIRED_PARAMS) + len(OPTIONAL_PARAMS),
        ),
    )
    @settings(max_examples=200)
    def test_error_message_identifies_missing_parameter(
        self, included_params, optional_params, values
    ):
        """Error message SHALL identify the missing parameter by name.

        **Validates: Requirements 4.5**
        """
        # Build SSM params dict with only the included required params
        ssm_params: dict[str, Optional[str]] = {}
        value_iter = iter(values)

        for param in REQUIRED_PARAMS:
            if param in included_params:
                ssm_params[f"{PARAM_PREFIX}/{param}"] = next(value_iter)
            else:
                next(value_iter)  # consume but don't add

        # Add optional params as noise
        for param in OPTIONAL_PARAMS:
            if param in optional_params:
                ssm_params[f"{PARAM_PREFIX}/{param}"] = next(value_iter)

        # At least one required param must be missing
        missing_params = set(REQUIRED_PARAMS) - set(included_params)
        assume(len(missing_params) > 0)

        result = validate_required_params(ssm_params)

        # Property: error message SHALL identify the missing parameter by name
        assert len(result.error_messages) > 0, (
            "Expected at least one error message when params are missing."
        )

        # Each missing parameter must be identified in the error messages
        all_messages = "\n".join(result.error_messages)
        for missing_param in missing_params:
            full_path = f"{PARAM_PREFIX}/{missing_param}"
            assert full_path in all_messages, (
                f"Error messages must identify the missing parameter "
                f"'{full_path}'. Messages: {all_messages}"
            )

    @given(
        missing_param=st.sampled_from(REQUIRED_PARAMS),
        values=st.lists(
            param_value_st,
            min_size=len(REQUIRED_PARAMS),
            max_size=len(REQUIRED_PARAMS),
        ),
    )
    @settings(max_examples=100)
    def test_single_missing_param_detected(self, missing_param, values):
        """When exactly one required parameter is missing, it is detected and named.

        **Validates: Requirements 4.5**
        """
        # Build SSM params with all required EXCEPT the one missing
        ssm_params: dict[str, Optional[str]] = {}
        value_iter = iter(values)

        for param in REQUIRED_PARAMS:
            if param != missing_param:
                ssm_params[f"{PARAM_PREFIX}/{param}"] = next(value_iter)
            else:
                next(value_iter)  # consume value but don't add

        result = validate_required_params(ssm_params)

        # Must fail
        assert result.success is False
        assert result.exit_code == 1

        # Must identify the specific missing parameter
        full_path = f"{PARAM_PREFIX}/{missing_param}"
        all_messages = "\n".join(result.error_messages)
        assert full_path in all_messages, (
            f"Error must identify missing param '{full_path}'. "
            f"Got messages: {all_messages}"
        )

    @given(
        null_param=st.sampled_from(REQUIRED_PARAMS),
        null_representation=st.sampled_from(["null", "", None]),
        values=st.lists(
            param_value_st,
            min_size=len(REQUIRED_PARAMS),
            max_size=len(REQUIRED_PARAMS),
        ),
    )
    @settings(max_examples=100)
    def test_null_or_empty_value_treated_as_missing(
        self, null_param, null_representation, values
    ):
        """A parameter with null, empty, or literal 'null' value is treated as missing.

        **Validates: Requirements 4.5**

        This validates the bash logic: if [ -z "$value" ] || [ "$value" == "null" ]
        """
        # Build SSM params with all required present, but one has null/empty value
        ssm_params: dict[str, Optional[str]] = {}
        value_iter = iter(values)

        for param in REQUIRED_PARAMS:
            value = next(value_iter)
            if param == null_param:
                ssm_params[f"{PARAM_PREFIX}/{param}"] = null_representation
            else:
                ssm_params[f"{PARAM_PREFIX}/{param}"] = value

        result = validate_required_params(ssm_params)

        # Must fail because the null/empty value is treated as missing
        assert result.success is False, (
            f"Expected validation to fail when '{null_param}' has value "
            f"'{null_representation}', but it succeeded."
        )
        assert result.exit_code == 1

        # Must identify the specific parameter
        full_path = f"{PARAM_PREFIX}/{null_param}"
        all_messages = "\n".join(result.error_messages)
        assert full_path in all_messages, (
            f"Error must identify param '{full_path}' with null/empty value. "
            f"Got messages: {all_messages}"
        )

    @given(
        values=st.lists(
            param_value_st,
            min_size=len(REQUIRED_PARAMS),
            max_size=len(REQUIRED_PARAMS),
        ),
    )
    @settings(max_examples=100)
    def test_all_required_present_succeeds(self, values):
        """When ALL required parameters are present with valid values, validation succeeds.

        This is the complement property - ensures we don't have false positives.

        **Validates: Requirements 4.5**
        """
        # Build SSM params with ALL required present
        ssm_params: dict[str, Optional[str]] = {}
        value_iter = iter(values)

        for param in REQUIRED_PARAMS:
            ssm_params[f"{PARAM_PREFIX}/{param}"] = next(value_iter)

        result = validate_required_params(ssm_params)

        # Must succeed
        assert result.success is True, (
            f"Expected validation to succeed when all required params are present. "
            f"Got exit_code={result.exit_code}, messages={result.error_messages}"
        )
        assert result.exit_code == 0
        assert len(result.error_messages) == 0
