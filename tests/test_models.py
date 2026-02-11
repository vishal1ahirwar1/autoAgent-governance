"""Unit tests for core data models."""

import pytest
from datetime import datetime, timedelta

from governance_agent.models import (
    AWSResource,
    ResourceType,
    ResourceState,
    Policy,
    PolicyType,
    Severity,
    Condition,
    RemediationConfig,
    Violation,
    EvaluationResult,
    Prompt,
    PromptType,
    Priority,
    UserResponse,
    ConfirmationRequest,
    DefaultBehavior,
    RemediationAction,
    ActionType,
    ExecutionResult,
    ExecutionStatus,
    AuditEntry,
    EventType,
    ComplianceReport,
    TimePeriod,
    Configuration,
    NotificationChannel,
    ChannelType,
    StorageConfig,
    RetryConfig,
)


@pytest.mark.unit
class TestAWSResource:
    """Tests for AWSResource model."""
    
    def test_create_resource(self):
        """Test creating a basic AWS resource."""
        resource = AWSResource(
            resource_id="i-1234567890abcdef0",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Name": "test-instance", "Environment": "dev"},
            state=ResourceState.RUNNING,
        )
        
        assert resource.resource_id == "i-1234567890abcdef0"
        assert resource.resource_type == ResourceType.EC2_INSTANCE
        assert resource.region == "us-east-1"
        assert resource.account_id == "123456789012"
        assert resource.tags["Name"] == "test-instance"
        assert resource.state == ResourceState.RUNNING
        assert isinstance(resource.discovered_at, datetime)
        assert isinstance(resource.last_checked, datetime)
    
    def test_resource_serialization(self):
        """Test resource can be serialized to JSON."""
        resource = AWSResource(
            resource_id="bucket-123",
            resource_type=ResourceType.S3_BUCKET,
            region="us-west-2",
            account_id="123456789012",
        )
        
        json_data = resource.model_dump()
        assert json_data["resource_id"] == "bucket-123"
        assert json_data["resource_type"] == "s3:bucket"


@pytest.mark.unit
class TestPolicy:
    """Tests for Policy model."""
    
    def test_create_policy(self):
        """Test creating a governance policy."""
        policy = Policy(
            policy_id="pol-001",
            name="Require Environment Tag",
            description="All resources must have an Environment tag",
            policy_type=PolicyType.TAGGING,
            resource_types=["ec2:instance", "s3:bucket"],
            conditions=[
                Condition(field="tags.Environment", operator="exists", value=True)
            ],
            remediation=RemediationConfig(
                auto_remediate=False,
                action_type="add_tag",
                parameters={"tag_key": "Environment", "tag_value": "untagged"},
            ),
            requires_confirmation=True,
            severity=Severity.MEDIUM,
        )
        
        assert policy.policy_id == "pol-001"
        assert policy.policy_type == PolicyType.TAGGING
        assert len(policy.conditions) == 1
        assert policy.severity == Severity.MEDIUM
    
    def test_evaluation_result(self):
        """Test creating an evaluation result."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        policy = Policy(
            policy_id="pol-001",
            name="Test Policy",
            description="Test",
            policy_type=PolicyType.SECURITY,
            resource_types=["ec2:instance"],
            conditions=[Condition(field="state", operator="eq", value="running")],
            remediation=RemediationConfig(auto_remediate=False, action_type="stop"),
        )
        
        result = EvaluationResult(
            resource=resource,
            policy=policy,
            compliant=False,
            violations=[
                Violation(
                    policy_id="pol-001",
                    condition=policy.conditions[0],
                    actual_value="stopped",
                    message="Resource is not running",
                )
            ],
            recommended_action="stop_resource",
        )
        
        assert result.compliant is False
        assert len(result.violations) == 1
        assert result.recommended_action == "stop_resource"


@pytest.mark.unit
class TestPrompt:
    """Tests for Prompt models."""
    
    def test_create_prompt(self):
        """Test creating a basic prompt."""
        expires = datetime.utcnow() + timedelta(hours=2)
        prompt = Prompt(
            prompt_type=PromptType.INPUT_REQUEST,
            context="Need input for resource tagging",
            options=["approve", "reject", "defer"],
            expires_at=expires,
            priority=Priority.HIGH,
        )
        
        assert prompt.prompt_id is not None
        assert prompt.prompt_type == PromptType.INPUT_REQUEST
        assert len(prompt.options) == 3
        assert prompt.priority == Priority.HIGH
    
    def test_confirmation_request(self):
        """Test creating a confirmation request."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        confirmation = ConfirmationRequest(
            context="Remediation required for policy violation",
            resource_details=resource,
            action_description="Stop EC2 instance i-test",
            impact_assessment="Instance will be stopped, affecting availability",
            default_behavior=DefaultBehavior.REJECT,
        )
        
        assert confirmation.prompt_type == PromptType.CONFIRMATION
        assert confirmation.action_description == "Stop EC2 instance i-test"
        assert confirmation.default_behavior == DefaultBehavior.REJECT
        assert "approve" in confirmation.options
        assert "reject" in confirmation.options
    
    def test_user_response(self):
        """Test creating a user response."""
        response = UserResponse(
            prompt_id="prompt-123",
            user_id="user-456",
            response="approve",
        )
        
        assert response.prompt_id == "prompt-123"
        assert response.user_id == "user-456"
        assert response.response == "approve"
        assert isinstance(response.timestamp, datetime)


