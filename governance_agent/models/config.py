"""Configuration data models."""

from enum import Enum
from typing import Dict, List

from pydantic import BaseModel, Field

from .policy import Severity


class ChannelType(str, Enum):
    """Types of notification channels."""
    
    EMAIL = "email"
    SNS = "sns"
    SLACK = "slack"


class NotificationChannel(BaseModel):
    """Configuration for a notification channel."""
    
    channel_type: ChannelType = Field(..., description="Type of notification channel")
    endpoint: str = Field(..., description="Endpoint for the channel (email, SNS ARN, Slack webhook)")
    severity_threshold: Severity = Field(default=Severity.MEDIUM, description="Minimum severity to send notifications")
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True


class ConfigurationSource(str, Enum):
    """Sources for loading configuration."""
    
    ENVIRONMENT = "environment"
    FILE = "file"
    S3 = "s3"
    PARAMETER_STORE = "parameter_store"


class StorageConfig(BaseModel):
    """Configuration for storage backends."""
    
    dynamodb_table: str = Field(..., description="DynamoDB table name for state storage")
    s3_bucket: str = Field(..., description="S3 bucket name for audit archive")
    archive_after_days: int = Field(default=90, description="Days before archiving audit logs to S3")


class RetryConfig(BaseModel):
    """Configuration for retry behavior."""
    
    max_attempts: int = Field(default=3, description="Maximum number of retry attempts")
    initial_delay: float = Field(default=1.0, description="Initial delay in seconds")
    backoff_multiplier: float = Field(default=2.0, description="Multiplier for exponential backoff")
    max_delay: float = Field(default=30.0, description="Maximum delay between retries in seconds")


class Configuration(BaseModel):
    """Main configuration for the governance agent."""
    
    aws_regions: List[str] = Field(..., description="AWS regions to monitor")
    aws_accounts: List[str] = Field(..., description="AWS account IDs to monitor")
    discovery_interval: int = Field(default=300, description="Resource discovery interval in seconds")
    notification_channels: List[NotificationChannel] = Field(default_factory=list, description="Notification channels")
    policy_source: str = Field(..., description="Source for loading policies (S3 path, file path, etc.)")
    audit_storage: StorageConfig = Field(..., description="Audit storage configuration")
    retry_policy: RetryConfig = Field(default_factory=RetryConfig, description="Retry policy configuration")
    timeout_defaults: Dict[str, int] = Field(default_factory=dict, description="Default timeout values in seconds")
    auto_remediation_threshold: Severity = Field(default=Severity.LOW, description="Maximum severity for auto-remediation")
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True
