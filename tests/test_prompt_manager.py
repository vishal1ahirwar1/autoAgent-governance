"""Unit tests for PromptManager."""

import time
from datetime import datetime, timedelta

import pytest

from governance_agent.models import (
    AWSResource,
    ActionType,
    ConfirmationRequest,
    DefaultBehavior,
    Priority,
    RemediationAction,
    ResourceState,
    ResourceType,
    UserResponse,
)
from governance_agent.prompt_manager import PromptContext, PromptManager


@pytest.fixture
def prompt_manager():
    """Create a PromptManager instance for testing."""
    return PromptManager(default_timeout=60)


@pytest.fixture
def sample_resource():
    """Create a sample AWS resource for testing."""
    return AWSResource(
        resource_id="i-1234567890abcdef0",
        resource_type=ResourceType.EC2_INSTANCE,
        region="us-east-1",
        account_id="123456789012",
        tags={"Environment": "test", "Owner": "admin"},
        state=ResourceState.RUNNING,
        discovered_at=datetime.utcnow(),
        last_checked=datetime.utcnow(),
    )


@pytest.fixture
def sample_action(sample_resource):
    """Create a sample remediation action for testing."""
    return RemediationAction(
        action_id="action-123",
        action_type=ActionType.ADD_TAG,
        target_resource=sample_resource,
        parameters={"tag_key": "Compliance", "tag_value": "Required"},
    )


def test_create_prompt_includes_context(prompt_manager, sample_resource):
    """Test that created prompts include all context information."""
    context = PromptContext(
        reason="missing_required_tags",
        resource=sample_resource,
        additional_info={"missing_tags": ["Compliance", "CostCenter"]},
    )
    
    prompt = prompt_manager.create_prompt(
        context=context,
        options=["add_tags", "ignore", "escalate"],
        priority=Priority.HIGH,
    )
    
    assert prompt.prompt_id is not None
    assert "missing_required_tags" in prompt.context
    assert "i-1234567890abcdef0" in prompt.context
    assert "ec2:instance" in prompt.context
    assert "us-east-1" in prompt.context
    assert "123456789012" in prompt.context
    assert "missing_tags" in prompt.context
    assert prompt.resource_details == sample_resource
    assert prompt.options == ["add_tags", "ignore", "escalate"]
    assert prompt.priority == Priority.HIGH


def test_prompt_identifier_uniqueness(prompt_manager):
    """Test that all created prompts have unique identifiers."""
    context = PromptContext(reason="test")
    prompts = [
        prompt_manager.create_prompt(context, ["yes", "no"])
        for _ in range(100)
    ]
    
    prompt_ids = [p.prompt_id for p in prompts]
    assert len(prompt_ids) == len(set(prompt_ids)), "All prompt IDs must be unique"


def test_request_confirmation_structure(prompt_manager, sample_action, sample_resource):
    """Test that confirmation requests have proper structure."""
    confirmation = prompt_manager.request_confirmation(
        action=sample_action,
        resource=sample_resource,
        impact_assessment="Low risk - only adds a tag",
        default_behavior=DefaultBehavior.REJECT,
        priority=Priority.HIGH,
    )
    
    assert isinstance(confirmation, ConfirmationRequest)
    assert confirmation.prompt_id is not None
    assert "Confirmation required" in confirmation.context
    assert "i-1234567890abcdef0" in confirmation.context
    assert "add_tag" in confirmation.action_description
    assert confirmation.impact_assessment == "Low risk - only adds a tag"
    assert confirmation.default_behavior == DefaultBehavior.REJECT
    assert confirmation.priority == Priority.HIGH
    assert "approve" in confirmation.options
    assert "reject" in confirmation.options


def test_prompt_prioritization_order(prompt_manager):
    """Test that prompts are prioritized correctly."""
    context = PromptContext(reason="test")
    
    # Create prompts with different priorities
    low_prompt = prompt_manager.create_prompt(context, ["yes"], priority=Priority.LOW)
    high_prompt = prompt_manager.create_prompt(context, ["yes"], priority=Priority.HIGH)
    critical_prompt = prompt_manager.create_prompt(context, ["yes"], priority=Priority.CRITICAL)
    medium_prompt = prompt_manager.create_prompt(context, ["yes"], priority=Priority.MEDIUM)
    
    # Get pending prompts (should be sorted by priority)
    pending = prompt_manager.get_pending_prompts()
    
    assert len(pending) == 4
    assert pending[0].prompt_id == critical_prompt.prompt_id
    assert pending[1].prompt_id == high_prompt.prompt_id
    assert pending[2].prompt_id == medium_prompt.prompt_id
    assert pending[3].prompt_id == low_prompt.prompt_id