@pytest.mark.unit
class TestRemediationAction:
    """Tests for RemediationAction models."""
    
    def test_create_action(self):
        """Test creating a remediation action."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        action = RemediationAction(
            action_id="action-001",
            action_type=ActionType.ADD_TAG,
            target_resource=resource,
            parameters={"tag_key": "Environment", "tag_value": "production"},
            approved_by="user-123",
            approved_at=datetime.utcnow(),
        )
        
        assert action.action_id == "action-001"
        assert action.action_type == ActionType.ADD_TAG
        assert action.parameters["tag_key"] == "Environment"
    
    def test_execution_result(self):
        """Test creating an execution result."""
        resource = AWSResource(
            resource_id="i-test",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        action = RemediationAction(
            action_id="action-001",
            action_type=ActionType.STOP_RESOURCE,
            target_resource=resource,
        )
        
        result = ExecutionResult(
            execution_id="exec-001",
            action=action,
            success=True,
            changes_applied=["Stopped instance i-test"],
            status=ExecutionStatus.SUCCESS,
        )
        
        assert result.success is True
        assert result.status == ExecutionStatus.SUCCESS
        assert len(result.changes_applied) == 1


@pytest.mark.unit
class TestAuditModels:
    """Tests for audit and reporting models."""
    
    def test_audit_entry(self):
        """Test creating an audit entry."""
        entry = AuditEntry(
            entry_id="audit-001",
            event_type=EventType.ACTION_EXECUTED,
            actor="user-123",
            action="stop_instance",
            result="success",
            metadata={"instance_id": "i-test", "region": "us-east-1"},
        )
        
        assert entry.entry_id == "audit-001"
        assert entry.event_type == EventType.ACTION_EXECUTED
        assert entry.actor == "user-123"
        assert entry.metadata["instance_id"] == "i-test"
    
    def test_compliance_report(self):
        """Test creating a compliance report."""
        period = TimePeriod(
            start=datetime.utcnow() - timedelta(days=7),
            end=datetime.utcnow(),
        )
        
        report = ComplianceReport(
            period=period,
            total_resources=100,
            compliant_resources=85,
            violations_by_policy={"pol-001": 10, "pol-002": 5},
            remediations_executed=12,
            user_confirmations=8,
            compliance_rate=0.85,
        )
        
        assert report.total_resources == 100
        assert report.compliant_resources == 85
        assert report.compliance_rate == 0.85
        assert report.violations_by_policy["pol-001"] == 10


@pytest.mark.unit
class TestConfiguration:
    """Tests for configuration models."""
    
    def test_create_configuration(self):
        """Test creating a complete configuration."""
        config = Configuration(
            aws_regions=["us-east-1", "us-west-2"],
            aws_accounts=["123456789012"],
            discovery_interval=300,
            notification_channels=[
                NotificationChannel(
                    channel_type=ChannelType.EMAIL,
                    endpoint="admin@example.com",
                    severity_threshold=Severity.HIGH,
                )
            ],
            policy_source="s3://my-bucket/policies/",
            audit_storage=StorageConfig(
                dynamodb_table="governance-audit",
                s3_bucket="governance-archive",
                archive_after_days=90,
            ),
            retry_policy=RetryConfig(
                max_attempts=3,
                initial_delay=1.0,
                backoff_multiplier=2.0,
                max_delay=30.0,
            ),
            timeout_defaults={"confirmation": 3600, "api_call": 30},
            auto_remediation_threshold=Severity.LOW,
        )
        
        assert len(config.aws_regions) == 2
        assert config.discovery_interval == 300
        assert len(config.notification_channels) == 1
        assert config.retry_policy.max_attempts == 3
        assert config.auto_remediation_threshold == Severity.LOW
