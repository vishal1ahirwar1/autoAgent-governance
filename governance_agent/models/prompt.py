"""Prompt and confirmation data models."""

from datetime import datetime, timedelta
from enum import Enum
from typing import List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from .resource import AWSResource


class PromptType(str, Enum):
    """Types of prompts."""
    
    INPUT_REQUEST = "input_request"
    CONFIRMATION = "confirmation"


class Priority(int, Enum):
    """Priority levels for prompts."""
    
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class DefaultBehavior(str, Enum):
    """Default behavior when a confirmation times out."""
    
    APPROVE = "approve"
    REJECT = "reject"
    ESCALATE = "escalate"


class Prompt(BaseModel):
    """A prompt requesting user input or decision."""
    
    prompt_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique identifier for the prompt")
    prompt_type: PromptType = Field(..., description="Type of prompt")
    context: str = Field(..., description="Context information for the prompt")
    resource_details: Optional[AWSResource] = Field(None, description="Details of the affected resource")
    options: List[str] = Field(..., description="Available response options")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="When the prompt was created")
    expires_at: datetime = Field(..., description="When the prompt expires")
    priority: Priority = Field(default=Priority.MEDIUM, description="Priority level of the prompt")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }
        use_enum_values = True


class UserResponse(BaseModel):
    """A user's response to a prompt."""
    
    prompt_id: str = Field(..., description="ID of the prompt being responded to")
    user_id: str = Field(..., description="ID of the user providing the response")
    response: str = Field(..., description="The user's response")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="When the response was provided")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }


class ConfirmationRequest(Prompt):
    """A confirmation request for a remediation action."""
    
    action_description: str = Field(..., description="Description of the proposed action")
    impact_assessment: str = Field(..., description="Assessment of the action's impact")
    default_behavior: DefaultBehavior = Field(default=DefaultBehavior.REJECT, description="Behavior if timeout occurs")
    
    def __init__(self, **data):
        """Initialize confirmation request with default expiration if not provided."""
        if 'expires_at' not in data:
            data['expires_at'] = datetime.utcnow() + timedelta(hours=1)
        if 'prompt_type' not in data:
            data['prompt_type'] = PromptType.CONFIRMATION
        if 'options' not in data:
            data['options'] = ["approve", "reject"]
        super().__init__(**data)