def test_submit_valid_response(prompt_manager):
    """Test submitting a valid user response."""
    context = PromptContext(reason="test")
    prompt = prompt_manager.create_prompt(context, ["yes", "no"])
    
    response = UserResponse(
        prompt_id=prompt.prompt_id,
        user_id="user-123",
        response="yes",
    )
    
    result = prompt_manager.submit_response(response)
    
    assert result is True
    assert prompt_manager.get_response(prompt.prompt_id) == response
    assert len(prompt_manager.get_pending_prompts()) == 0


def test_submit_invalid_response_option(prompt_manager):
    """Test that invalid response options are rejected."""
    context = PromptContext(reason="test")
    prompt = prompt_manager.create_prompt(context, ["yes", "no"])
    
    response = UserResponse(
        prompt_id=prompt.prompt_id,
        user_id="user-123",
        response="maybe",  # Not in options
    )
    
    result = prompt_manager.submit_response(response)
    
    assert result is False
    assert prompt_manager.get_response(prompt.prompt_id) is None
    assert len(prompt_manager.get_pending_prompts()) == 1


def test_submit_response_to_nonexistent_prompt(prompt_manager):
    """Test submitting a response to a non-existent prompt."""
    response = UserResponse(
        prompt_id="nonexistent-id",
        user_id="user-123",
        response="yes",
    )
    
    result = prompt_manager.submit_response(response)
    
    assert result is False


def test_approval_workflow(prompt_manager, sample_action, sample_resource):
    """Test that approval workflow executes callback."""
    confirmation = prompt_manager.request_confirmation(
        action=sample_action,
        resource=sample_resource,
        impact_assessment="Low risk",
    )
    
    # Register approval callback
    callback_executed = {"value": False}
    
    def approval_callback(prompt, response):
        callback_executed["value"] = True
        assert response.response == "approve"
    
    prompt_manager.register_approval_callback(confirmation.prompt_id, approval_callback)
    
    # Submit approval response
    response = UserResponse(
        prompt_id=confirmation.prompt_id,
        user_id="user-123",
        response="approve",
    )
    
    prompt_manager.submit_response(response)
    
    assert callback_executed["value"] is True


def test_rejection_workflow(prompt_manager, sample_action, sample_resource):
    """Test that rejection workflow executes callback."""
    confirmation = prompt_manager.request_confirmation(
        action=sample_action,
        resource=sample_resource,
        impact_assessment="Low risk",
    )
    
    # Register rejection callback
    callback_executed = {"value": False}
    
    def rejection_callback(prompt, response):
        callback_executed["value"] = True
        assert response.response == "reject"
    
    prompt_manager.register_rejection_callback(confirmation.prompt_id, rejection_callback)
    
    # Submit rejection response
    response = UserResponse(
        prompt_id=confirmation.prompt_id,
        user_id="user-123",
        response="reject",
    )
    
    prompt_manager.submit_response(response)
    
    assert callback_executed["value"] is True


def test_timeout_with_approve_default(prompt_manager, sample_action, sample_resource):
    """Test timeout behavior with APPROVE default."""
    confirmation = prompt_manager.request_confirmation(
        action=sample_action,
        resource=sample_resource,
        impact_assessment="Low risk",
        default_behavior=DefaultBehavior.APPROVE,
        timeout=1,  # 1 second timeout
    )
    
    # Register approval callback
    callback_executed = {"value": False}
    
    def approval_callback(prompt, response):
        callback_executed["value"] = True
        assert response.user_id == "SYSTEM"
    
    prompt_manager.register_approval_callback(confirmation.prompt_id, approval_callback)
    
    # Wait for timeout
    time.sleep(2)
    
    # Handle timeout
    result = prompt_manager.handle_timeout(confirmation.prompt_id)
    
    assert result == DefaultBehavior.APPROVE.value
    assert callback_executed["value"] is True


