"""Notification channel data models."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from .prompt import Priority, Prompt


class ChannelType(str, Enum):
    """Types of notification channels."""
    
    SNS = "sns"
    EMAIL = "email"
    SLACK = "slack"


class Severity(int, Enum):
    """Severity levels for notifications."""
    
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class NotificationChannelConfig(BaseModel):
    """Configuration for a notification channel."""
    
    channel_type: ChannelType = Field(..., description="Type of notification channel")
    endpoint: str = Field(..., description="Channel endpoint (topic ARN, email, webhook URL)")
    severity_threshold: Severity = Field(default=Severity.MEDIUM, description="Minimum severity to send notifications")
    enabled: bool = Field(default=True, description="Whether the channel is enabled")
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True


class NotificationMessage(BaseModel):
    """A notification message to be sent."""
    
    subject: str = Field(..., description="Subject/title of the notification")
    body: str = Field(..., description="Body content of the notification")
    severity: Severity = Field(..., description="Severity level of the notification")
    prompt: Optional[Prompt] = Field(None, description="Associated prompt if applicable")
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True
