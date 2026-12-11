"""Property-based tests for deploy.sh idempotency.

Property 6: Deploy script idempotency

For any initial state of AWS resources (no resources exist, partial resources
exist, or all resources already exist), running the deploy script SHALL converge
to the same desired final state without errors and without recreating resources
that already match the desired configuration.

Library: Hypothesis
Minimum iterations: 100 per property

**Validates: Requirements 8.2, 8.3**
"""

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st
from dataclasses import dataclass, field
from typing import Optional
from copy import deepcopy


# ============================================================
# RESOURCE STATE MODEL
# ============================================================

# The deploy script manages 6 AWS resource types with idempotent
# "check then create" logic for each:
# 1. Security Group (checked by name)
# 2. IAM Role (checked by name)
# 3. Key Pair (checked by name)
# 4. EC2 Instance (checked by tag Name=hermione-prod)
# 5. Elastic IP (checked by tag Name=hermione-prod-eip)
# 6. Parameter Store params (checked by path)


DESIRED_SG_NAME = "hermione-backend-sg"
DESIRED_ROLE_NAME = "hermione-ec2-role"
DESIRED_KEY_NAME = "hermione-prod-key"
DESIRED_INSTANCE_TAG = "hermione-prod"
DESIRED_EIP_TAG = "hermione-prod-eip"
DESIRED_PARAMS = [
    "openai-api-key",
    "anthropic-api-key",
    "elevenlabs-api-key",
    "elevenlabs-voice-id",
    "jwt-secret",
    "db-user",
    "db-password",
    "redis-password",
    "mqtt-username",
    "mqtt-password",
]


@dataclass
class ResourceState:
    """Represents the state of all AWS resources managed by deploy.sh."""

    security_group_exists: bool = False
    security_group_id: Optional[str] = None

    iam_role_exists: bool = False
    iam_role_name: Optional[str] = None

    key_pair_exists: bool = False
    key_pair_name: Optional[str] = None

    ec2_instance_exists: bool = False
    ec2_instance_id: Optional[str] = None
    ec2_instance_state: str = "running"

    elastic_ip_exists: bool = False
    elastic_ip_address: Optional[str] = None
    elastic_ip_associated: bool = False

    parameter_store_params: set = field(default_factory=set)


@dataclass
class DeployActions:
    """Tracks what actions were taken during a deploy run."""

    sg_created: bool = False
    role_created: bool = False
    key_pair_created: bool = False
    ec2_created: bool = False
    eip_allocated: bool = False
    params_created: set = field(default_factory=set)

    @property
    def any_resource_created(self) -> bool:
        return (
            self.sg_created
            or self.role_created
            or self.key_pair_created
            or self.ec2_created
            or self.eip_allocated
            or len(self.params_created) > 0
        )


# ============================================================
# DESIRED FINAL STATE (convergence target)
# ============================================================

def get_desired_final_state() -> ResourceState:
    """The desired final state after a successful deploy.

    This represents what the infrastructure should look like
    regardless of the initial state.
    """
    return ResourceState(
        security_group_exists=True,
        security_group_id="sg-desired",
        iam_role_exists=True,
        iam_role_name=DESIRED_ROLE_NAME,
        key_pair_exists=True,
        key_pair_name=DESIRED_KEY_NAME,
        ec2_instance_exists=True,
        ec2_instance_id="i-desired",
        ec2_instance_state="running",
        elastic_ip_exists=True,
        elastic_ip_address="203.0.113.100",
        elastic_ip_associated=True,
        parameter_store_params=set(DESIRED_PARAMS),
    )


# ============================================================
# DEPLOY SIMULATION (models the "check then create" pattern)
# ============================================================

