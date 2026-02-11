"""AWS Resource data models."""

from datetime import datetime
from enum import Enum
from typing import Dict, Optional

from pydantic import BaseModel, Field


class ResourceType(str, Enum):
    """AWS resource types supported by the governance agent."""
    
    EC2_INSTANCE = "ec2:instance"
    S3_BUCKET = "s3:bucket"
    IAM_ROLE = "iam:role"
    IAM_USER = "iam:user"
    RDS_INSTANCE = "rds:instance"
    LAMBDA_FUNCTION = "lambda:function"


class ResourceState(str, Enum):
    """Resource state enumeration."""
    
    RUNNING = "running"
    STOPPED = "stopped"
    TERMINATED = "terminated"
    PENDING = "pending"
    AVAILABLE = "available"
    UNKNOWN = "unknown"


class AWSResource(BaseModel):
    """Represents an AWS resource discovered by the governance agent."""
    
    resource_id: str = Field(..., description="Unique identifier for the resource")
    resource_type: ResourceType = Field(..., description="Type of AWS resource")
    region: str = Field(..., description="AWS region where the resource is located")
    account_id: str = Field(..., description="AWS account ID owning the resource")
    tags: Dict[str, str] = Field(default_factory=dict, description="Resource tags")
    state: ResourceState = Field(default=ResourceState.UNKNOWN, description="Current state of the resource")
    discovered_at: datetime = Field(default_factory=datetime.utcnow, description="When the resource was first discovered")
    last_checked: datetime = Field(default_factory=datetime.utcnow, description="Last time the resource was checked")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }
        use_enum_values = True
