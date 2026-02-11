"""Unit tests for the AuditLogger class."""

import json
from datetime import datetime, timedelta
from unittest.mock import Mock, MagicMock, call

import pytest

from governance_agent.audit_logger import AuditLogger
from governance_agent.models import (
    AuditEntry,
    EventType,
    TimePeriod,
    AWSResource,
    ResourceType,
    ResourceState,
    EvaluationResult,
    Policy,
    PolicyType,
    Severity,
    Condition,
    RemediationConfig,
    Prompt,
    PromptType,
    Priority,
    UserResponse,
    ExecutionResult,
    RemediationAction,
    ActionType,
    ExecutionStatus,
)


@pytest.fixture
def mock_dynamodb_client():
    """Create a mock DynamoDB client."""
    client = Mock()
    client.batch_writer = MagicMock()
    return client


@pytest.fixture
def mock_s3_client():
    """Create a mock S3 client."""
    return Mock()


@pytest.fixture
def audit_logger(mock_dynamodb_client, mock_s3_client):
    """Create an AuditLogger instance with mocked clients."""
    return AuditLogger(
        dynamodb_client=mock_dynamodb_client,
        s3_client=mock_s3_client,
        dynamodb_table_name="test-audit-table",
        s3_bucket_name="test-audit-bucket",
        batch_size=5,
    )


@pytest.fixture
def sample_resource():
    """Create a sample AWS resource."""
    return AWSResource(
        resource_id="i-1234567890abcdef0",
        resource_type=ResourceType.EC2_INSTANCE,
        region="us-east-1",
        account_id="123456789012",
        tags={"Environment": "test"},
        state=ResourceState.RUNNING,
    )


@pytest.fixture
def sample_policy():
    """Create a sample policy."""
    return Policy(
        policy_id="pol-001",
        name="Test Policy",
        description="Test policy description",
        policy_type=PolicyType.TAGGING,
        resource_types=["ec2:instance"],
        conditions=[
            Condition(field="tags.Environment", operator="exists", value=True)
        ],
        remediation=RemediationConfig(
            auto_remediate=False,
            action_type="add_tag",
        ),
        severity=Severity.MEDIUM,
    )


def test_audit_logger_initialization():
    """Test AuditLogger initialization."""
    logger = AuditLogger(
        dynamodb_table_name="test-table",
        s3_bucket_name="test-bucket",
        batch_size=10,
    )
    
    assert logger.dynamodb_table_name == "test-table"
    assert logger.s3_bucket_name == "test-bucket"
    assert logger.batch_size == 10
    assert len(logger._batch_buffer) == 0
    assert len(logger._recent_entries) == 0


def test_log_discovery(audit_logger, sample_resource):
    """Test logging resource discovery events."""
    resources = [sample_resource]
    
    audit_logger.log_discovery(resources)
    
    # Check that entry was added to recent entries
    assert len(audit_logger._recent_entries) == 1
    entry = audit_logger._recent_entries[0]
    
    assert entry.event_type == EventType.RESOURCE_DISCOVERED
    assert entry.actor == "SYSTEM"
    assert "Discovered 1 resources" in entry.result
    assert entry.metadata["resource_count"] == 1


def test_log_evaluation(audit_logger, sample_resource, sample_policy):
    """Test logging policy evaluation events."""
    evaluation_result = EvaluationResult(
        resource=sample_resource,
        policy=sample_policy,
        compliant=True,
        violations=[],
    )
    
    audit_logger.log_evaluation(evaluation_result)
    
    # Check that entry was added
    assert len(audit_logger._recent_entries) == 1
    entry = audit_logger._recent_entries[0]
    
    assert entry.event_type == EventType.POLICY_EVALUATED
    assert entry.actor == "SYSTEM"
    assert entry.result == "COMPLIANT"
    assert entry.resource == sample_resource
    assert entry.metadata["policy_id"] == "pol-001"