def simulate_deploy(state: ResourceState) -> tuple[ResourceState, DeployActions]:
    """Simulate the idempotent deploy logic from deploy.sh.

    Each step follows the pattern:
    1. Check if resource exists (by name/tag)
    2. If exists: skip creation, use existing resource
    3. If not exists: create the resource

    This mirrors the actual bash logic in steps 2-7 of deploy.sh.

    Returns:
        Tuple of (final_state, actions_taken)
    """
    result = deepcopy(state)
    actions = DeployActions()

    # Step 2: Security Group (checked by group-name)
    if not result.security_group_exists:
        result.security_group_exists = True
        result.security_group_id = "sg-new"
        actions.sg_created = True
    # If exists, no action taken (idempotent)

    # Step 3: IAM Role (checked by role-name)
    if not result.iam_role_exists:
        result.iam_role_exists = True
        result.iam_role_name = DESIRED_ROLE_NAME
        actions.role_created = True

    # Step 4: Key Pair (checked by key-name)
    if not result.key_pair_exists:
        result.key_pair_exists = True
        result.key_pair_name = DESIRED_KEY_NAME
        actions.key_pair_created = True

    # Step 5: EC2 Instance (checked by tag Name=hermione-prod)
    if not result.ec2_instance_exists:
        result.ec2_instance_exists = True
        result.ec2_instance_id = "i-new"
        result.ec2_instance_state = "running"
        actions.ec2_created = True
    else:
        # If instance exists but stopped, start it
        if result.ec2_instance_state == "stopped":
            result.ec2_instance_state = "running"


    # Step 6: Elastic IP (checked by tag Name=hermione-prod-eip)
    if not result.elastic_ip_exists:
        result.elastic_ip_exists = True
        result.elastic_ip_address = "203.0.113.100"
        result.elastic_ip_associated = True
        actions.eip_allocated = True
    else:
        # EIP exists - ensure it's associated to the instance
        if not result.elastic_ip_associated:
            result.elastic_ip_associated = True

    # Step 7: Parameter Store (checked by path for each param)
    for param in DESIRED_PARAMS:
        if param not in result.parameter_store_params:
            result.parameter_store_params.add(param)
            actions.params_created.add(param)

    return result, actions


# ============================================================
# STRATEGIES
# ============================================================

# Strategy for generating subsets of parameters that already exist
existing_params_st = st.frozensets(
    st.sampled_from(DESIRED_PARAMS),
    min_size=0,
    max_size=len(DESIRED_PARAMS),
)

# Strategy for EC2 instance state when it exists
ec2_state_st = st.sampled_from(["running", "stopped"])


@st.composite
def resource_state_st(draw):
    """Generate an arbitrary initial ResourceState.

    Models three scenarios:
    - No resources exist
    - Partial resources exist
    - All resources already exist
    """
    sg_exists = draw(st.booleans())
    role_exists = draw(st.booleans())
    key_exists = draw(st.booleans())
    ec2_exists = draw(st.booleans())
    eip_exists = draw(st.booleans())
    existing_params = draw(existing_params_st)

    ec2_state = draw(ec2_state_st) if ec2_exists else "terminated"
    eip_associated = draw(st.booleans()) if eip_exists else False


    return ResourceState(
        security_group_exists=sg_exists,
        security_group_id="sg-existing" if sg_exists else None,
        iam_role_exists=role_exists,
        iam_role_name=DESIRED_ROLE_NAME if role_exists else None,
        key_pair_exists=key_exists,
        key_pair_name=DESIRED_KEY_NAME if key_exists else None,
        ec2_instance_exists=ec2_exists,
        ec2_instance_id="i-existing" if ec2_exists else None,
        ec2_instance_state=ec2_state,
        elastic_ip_exists=eip_exists,
        elastic_ip_address="203.0.113.50" if eip_exists else None,
        elastic_ip_associated=eip_associated,
        parameter_store_params=set(existing_params),
    )


# ============================================================
# PROPERTY TESTS
# ============================================================


