"""Unit tests for Policy Evaluation Engine."""

import pytest

from governance_agent.models import (
    AWSResource,
    ResourceType,
    ResourceState,
    Policy,
    PolicyType,
    Severity,
    Condition,
    RemediationConfig,
)
from governance_agent.policy_engine import PolicyEvaluationEngine


@pytest.mark.unit
class TestConditionEvaluation:
    """Tests for condition evaluation logic."""
    
    def test_condition_eq_operator(self):
        """Test equality operator."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
        )
        
        condition = Condition(field="state", operator="eq", value="running")
        assert condition.evaluate(resource) is True
        
        condition = Condition(field="state", operator="eq", value="stopped")
        assert condition.evaluate(resource) is False
    
    def test_condition_ne_operator(self):
        """Test not-equal operator."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
        )
        
        condition = Condition(field="state", operator="ne", value="stopped")
        assert condition.evaluate(resource) is True
        
        condition = Condition(field="state", operator="ne", value="running")
        assert condition.evaluate(resource) is False
    
    def test_condition_exists_operator(self):
        """Test exists operator for tags."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "production"},
        )
        
        condition = Condition(field="tags.Environment", operator="exists", value=True)
        assert condition.evaluate(resource) is True
        
        condition = Condition(field="tags.Owner", operator="exists", value=True)
        assert condition.evaluate(resource) is False
    
    def test_condition_not_exists_operator(self):
        """Test not_exists operator."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "production"},
        )
        
        condition = Condition(field="tags.Owner", operator="not_exists", value=True)
        assert condition.evaluate(resource) is True
        
        condition = Condition(field="tags.Environment", operator="not_exists", value=True)
        assert condition.evaluate(resource) is False
    
    def test_condition_contains_operator(self):
        """Test contains operator."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Name": "production-server"},
        )
        
        condition = Condition(field="tags.Name", operator="contains", value="production")
        assert condition.evaluate(resource) is True
        
        condition = Condition(field="tags.Name", operator="contains", value="staging")
        assert condition.evaluate(resource) is False
    
    def test_condition_in_operator(self):
        """Test in operator."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
        )
        
        condition = Condition(field="state", operator="in", value=["running", "pending"])
        assert condition.evaluate(resource) is True
        
        condition = Condition(field="state", operator="in", value=["stopped", "terminated"])
        assert condition.evaluate(resource) is False
    
    def test_condition_nested_field_access(self):
        """Test accessing nested fields."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "production", "Team": "backend"},
        )
        
        condition = Condition(field="tags.Environment", operator="eq", value="production")
        assert condition.evaluate(resource) is True
        
        condition = Condition(field="tags.Team", operator="eq", value="frontend")
        assert condition.evaluate(resource) is False


@pytest.mark.unit
class TestPolicyValidation:
    """Tests for policy validation."""
    
    def test_valid_policy(self):
        """Test validation of a valid policy."""
        policy = Policy(
            policy_id="pol-001",
            name="Test Policy",
            description="Test policy description",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance"],
            conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
            remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
        )
        
        is_valid, errors = policy.validate_syntax()
        assert is_valid is True
        assert len(errors) == 0
    
    def test_policy_missing_resource_types(self):
        """Test policy validation fails without resource types."""
        with pytest.raises(ValueError, match="at least one resource type"):
            Policy(
                policy_id="pol-001",
                name="Test Policy",
                description="Test",
                policy_type=PolicyType.TAGGING,
                resource_types=[],
                conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
                remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
            )
    
    def test_policy_missing_conditions(self):
        """Test policy validation fails without conditions."""
        with pytest.raises(ValueError, match="at least one condition"):
            Policy(
                policy_id="pol-001",
                name="Test Policy",
                description="Test",
                policy_type=PolicyType.TAGGING,
                resource_types=["ec2:instance"],
                conditions=[],
                remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
            )
    
    def test_policy_applies_to_resource(self):
        """Test checking if policy applies to a resource."""
        policy = Policy(
            policy_id="pol-001",
            name="Test Policy",
            description="Test",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance", "s3:bucket"],
            conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
            remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
        )
        
        ec2_resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        s3_resource = AWSResource(
            resource_id="bucket-test",
            resource_type=ResourceType.S3_BUCKET,
            region="us-east-1",
            account_id="123456789012",
        )
        
        iam_resource = AWSResource(
            resource_id="role-test",
            resource_type=ResourceType.IAM_ROLE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        assert policy.applies_to_resource(ec2_resource) is True
        assert policy.applies_to_resource(s3_resource) is True
        assert policy.applies_to_resource(iam_resource) is False


@pytest.mark.unit
class TestPolicyEvaluationEngine:
    """Tests for PolicyEvaluationEngine."""
    
    def test_load_policies(self):
        """Test loading policies into the engine."""
        engine = PolicyEvaluationEngine()
        
        policies = [
            Policy(
                policy_id="pol-001",
                name="Tagging Policy",
                description="Require Environment tag",
                policy_type=PolicyType.TAGGING,
                resource_types=["ec2:instance"],
                conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
                remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
            ),
            Policy(
                policy_id="pol-002",
                name="State Policy",
                description="Instances should be running",
                policy_type=PolicyType.COMPLIANCE,
                resource_types=["ec2:instance"],
                conditions=[Condition(field="state", operator="eq", value="running")],
                remediation=RemediationConfig(auto_remediate=True, action_type="start_instance"),
            ),
        ]
        
        engine.load_policies(policies)
        assert len(engine._policies) == 2
    
    def test_load_invalid_policy_raises_error(self):
        """Test loading invalid policy raises ValueError."""
        engine = PolicyEvaluationEngine()
        
        # Create an invalid policy by bypassing validators
        invalid_policy = Policy.construct(
            policy_id="",  # Empty ID is invalid
            name="Test",
            description="Test",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance"],
            conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
            remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
        )
        
        with pytest.raises(ValueError, match="Invalid policy"):
            engine.load_policies([invalid_policy])
    
    def test_evaluate_compliant_resource(self):
        """Test evaluating a compliant resource."""
        engine = PolicyEvaluationEngine()
        
        policy = Policy(
            policy_id="pol-001",
            name="Tagging Policy",
            description="Require Environment tag",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance"],
            conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
            remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
        )
        
        engine.load_policies([policy])
        
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "production"},
        )
        
        results = engine.evaluate_resource(resource)
        assert len(results) == 1
        assert results[0].compliant is True
        assert len(results[0].violations) == 0
        assert results[0].recommended_action is None
    
    def test_evaluate_non_compliant_resource(self):
        """Test evaluating a non-compliant resource."""
        engine = PolicyEvaluationEngine()
        
        policy = Policy(
            policy_id="pol-001",
            name="Tagging Policy",
            description="Require Environment tag",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance"],
            conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
            remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
        )
        
        engine.load_policies([policy])
        
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={},  # Missing Environment tag
        )
        
        results = engine.evaluate_resource(resource)
        assert len(results) == 1
        assert results[0].compliant is False
        assert len(results[0].violations) == 1
        assert results[0].violations[0].policy_id == "pol-001"
        assert results[0].recommended_action == "add_tag"
    
    def test_evaluate_resource_against_multiple_policies(self):
        """Test evaluating a resource against multiple policies."""
        engine = PolicyEvaluationEngine()
        
        policies = [
            Policy(
                policy_id="pol-001",
                name="Tagging Policy",
                description="Require Environment tag",
                policy_type=PolicyType.TAGGING,
                resource_types=["ec2:instance"],
                conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
                remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
            ),
            Policy(
                policy_id="pol-002",
                name="State Policy",
                description="Instances should be running",
                policy_type=PolicyType.COMPLIANCE,
                resource_types=["ec2:instance"],
                conditions=[Condition(field="state", operator="eq", value="running")],
                remediation=RemediationConfig(auto_remediate=True, action_type="start_instance"),
            ),
        ]
        
        engine.load_policies(policies)
        
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "production"},
            state=ResourceState.RUNNING,
        )
        
        results = engine.evaluate_resource(resource)
        assert len(results) == 2
        assert all(r.compliant for r in results)
    
    def test_evaluate_all_resources(self):
        """Test evaluating multiple resources."""
        engine = PolicyEvaluationEngine()
        
        policy = Policy(
            policy_id="pol-001",
            name="Tagging Policy",
            description="Require Environment tag",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance"],
            conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
            remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
        )
        
        engine.load_policies([policy])
        
        resources = [
            AWSResource(
                resource_id="i-test-1",
                resource_type=ResourceType.EC2_INSTANCE,
                region="us-east-1",
                account_id="123456789012",
                tags={"Environment": "production"},
            ),
            AWSResource(
                resource_id="i-test-2",
                resource_type=ResourceType.EC2_INSTANCE,
                region="us-east-1",
                account_id="123456789012",
                tags={},
            ),
        ]
        
        results = engine.evaluate_all_resources(resources)
        assert len(results) == 2
        assert results[0].compliant is True
        assert results[1].compliant is False
    
    def test_evaluate_resource_not_applicable(self):
        """Test evaluating a resource that doesn't match policy resource types."""
        engine = PolicyEvaluationEngine()
        
        policy = Policy(
            policy_id="pol-001",
            name="EC2 Policy",
            description="EC2-specific policy",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance"],
            conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
            remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
        )
        
        engine.load_policies([policy])
        
        # S3 bucket - policy doesn't apply
        resource = AWSResource(
            resource_id="bucket-test",
            resource_type=ResourceType.S3_BUCKET,
            region="us-east-1",
            account_id="123456789012",
        )
        
        results = engine.evaluate_resource(resource)
        assert len(results) == 0  # No applicable policies
    
    def test_validate_policy(self):
        """Test the validate_policy method."""
        engine = PolicyEvaluationEngine()
        
        valid_policy = Policy(
            policy_id="pol-001",
            name="Test Policy",
            description="Test",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance"],
            conditions=[Condition(field="tags.Environment", operator="exists", value=True)],
            remediation=RemediationConfig(auto_remediate=False, action_type="add_tag"),
        )
        
        is_valid, errors = engine.validate_policy(valid_policy)
        assert is_valid is True
        assert len(errors) == 0