def test_log_prompt(audit_logger, sample_resource):
    """Test logging prompt creation events."""
    prompt = Prompt(
        prompt_type=PromptType.INPUT_REQUEST,
        context="Test prompt context",
        resource_details=sample_resource,
        options=["option1", "option2"],
        expires_at=datetime.utcnow() + timedelta(hours=1),
        priority=Priority.HIGH,
    )
    
    audit_logger.log_prompt(prompt)
    
    # Check that entry was added
    assert len(audit_logger._recent_entries) == 1
    entry = audit_logger._recent_entries[0]
    
    assert entry.event_type == EventType.PROMPT_CREATED
    assert entry.actor == "SYSTEM"
    assert entry.resource == sample_resource
    assert entry.metadata["prompt_id"] == prompt.prompt_id


def test_log_user_response(audit_logger):
    """Test logging user response events."""
    response = UserResponse(
        prompt_id="prompt-123",
        user_id="user-456",
        response="approve",
    )
    
    audit_logger.log_user_response(response)
    
    # Check that entry was added
    assert len(audit_logger._recent_entries) == 1
    entry = audit_logger._recent_entries[0]
    
    assert entry.event_type == EventType.USER_RESPONSE
    assert entry.actor == "user-456"
    assert entry.result == "approve"
    assert entry.metadata["prompt_id"] == "prompt-123"


def test_log_execution_success(audit_logger, sample_resource):
    """Test logging successful action execution."""
    action = RemediationAction(
        action_id="action-123",
        action_type=ActionType.ADD_TAG,
        target_resource=sample_resource,
        parameters={"key": "Owner", "value": "admin"},
        approved_by="user-456",
    )
    
    execution_result = ExecutionResult(
        execution_id="exec-123",
        action=action,
        success=True,
        changes_applied=["Added tag Owner=admin"],
        status=ExecutionStatus.SUCCESS,
    )
    
    audit_logger.log_execution(execution_result)
    
    # Check that entry was added
    assert len(audit_logger._recent_entries) == 1
    entry = audit_logger._recent_entries[0]
    
    assert entry.event_type == EventType.ACTION_EXECUTED
    assert entry.actor == "user-456"
    assert entry.result == "SUCCESS"
    assert entry.metadata["success"] is True


def test_log_execution_failure(audit_logger, sample_resource):
    """Test logging failed action execution."""
    action = RemediationAction(
        action_id="action-123",
        action_type=ActionType.DELETE_RESOURCE,
        target_resource=sample_resource,
    )
    
    execution_result = ExecutionResult(
        execution_id="exec-123",
        action=action,
        success=False,
        error_message="Permission denied",
        status=ExecutionStatus.FAILED,
    )
    
    audit_logger.log_execution(execution_result)
    
    # Check that entry was added
    assert len(audit_logger._recent_entries) == 1
    entry = audit_logger._recent_entries[0]
    
    assert entry.event_type == EventType.ACTION_FAILED
    assert entry.actor == "SYSTEM"
    assert "FAILED" in entry.result
    assert entry.metadata["error_message"] == "Permission denied"


def test_log_error(audit_logger):
    """Test logging error events."""
    audit_logger.log_error(
        "Test error message",
        context={"component": "discovery", "details": "Connection timeout"}
    )
    
    # Check that entry was added
    assert len(audit_logger._recent_entries) == 1
    entry = audit_logger._recent_entries[0]
    
    assert entry.event_type == EventType.ERROR_OCCURRED
    assert entry.actor == "SYSTEM"
    assert entry.result == "Test error message"
    assert entry.metadata["component"] == "discovery"


def test_batch_writing(audit_logger, sample_resource):
    """Test that entries are batched before writing."""
    # Add 4 entries (batch size is 5)
    for i in range(4):
        audit_logger.log_discovery([sample_resource])
    
    # Buffer should have 4 entries
    assert len(audit_logger._batch_buffer) == 4
    
    # Add one more to trigger flush
    audit_logger.log_discovery([sample_resource])
    
    # Buffer should be empty after flush
    assert len(audit_logger._batch_buffer) == 0
    
    # All entries should be in recent entries
    assert len(audit_logger._recent_entries) == 5