def test_timeout_with_reject_default(prompt_manager, sample_action, sample_resource):
    """Test timeout behavior with REJECT default."""
    confirmation = prompt_manager.request_confirmation(
        action=sample_action,
        resource=sample_resource,
        impact_assessment="Low risk",
        default_behavior=DefaultBehavior.REJECT,
        timeout=1,  # 1 second timeout
    )
    
    # Register rejection callback
    callback_executed = {"value": False}
    
    def rejection_callback(prompt, response):
        callback_executed["value"] = True
        assert response.user_id == "SYSTEM"
    
    prompt_manager.register_rejection_callback(confirmation.prompt_id, rejection_callback)
    
    # Wait for timeout
    time.sleep(2)
    
    # Handle timeout
    result = prompt_manager.handle_timeout(confirmation.prompt_id)
    
    assert result == DefaultBehavior.REJECT.value
    assert callback_executed["value"] is True


def test_timeout_with_escalate_default(prompt_manager, sample_action, sample_resource):
    """Test timeout behavior with ESCALATE default."""
    confirmation = prompt_manager.request_confirmation(
        action=sample_action,
        resource=sample_resource,
        impact_assessment="High risk",
        default_behavior=DefaultBehavior.ESCALATE,
        timeout=1,  # 1 second timeout
    )
    
    # Wait for timeout
    time.sleep(2)
    
    # Handle timeout
    result = prompt_manager.handle_timeout(confirmation.prompt_id)
    
    assert result == DefaultBehavior.ESCALATE.value
    # ESCALATE doesn't execute callbacks, just records the response


def test_cancel_prompt(prompt_manager):
    """Test cancelling a pending prompt."""
    context = PromptContext(reason="test")
    prompt = prompt_manager.create_prompt(context, ["yes", "no"])
    
    # Register callbacks
    prompt_manager.register_approval_callback(prompt.prompt_id, lambda p, r: None)
    prompt_manager.register_rejection_callback(prompt.prompt_id, lambda p, r: None)
    
    result = prompt_manager.cancel_prompt(prompt.prompt_id)
    
    assert result is True
    assert len(prompt_manager.get_pending_prompts()) == 0
    # Callbacks should be cleaned up
    assert prompt.prompt_id not in prompt_manager._approval_callbacks
    assert prompt.prompt_id not in prompt_manager._rejection_callbacks


def test_cleanup_expired_prompts(prompt_manager):
    """Test automatic cleanup of expired prompts."""
    context = PromptContext(reason="test")
    
    # Create prompts with very short timeout
    prompt1 = prompt_manager.create_prompt(context, ["yes"], timeout=1)
    prompt2 = prompt_manager.create_prompt(context, ["yes"], timeout=1)
    
    assert len(prompt_manager.get_pending_prompts()) == 2
    
    # Wait for expiration
    time.sleep(2)
    
    # Cleanup expired prompts
    cleaned = prompt_manager.cleanup_expired_prompts()
    
    assert cleaned == 2
    assert len(prompt_manager.get_pending_prompts()) == 0


def test_expired_prompt_not_in_pending(prompt_manager):
    """Test that expired prompts are filtered from pending list."""
    context = PromptContext(reason="test")
    
    # Create prompt with short timeout
    prompt = prompt_manager.create_prompt(context, ["yes"], timeout=1)
    
    assert len(prompt_manager.get_pending_prompts()) == 1
    
    # Wait for expiration
    time.sleep(2)
    
    # Expired prompt should not appear in pending list
    assert len(prompt_manager.get_pending_prompts()) == 0


def test_cannot_respond_to_expired_prompt(prompt_manager):
    """Test that responses to expired prompts are rejected."""
    context = PromptContext(reason="test")
    prompt = prompt_manager.create_prompt(context, ["yes"], timeout=1)
    
    # Wait for expiration
    time.sleep(2)
    
    response = UserResponse(
        prompt_id=prompt.prompt_id,
        user_id="user-123",
        response="yes",
    )
    
    result = prompt_manager.submit_response(response)
    
    assert result is False