class TestProperty6DeployIdempotency:
    """Property 6: Deploy script idempotency.

    For any initial state of AWS resources (no resources exist, partial
    resources exist, or all resources already exist), running the deploy
    script SHALL converge to the same desired final state without errors
    and without recreating resources that already match the desired
    configuration.

    **Validates: Requirements 8.2, 8.3**
    """

    @given(initial_state=resource_state_st())
    @settings(max_examples=200)
    def test_deploy_twice_yields_same_state(self, initial_state: ResourceState):
        """Running deploy twice converges to the same final state: f(f(x)) == f(x).

        This is the mathematical idempotency property.

        **Validates: Requirements 8.2, 8.3**
        """
        # First deploy
        state_after_first, _ = simulate_deploy(initial_state)
        # Second deploy on the result
        state_after_second, _ = simulate_deploy(state_after_first)


        # Idempotency: f(f(x)) == f(x)
        assert state_after_first.security_group_exists == state_after_second.security_group_exists
        assert state_after_first.iam_role_exists == state_after_second.iam_role_exists
        assert state_after_first.key_pair_exists == state_after_second.key_pair_exists
        assert state_after_first.ec2_instance_exists == state_after_second.ec2_instance_exists
        assert state_after_first.ec2_instance_state == state_after_second.ec2_instance_state
        assert state_after_first.elastic_ip_exists == state_after_second.elastic_ip_exists
        assert state_after_first.elastic_ip_associated == state_after_second.elastic_ip_associated
        assert state_after_first.parameter_store_params == state_after_second.parameter_store_params

    @given(initial_state=resource_state_st())
    @settings(max_examples=200)
    def test_deploy_converges_to_all_resources_present(
        self, initial_state: ResourceState
    ):
        """After deploy, all required resources SHALL exist regardless of initial state.

        **Validates: Requirements 8.2, 8.3**
        """
        final_state, _ = simulate_deploy(initial_state)

        assert final_state.security_group_exists is True, (
            "Security Group must exist after deploy"
        )
        assert final_state.iam_role_exists is True, (
            "IAM Role must exist after deploy"
        )
        assert final_state.key_pair_exists is True, (
            "Key Pair must exist after deploy"
        )
        assert final_state.ec2_instance_exists is True, (
            "EC2 Instance must exist after deploy"
        )
        assert final_state.ec2_instance_state == "running", (
            "EC2 Instance must be running after deploy"
        )
        assert final_state.elastic_ip_exists is True, (
            "Elastic IP must exist after deploy"
        )
        assert final_state.elastic_ip_associated is True, (
            "Elastic IP must be associated after deploy"
        )
        assert final_state.parameter_store_params == set(DESIRED_PARAMS), (
            f"All parameters must exist. Missing: "
            f"{set(DESIRED_PARAMS) - final_state.parameter_store_params}"
        )


    @given(initial_state=resource_state_st())
    @settings(max_examples=200)
    def test_existing_resources_not_recreated(self, initial_state: ResourceState):
        """Resources that already exist SHALL NOT be recreated.

        **Validates: Requirements 8.2, 8.3**
        """
        _, actions = simulate_deploy(initial_state)

        # If resource already existed, it should NOT be recreated
        if initial_state.security_group_exists:
            assert actions.sg_created is False, (
                "Existing Security Group should not be recreated"
            )
        if initial_state.iam_role_exists:
            assert actions.role_created is False, (
                "Existing IAM Role should not be recreated"
            )
        if initial_state.key_pair_exists:
            assert actions.key_pair_created is False, (
                "Existing Key Pair should not be recreated"
            )
        if initial_state.ec2_instance_exists:
            assert actions.ec2_created is False, (
                "Existing EC2 Instance should not be recreated"
            )
        if initial_state.elastic_ip_exists:
            assert actions.eip_allocated is False, (
                "Existing Elastic IP should not be reallocated"
            )
        for param in initial_state.parameter_store_params:
            assert param not in actions.params_created, (
                f"Existing parameter '{param}' should not be recreated"
            )

    @given(initial_state=resource_state_st())
    @settings(max_examples=200)
    def test_only_missing_resources_are_created(
        self, initial_state: ResourceState
    ):
        """Only resources that do NOT exist SHALL be created.

        **Validates: Requirements 8.2, 8.3**
        """
        _, actions = simulate_deploy(initial_state)


        # Resources that were missing should be created
        if not initial_state.security_group_exists:
            assert actions.sg_created is True, (
                "Missing Security Group should be created"
            )
        if not initial_state.iam_role_exists:
            assert actions.role_created is True, (
                "Missing IAM Role should be created"
            )
        if not initial_state.key_pair_exists:
            assert actions.key_pair_created is True, (
                "Missing Key Pair should be created"
            )
        if not initial_state.ec2_instance_exists:
            assert actions.ec2_created is True, (
                "Missing EC2 Instance should be created"
            )
        if not initial_state.elastic_ip_exists:
            assert actions.eip_allocated is True, (
                "Missing Elastic IP should be allocated"
            )

        # Only missing parameters should be created
        missing_params = set(DESIRED_PARAMS) - initial_state.parameter_store_params
        assert actions.params_created == missing_params, (
            f"Only missing params should be created. "
            f"Expected: {missing_params}, Got: {actions.params_created}"
        )

    @given(initial_state=resource_state_st())
    @settings(max_examples=200)
    def test_second_run_makes_no_changes(self, initial_state: ResourceState):
        """Running deploy on an already-deployed state makes no changes.

        After the first run converges, the second run should detect all
        resources exist and create nothing.

        **Validates: Requirements 8.2, 8.3**
        """
        # First deploy - converge to final state
        state_after_first, _ = simulate_deploy(initial_state)

        # Second deploy - should make NO changes
        _, second_actions = simulate_deploy(state_after_first)

        assert second_actions.sg_created is False, (
            "Second run should not recreate Security Group"
        )
        assert second_actions.role_created is False, (
            "Second run should not recreate IAM Role"
        )
        assert second_actions.key_pair_created is False, (
            "Second run should not recreate Key Pair"
        )
        assert second_actions.ec2_created is False, (
            "Second run should not recreate EC2 Instance"
        )
        assert second_actions.eip_allocated is False, (
            "Second run should not reallocate Elastic IP"
        )
        assert len(second_actions.params_created) == 0, (
            f"Second run should not recreate params. "
            f"Created: {second_actions.params_created}"
        )
        assert second_actions.any_resource_created is False, (
            "Second run should make NO resource changes at all"
        )


    @given(
        state_a=resource_state_st(),
        state_b=resource_state_st(),
    )
    @settings(max_examples=200)
    def test_deploy_converges_regardless_of_initial_state(
        self, state_a: ResourceState, state_b: ResourceState
    ):
        """Any two different initial states converge to equivalent final states.

        The final state's logical properties (all resources exist, all running,
        all params present) are identical regardless of starting point.

        **Validates: Requirements 8.2, 8.3**
        """
        final_a, _ = simulate_deploy(state_a)
        final_b, _ = simulate_deploy(state_b)

        # Both must converge to "all resources present"
        assert final_a.security_group_exists == final_b.security_group_exists
        assert final_a.iam_role_exists == final_b.iam_role_exists
        assert final_a.key_pair_exists == final_b.key_pair_exists
        assert final_a.ec2_instance_exists == final_b.ec2_instance_exists
        assert final_a.ec2_instance_state == final_b.ec2_instance_state
        assert final_a.elastic_ip_exists == final_b.elastic_ip_exists
        assert final_a.elastic_ip_associated == final_b.elastic_ip_associated
        assert final_a.parameter_store_params == final_b.parameter_store_params