def test_manual_flush(audit_logger, sample_resource):
    """Test manual flushing of the batch buffer."""
    # Add 2 entries (less than batch size)
    audit_logger.log_discovery([sample_resource])
    audit_logger.log_discovery([sample_resource])
    
    assert len(audit_logger._batch_buffer) == 2
    
    # Manually flush
    audit_logger.flush()
    
    # Buffer should be empty
    assert len(audit_logger._batch_buffer) == 0


def test_get_recent_entries(audit_logger, sample_resource):
    """Test retrieving recent entries."""
    # Add multiple entries
    for i in range(10):
        audit_logger.log_discovery([sample_resource])
    
    # Get recent entries with limit
    recent = audit_logger.get_recent_entries(limit=5)
    
    assert len(recent) == 5
    # Should return the most recent entries
    assert all(isinstance(entry, AuditEntry) for entry in recent)


def test_get_entries_by_type(audit_logger, sample_resource):
    """Test filtering entries by event type."""
    # Add different types of entries
    audit_logger.log_discovery([sample_resource])
    audit_logger.log_error("Test error")
    audit_logger.log_discovery([sample_resource])
    
    # Get only discovery entries
    discovery_entries = audit_logger.get_entries_by_type(EventType.RESOURCE_DISCOVERED)
    
    assert len(discovery_entries) == 2
    assert all(entry.event_type == EventType.RESOURCE_DISCOVERED for entry in discovery_entries)


def test_generate_compliance_report(audit_logger, sample_resource, sample_policy):
    """Test generating a compliance report."""
    # Create time period
    start_time = datetime.utcnow() - timedelta(hours=1)
    end_time = datetime.utcnow() + timedelta(hours=1)
    period = TimePeriod(start=start_time, end=end_time)
    
    # Add some evaluation entries
    compliant_result = EvaluationResult(
        resource=sample_resource,
        policy=sample_policy,
        compliant=True,
        violations=[],
    )
    audit_logger.log_evaluation(compliant_result)
    
    # Add a user response
    response = UserResponse(
        prompt_id="prompt-123",
        user_id="user-456",
        response="approve",
    )
    audit_logger.log_user_response(response)
    
    # Generate report
    report = audit_logger.generate_compliance_report(period)
    
    assert report.total_resources == 1
    assert report.compliant_resources == 1
    assert report.compliance_rate == 1.0
    assert report.user_confirmations == 1


def test_format_report_as_text(audit_logger):
    """Test formatting a compliance report as text."""
    period = TimePeriod(
        start=datetime(2024, 1, 1, 0, 0, 0),
        end=datetime(2024, 1, 31, 23, 59, 59),
    )
    
    report = audit_logger.generate_compliance_report(period)
    text = audit_logger.format_report_as_text(report)
    
    assert "AWS GOVERNANCE COMPLIANCE REPORT" in text
    assert "Report Period:" in text
    assert "Compliance Rate:" in text


def test_export_report_to_json(audit_logger):
    """Test exporting a compliance report as JSON."""
    period = TimePeriod(
        start=datetime.utcnow() - timedelta(hours=1),
        end=datetime.utcnow(),
    )
    
    report = audit_logger.generate_compliance_report(period)
    json_str = audit_logger.export_report_to_json(report)
    
    # Verify it's valid JSON
    parsed = json.loads(json_str)
    assert "total_resources" in parsed
    assert "compliance_rate" in parsed


def test_recent_entries_cache_limit(audit_logger, sample_resource):
    """Test that recent entries cache respects the maximum size."""
    # Set a small max size for testing
    audit_logger._max_recent_entries = 10
    
    # Add more entries than the limit
    for i in range(15):
        audit_logger.log_discovery([sample_resource])
    
    # Should only keep the most recent entries
    assert len(audit_logger._recent_entries) == 10
