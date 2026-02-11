"""Remediation action and execution data models."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, validator

from .resource import AWSResource, ResourceType


class ActionType(str, Enum):
    """Types of remediation actions."""
    
    ADD_TAG = "add_tag"
    REMOVE_TAG = "remove_tag"
    STOP_RESOURCE = "stop_resource"
    DELETE_RESOURCE = "delete_resource"
    MODIFY_CONFIGURATION = "modify_configuration"
    ENABLE_ENCRYPTION = "enable_encryption"
    APPLY_SECURITY_GROUP = "apply_security_group"


class ExecutionStatus(str, Enum):
    """Status of action execution."""
    
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    CANCELLED = "cancelled"


class RemediationAction(BaseModel):
    """A remediation action to be executed on an AWS resource."""
    
    action_id: str = Field(..., description="Unique identifier for the action")
    action_type: ActionType = Field(..., description="Type of action to execute")
    target_resource: AWSResource = Field(..., description="Resource to apply the action to")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Parameters for the action")
    approved_by: Optional[str] = Field(None, description="User who approved the action")
    approved_at: Optional[datetime] = Field(None, description="When the action was approved")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }
        use_enum_values = True
    
    def validate_action(self) -> Tuple[bool, List[str]]:
        """Validate the action configuration.
        
        Returns:
            A tuple of (is_valid, error_messages)
        """
        errors = []
        
        # Validate action_id
        if not self.action_id:
            errors.append("Action must have an action_id")
        
        # Validate target_resource
        if not self.target_resource:
            errors.append("Action must have a target_resource")
        
        # Validate action-specific parameters
        if self.action_type == ActionType.ADD_TAG:
            if not self.parameters.get('key'):
                errors.append("ADD_TAG action requires 'key' parameter")
            if not self.parameters.get('value'):
                errors.append("ADD_TAG action requires 'value' parameter")
        
        elif self.action_type == ActionType.REMOVE_TAG:
            if not self.parameters.get('key'):
                errors.append("REMOVE_TAG action requires 'key' parameter")
        
        elif self.action_type == ActionType.STOP_RESOURCE:
            # Validate resource type supports stopping
            if self.target_resource.resource_type not in [
                ResourceType.EC2_INSTANCE,
                ResourceType.RDS_INSTANCE
            ]:
                errors.append(f"STOP_RESOURCE not supported for {self.target_resource.resource_type}")
        
        elif self.action_type == ActionType.DELETE_RESOURCE:
            # All resource types support deletion, but warn for critical types
            pass
        
        elif self.action_type == ActionType.MODIFY_CONFIGURATION:
            if not self.parameters.get('configuration'):
                errors.append("MODIFY_CONFIGURATION action requires 'configuration' parameter")
        
        elif self.action_type == ActionType.ENABLE_ENCRYPTION:
            # Validate resource type supports encryption
            if self.target_resource.resource_type not in [
                ResourceType.S3_BUCKET,
                ResourceType.RDS_INSTANCE
            ]:
                errors.append(f"ENABLE_ENCRYPTION not supported for {self.target_resource.resource_type}")
        
        elif self.action_type == ActionType.APPLY_SECURITY_GROUP:
            if not self.parameters.get('security_group_id'):
                errors.append("APPLY_SECURITY_GROUP action requires 'security_group_id' parameter")
            if self.target_resource.resource_type != ResourceType.EC2_INSTANCE:
                errors.append(f"APPLY_SECURITY_GROUP only supported for EC2 instances")
        
        return len(errors) == 0, errors


class ExecutionResult(BaseModel):
    """Result of executing a remediation action."""
    
    execution_id: str = Field(..., description="Unique identifier for this execution")
    action: RemediationAction = Field(..., description="The action that was executed")
    success: bool = Field(..., description="Whether the execution succeeded")
    error_message: Optional[str] = Field(None, description="Error message if execution failed")
    executed_at: datetime = Field(default_factory=datetime.utcnow, description="When the action was executed")
    changes_applied: List[str] = Field(default_factory=list, description="List of changes that were applied")
    status: ExecutionStatus = Field(default=ExecutionStatus.PENDING, description="Current execution status")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }
        use_enum_values = True