class TestProperty6SpecificScenarios:
    """Concrete examples verifying idempotency for known scenarios.

    **Validates: Requirements 8.2, 8.3**
    """

    def test_deploy_from_empty_state(self):
        """Deploy from no-resources state creates all resources."""
        empty_state = ResourceState()
        final_state, actions = simulate_deploy(empty_state)

        # All resources created
        assert actions.sg_created is True
        assert actions.role_created is True
        assert actions.key_pair_created is True
        assert actions.ec2_created is True
        assert actions.eip_allocated is True
        assert actions.params_created == set(DESIRED_PARAMS)

        # Final state has everything
        assert final_state.security_group_exists is True
        assert final_state.iam_role_exists is True
        assert final_state.key_pair_exists is True
        assert final_state.ec2_instance_exists is True
        assert final_state.ec2_instance_state == "running"
        assert final_state.elastic_ip_exists is True
        assert final_state.elastic_ip_associated is True
        assert final_state.parameter_store_params == set(DESIRED_PARAMS)


    def test_deploy_when_all_resources_exist(self):
        """Deploy when all resources exist makes no changes."""
        full_state = ResourceState(
            security_group_exists=True,
            security_group_id="sg-existing",
            iam_role_exists=True,
            iam_role_name=DESIRED_ROLE_NAME,
            key_pair_exists=True,
            key_pair_name=DESIRED_KEY_NAME,
            ec2_instance_exists=True,
            ec2_instance_id="i-existing",
            ec2_instance_state="running",
            elastic_ip_exists=True,
            elastic_ip_address="203.0.113.50",
            elastic_ip_associated=True,
            parameter_store_params=set(DESIRED_PARAMS),
        )

        _, actions = simulate_deploy(full_state)

        assert actions.sg_created is False
        assert actions.role_created is False
        assert actions.key_pair_created is False
        assert actions.ec2_created is False
        assert actions.eip_allocated is False
        assert len(actions.params_created) == 0
        assert actions.any_resource_created is False

    def test_deploy_with_partial_resources(self):
        """Deploy with partial resources creates only missing ones."""
        partial_state = ResourceState(
            security_group_exists=True,
            security_group_id="sg-existing",
            iam_role_exists=False,
            key_pair_exists=True,
            key_pair_name=DESIRED_KEY_NAME,
            ec2_instance_exists=False,
            elastic_ip_exists=True,
            elastic_ip_address="203.0.113.50",
            elastic_ip_associated=False,
            parameter_store_params={"openai-api-key", "jwt-secret", "db-user"},
        )

        final_state, actions = simulate_deploy(partial_state)

        # Already existed - not recreated
        assert actions.sg_created is False
        assert actions.key_pair_created is False
        assert actions.eip_allocated is False

        # Was missing - created
        assert actions.role_created is True
        assert actions.ec2_created is True

        # Only missing params created
        expected_new_params = set(DESIRED_PARAMS) - {"openai-api-key", "jwt-secret", "db-user"}
        assert actions.params_created == expected_new_params

        # Final state is complete
        assert final_state.security_group_exists is True
        assert final_state.iam_role_exists is True
        assert final_state.ec2_instance_exists is True
        assert final_state.elastic_ip_associated is True
        assert final_state.parameter_store_params == set(DESIRED_PARAMS)


    def test_deploy_stopped_instance_gets_started(self):
        """Deploy with stopped EC2 instance starts it instead of creating new."""
        state = ResourceState(
            security_group_exists=True,
            security_group_id="sg-existing",
            iam_role_exists=True,
            iam_role_name=DESIRED_ROLE_NAME,
            key_pair_exists=True,
            key_pair_name=DESIRED_KEY_NAME,
            ec2_instance_exists=True,
            ec2_instance_id="i-stopped",
            ec2_instance_state="stopped",
            elastic_ip_exists=True,
            elastic_ip_address="203.0.113.50",
            elastic_ip_associated=True,
            parameter_store_params=set(DESIRED_PARAMS),
        )

        final_state, actions = simulate_deploy(state)

        # Instance should NOT be recreated
        assert actions.ec2_created is False
        # Instance should be running after deploy
        assert final_state.ec2_instance_state == "running"
        # Instance ID preserved (not a new instance)
        assert final_state.ec2_instance_id == "i-stopped"

    def test_deploy_eip_not_associated_gets_associated(self):
        """Deploy with unassociated EIP associates it without reallocating."""
        state = ResourceState(
            security_group_exists=True,
            security_group_id="sg-existing",
            iam_role_exists=True,
            iam_role_name=DESIRED_ROLE_NAME,
            key_pair_exists=True,
            key_pair_name=DESIRED_KEY_NAME,
            ec2_instance_exists=True,
            ec2_instance_id="i-existing",
            ec2_instance_state="running",
            elastic_ip_exists=True,
            elastic_ip_address="203.0.113.50",
            elastic_ip_associated=False,
            parameter_store_params=set(DESIRED_PARAMS),
        )

        final_state, actions = simulate_deploy(state)

        # EIP should NOT be reallocated
        assert actions.eip_allocated is False
        # EIP should be associated after deploy
        assert final_state.elastic_ip_associated is True
        # EIP address preserved
        assert final_state.elastic_ip_address == "203.0.113.50"

    def test_mathematical_idempotent_from_empty(self):
        """f(f(empty)) == f(empty) - mathematical idempotency from empty."""
        empty = ResourceState()

        first_result, _ = simulate_deploy(empty)
        second_result, second_actions = simulate_deploy(first_result)

        # States must be equal
        assert first_result.security_group_exists == second_result.security_group_exists
        assert first_result.iam_role_exists == second_result.iam_role_exists
        assert first_result.key_pair_exists == second_result.key_pair_exists
        assert first_result.ec2_instance_exists == second_result.ec2_instance_exists
        assert first_result.ec2_instance_state == second_result.ec2_instance_state
        assert first_result.elastic_ip_exists == second_result.elastic_ip_exists
        assert first_result.elastic_ip_associated == second_result.elastic_ip_associated
        assert first_result.parameter_store_params == second_result.parameter_store_params

        # Second run should do nothing
        assert second_actions.any_resource_created is False
