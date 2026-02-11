"""Prompt and Confirmation Manager for user interactions."""

from datetime import datetime, timedelta
from enum import Enum
from typing import Callable, Dict, List, Optional
from uuid import uuid4

from .models import (
    AWSResource,
    ConfirmationRequest,
    DefaultBehavior,
    NotificationChannelConfig,
    NotificationMessage,
    NotificationSeverity,
    Priority,
    Prompt,
    PromptType,
    RemediationAction,
    UserResponse,
)
from .notification_channels import NotificationChannel, NotificationChannelFactory


class ResponseAction(str, Enum):
    """Actions that can be taken based on user responses."""
    
    APPROVED = "approved"
    REJECTED = "rejected"
    TIMEOUT = "timeout"


class PromptContext:
    """Context information for creating a prompt."""
    
    def __init__(
        self,
        reason: str,
        resource: Optional[AWSResource] = None,
        additional_info: Optional[Dict] = None,
    ):
        """Initialize prompt context.
        
        Args:
            reason: The reason for the prompt
            resource: The AWS resource related to the prompt
            additional_info: Additional context information
        """
        self.reason = reason
        self.resource = resource
        self.additional_info = additional_info or {}


class PromptManager:
    """Manages user prompts and confirmation requests."""
    
    def __init__(
        self,
        default_timeout: int = 3600,
        notification_channels: Optional[List[NotificationChannelConfig]] = None,
    ):
        """Initialize the PromptManager.
        
        Args:
            default_timeout: Default timeout in seconds for prompts (default: 1 hour)
            notification_channels: List of notification channel configurations
        """
        self.default_timeout = default_timeout
        self._pending_prompts: Dict[str, Prompt] = {}
        self._responses: Dict[str, UserResponse] = {}
        self._approval_callbacks: Dict[str, Callable] = {}
        self._rejection_callbacks: Dict[str, Callable] = {}
        
        # Initialize notification channels
        self._notification_channels: List[NotificationChannel] = []
        if notification_channels:
            for config in notification_channels:
                try:
                    channel = NotificationChannelFactory.create_channel(config)
                    self._notification_channels.append(channel)
                except Exception as e:
                    print(f"Failed to initialize notification channel {config.channel_type}: {e}")
    
    def create_prompt(
        self,
        context: PromptContext,
        options: List[str],
        priority: Priority = Priority.MEDIUM,
        timeout: Optional[int] = None,
    ) -> Prompt:
        """Create a prompt for user input.
        
        Args:
            context: Context information for the prompt
            options: Available response options
            priority: Priority level of the prompt
            timeout: Timeout in seconds (uses default if not provided)
        
        Returns:
            The created Prompt object
        """
        timeout_seconds = timeout if timeout is not None else self.default_timeout
        expires_at = datetime.utcnow() + timedelta(seconds=timeout_seconds)
        
        # Build context string
        context_str = f"Reason: {context.reason}"
        if context.resource:
            context_str += f"\nResource: {context.resource.resource_type} ({context.resource.resource_id})"
            context_str += f"\nRegion: {context.resource.region}"
            context_str += f"\nAccount: {context.resource.account_id}"
            if context.resource.tags:
                context_str += f"\nTags: {context.resource.tags}"
        
        if context.additional_info:
            for key, value in context.additional_info.items():
                context_str += f"\n{key}: {value}"
        
        prompt = Prompt(
            prompt_type=PromptType.INPUT_REQUEST,
            context=context_str,
            resource_details=context.resource,
            options=options,
            expires_at=expires_at,
            priority=priority,
        )
        
        self._pending_prompts[prompt.prompt_id] = prompt
        
        # Send notifications for the prompt
        self._send_notifications(prompt)
        
        return prompt
    
    def request_confirmation(
        self,
        action: RemediationAction,
        resource: AWSResource,
        impact_assessment: str,
        default_behavior: DefaultBehavior = DefaultBehavior.REJECT,
        priority: Priority = Priority.HIGH,
        timeout: Optional[int] = None,
    ) -> ConfirmationRequest:
        """Request user confirmation for a remediation action.
        
        Args:
            action: The remediation action requiring confirmation
            resource: The AWS resource to be affected
            impact_assessment: Assessment of the action's potential impact
            default_behavior: Behavior if the confirmation times out
            priority: Priority level of the confirmation request
            timeout: Timeout in seconds (uses default if not provided)
        
        Returns:
            The created ConfirmationRequest object
        """
        timeout_seconds = timeout if timeout is not None else self.default_timeout
        expires_at = datetime.utcnow() + timedelta(seconds=timeout_seconds)
        
        # Build action description
        action_description = f"Action: {action.action_type.value}"
        if action.parameters:
            action_description += f"\nParameters: {action.parameters}"
        
        # Build context string
        context_str = f"Confirmation required for remediation action"
        context_str += f"\nResource: {resource.resource_type} ({resource.resource_id})"
        context_str += f"\nRegion: {resource.region}"
        context_str += f"\nAccount: {resource.account_id}"
        if resource.tags:
            context_str += f"\nTags: {resource.tags}"
        
        confirmation = ConfirmationRequest(
            context=context_str,
            resource_details=resource,
            action_description=action_description,
            impact_assessment=impact_assessment,
            default_behavior=default_behavior,
            expires_at=expires_at,
            priority=priority,
        )
        
        self._pending_prompts[confirmation.prompt_id] = confirmation
        
        # Send notifications for the confirmation request
        self._send_notifications(confirmation)
        
        return confirmation
    
    def get_pending_prompts(self) -> List[Prompt]:
        """Get all pending prompts, sorted by priority and creation time.
        
        Returns:
            List of pending prompts, prioritized by urgency and impact
        """
        now = datetime.utcnow()
        
        # Filter out expired prompts
        active_prompts = [
            prompt for prompt in self._pending_prompts.values()
            if prompt.expires_at > now
        ]
        
        # Sort by priority (descending) then by creation time (ascending)
        sorted_prompts = sorted(
            active_prompts,
            key=lambda p: (-p.priority.value, p.created_at)
        )
        
        return sorted_prompts
    
    def submit_response(self, response: UserResponse) -> bool:
        """Submit a user response to a prompt.
        
        Args:
            response: The user's response
        
        Returns:
            True if the response was accepted, False otherwise
        """
        if response.prompt_id not in self._pending_prompts:
            return False
        
        prompt = self._pending_prompts[response.prompt_id]
        
        # Check if prompt has expired
        if prompt.expires_at < datetime.utcnow():
            return False
        
        # Validate response is one of the available options
        if response.response not in prompt.options:
            return False
        
        # Store the response
        self._responses[response.prompt_id] = response
        
        # Remove from pending prompts
        del self._pending_prompts[response.prompt_id]
        
        # Execute approval/rejection workflow
        self._execute_response_workflow(prompt, response)
        
        return True
    
    def _execute_response_workflow(self, prompt: Prompt, response: UserResponse) -> None:
        """Execute the appropriate workflow based on the user response.
        
        Args:
            prompt: The prompt that was responded to
            response: The user's response
        """
        # Check if this is a confirmation request
        if isinstance(prompt, ConfirmationRequest):
            if response.response == "approve":
                self._handle_approval(prompt, response)
            elif response.response == "reject":
                self._handle_rejection(prompt, response)
    
    def _handle_approval(self, prompt: ConfirmationRequest, response: UserResponse) -> None:
        """Handle approval of a confirmation request.
        
        Args:
            prompt: The confirmation request that was approved
            response: The user's approval response
        """
        # Execute approval callback if registered
        if prompt.prompt_id in self._approval_callbacks:
            callback = self._approval_callbacks[prompt.prompt_id]
            callback(prompt, response)
            del self._approval_callbacks[prompt.prompt_id]
    
    def _handle_rejection(self, prompt: ConfirmationRequest, response: UserResponse) -> None:
        """Handle rejection of a confirmation request.
        
        Args:
            prompt: The confirmation request that was rejected
            response: The user's rejection response
        """
        # Execute rejection callback if registered
        if prompt.prompt_id in self._rejection_callbacks:
            callback = self._rejection_callbacks[prompt.prompt_id]
            callback(prompt, response)
            del self._rejection_callbacks[prompt.prompt_id]
    
    def register_approval_callback(self, prompt_id: str, callback: Callable) -> None:
        """Register a callback to be executed when a confirmation is approved.
        
        Args:
            prompt_id: ID of the prompt
            callback: Function to call on approval (receives prompt and response)
        """
        self._approval_callbacks[prompt_id] = callback
    
    def register_rejection_callback(self, prompt_id: str, callback: Callable) -> None:
        """Register a callback to be executed when a confirmation is rejected.
        
        Args:
            prompt_id: ID of the prompt
            callback: Function to call on rejection (receives prompt and response)
        """
        self._rejection_callbacks[prompt_id] = callback
    
    def get_response(
        self,
        prompt_id: str,
        timeout: Optional[int] = None,
    ) -> Optional[UserResponse]:
        """Get the response for a prompt, waiting up to timeout seconds.
        
        Args:
            prompt_id: ID of the prompt
            timeout: Maximum time to wait in seconds (not implemented for blocking wait)
        
        Returns:
            The user response if available, None otherwise
        """
        return self._responses.get(prompt_id)
    
    def handle_timeout(self, prompt_id: str) -> Optional[str]:
        """Handle a prompt timeout by applying default behavior.
        
        Args:
            prompt_id: ID of the timed-out prompt
        
        Returns:
            The default action taken, or None if prompt not found
        """
        if prompt_id not in self._pending_prompts:
            return None
        
        prompt = self._pending_prompts[prompt_id]
        
        # Check if it's a confirmation request with default behavior
        if isinstance(prompt, ConfirmationRequest):
            default_action = prompt.default_behavior.value
            
            # Create a system response
            system_response = UserResponse(
                prompt_id=prompt_id,
                user_id="SYSTEM",
                response=default_action,
                timestamp=datetime.utcnow(),
            )
            
            self._responses[prompt_id] = system_response
            del self._pending_prompts[prompt_id]
            
            # Execute the appropriate workflow based on default behavior
            if default_action == DefaultBehavior.APPROVE.value:
                self._handle_approval(prompt, system_response)
            elif default_action == DefaultBehavior.REJECT.value:
                self._handle_rejection(prompt, system_response)
            # ESCALATE behavior doesn't execute callbacks
            
            return default_action
        
        # For non-confirmation prompts, just remove from pending
        del self._pending_prompts[prompt_id]
        return None
    
    def cancel_prompt(self, prompt_id: str) -> bool:
        """Cancel a pending prompt.
        
        Args:
            prompt_id: ID of the prompt to cancel
        
        Returns:
            True if the prompt was cancelled, False if not found
        """
        if prompt_id in self._pending_prompts:
            del self._pending_prompts[prompt_id]
            # Clean up any registered callbacks
            if prompt_id in self._approval_callbacks:
                del self._approval_callbacks[prompt_id]
            if prompt_id in self._rejection_callbacks:
                del self._rejection_callbacks[prompt_id]
            return True
        return False
    
    def cleanup_expired_prompts(self) -> int:
        """Remove expired prompts and apply default behaviors.
        
        Returns:
            Number of prompts cleaned up
        """
        now = datetime.utcnow()
        expired_ids = [
            prompt_id for prompt_id, prompt in self._pending_prompts.items()
            if prompt.expires_at <= now
        ]
        
        for prompt_id in expired_ids:
            self.handle_timeout(prompt_id)
        
        return len(expired_ids)
    
    def add_notification_channel(self, config: NotificationChannelConfig) -> None:
        """Add a notification channel to the manager.
        
        Args:
            config: Configuration for the notification channel
        """
        try:
            channel = NotificationChannelFactory.create_channel(config)
            self._notification_channels.append(channel)
        except Exception as e:
            print(f"Failed to add notification channel {config.channel_type}: {e}")
    
    def _send_notifications(self, prompt: Prompt) -> None:
        """Send notifications for a prompt through all configured channels.
        
        Args:
            prompt: The prompt to send notifications for
        """
        # Map priority to severity
        severity = self._priority_to_severity(prompt.priority)
        
        # Build notification message
        if isinstance(prompt, ConfirmationRequest):
            subject = f"Governance Agent: Confirmation Required - {prompt.priority.name} Priority"
            body = f"{prompt.context}\n\n{prompt.action_description}\n\nImpact: {prompt.impact_assessment}"
        else:
            subject = f"Governance Agent: Input Required - {prompt.priority.name} Priority"
            body = prompt.context
        
        message = NotificationMessage(
            subject=subject,
            body=body,
            severity=severity,
            prompt=prompt,
        )
        
        # Send through all channels that meet severity threshold
        for channel in self._notification_channels:
            try:
                channel.send(message)
            except Exception as e:
                # Log error but continue with other channels
                print(f"Failed to send notification through {channel.config.channel_type}: {e}")
    
    def _priority_to_severity(self, priority: Priority) -> NotificationSeverity:
        """Map prompt priority to notification severity.
        
        Args:
            priority: The prompt priority
        
        Returns:
            The corresponding notification severity
        """
        # Map priority values to severity values
        mapping = {
            Priority.LOW: NotificationSeverity.LOW,
            Priority.MEDIUM: NotificationSeverity.MEDIUM,
            Priority.HIGH: NotificationSeverity.HIGH,
            Priority.CRITICAL: NotificationSeverity.CRITICAL,
        }
        return mapping.get(priority, NotificationSeverity.MEDIUM)
