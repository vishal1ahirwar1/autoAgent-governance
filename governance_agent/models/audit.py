"""Audit logging and reporting data models."""

import json
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from .resource import AWSResource


class EventType(str, Enum):
    """Types of events that can be audited."""
    
    RESOURCE_DISCOVERED = "resource_discovered"
    POLICY_EVALUATED = "policy_evaluated"
    PROMPT_CREATED = "prompt_created"
    USER_RESPONSE = "user_response"
    ACTION_EXECUTED = "action_executed"
    ACTION_FAILED = "action_failed"
    CONFIGURATION_LOADED = "configuration_loaded"
    ERROR_OCCURRED = "error_occurred"


class AuditEntry(BaseModel):
    """An audit log entry recording a governance event."""
    
    entry_id: str = Field(..., description="Unique identifier for the audit entry")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="When the event occurred")
    event_type: EventType = Field(..., description="Type of event")
    actor: str = Field(..., description="Who or what triggered the event (SYSTEM or user_id)")
    resource: Optional[AWSResource] = Field(None, description="Resource involved in the event")
    action: Optional[str] = Field(None, description="Action taken")
    result: str = Field(..., description="Result or outcome of the event")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional event metadata")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }
        use_enum_values = True
    
    def to_dynamodb_item(self) -> Dict[str, Any]:
        """
        Convert the audit entry to a DynamoDB item format.
        
        Returns:
            Dictionary suitable for DynamoDB put_item operation
        """
        item = {
            "entry_id": self.entry_id,
            "timestamp": self.timestamp.isoformat(),
            "event_type": self.event_type.value,
            "actor": self.actor,
            "result": self.result,
        }
        
        if self.resource:
            item["resource"] = self.resource.model_dump()
        
        if self.action:
            item["action"] = self.action
        
        if self.metadata:
            # Convert metadata to DynamoDB-compatible format
            item["metadata"] = self._convert_to_dynamodb_types(self.metadata)
        
        return item
    
    def _convert_to_dynamodb_types(self, obj: Any) -> Any:
        """
        Convert Python types to DynamoDB-compatible types.
        
        Args:
            obj: Object to convert
            
        Returns:
            DynamoDB-compatible object
        """
        if isinstance(obj, dict):
            return {k: self._convert_to_dynamodb_types(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._convert_to_dynamodb_types(item) for item in obj]
        elif isinstance(obj, float):
            return Decimal(str(obj))
        elif isinstance(obj, datetime):
            return obj.isoformat()
        else:
            return obj
    
    def to_s3_json(self) -> str:
        """
        Convert the audit entry to JSON format for S3 storage.
        
        Returns:
            JSON string representation of the audit entry
        """
        return self.model_dump_json(indent=2)
    
    @classmethod
    def from_dynamodb_item(cls, item: Dict[str, Any]) -> "AuditEntry":
        """
        Create an AuditEntry from a DynamoDB item.
        
        Args:
            item: DynamoDB item dictionary
            
        Returns:
            AuditEntry instance
        """
        # Convert timestamp back to datetime
        timestamp = datetime.fromisoformat(item["timestamp"])
        
        # Convert resource back to AWSResource if present
        resource = None
        if "resource" in item and item["resource"]:
            resource = AWSResource(**item["resource"])
        
        # Convert metadata back from DynamoDB types
        metadata = cls._convert_from_dynamodb_types(item.get("metadata", {}))
        
        return cls(
            entry_id=item["entry_id"],
            timestamp=timestamp,
            event_type=EventType(item["event_type"]),
            actor=item["actor"],
            resource=resource,
            action=item.get("action"),
            result=item["result"],
            metadata=metadata,
        )
    
    @classmethod
    def _convert_from_dynamodb_types(cls, obj: Any) -> Any:
        """
        Convert DynamoDB types back to Python types.
        
        Args:
            obj: DynamoDB object to convert
            
        Returns:
            Python-native object
        """
        if isinstance(obj, dict):
            return {k: cls._convert_from_dynamodb_types(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [cls._convert_from_dynamodb_types(item) for item in obj]
        elif isinstance(obj, Decimal):
            return float(obj)
        else:
            return obj


class TimePeriod(BaseModel):
    """A time period for reporting."""
    
    start: datetime = Field(..., description="Start of the time period")
    end: datetime = Field(..., description="End of the time period")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }


class ComplianceReport(BaseModel):
    """A compliance report summarizing governance activities."""
    
    period: TimePeriod = Field(..., description="Time period covered by the report")
    total_resources: int = Field(..., description="Total number of resources evaluated")
    compliant_resources: int = Field(..., description="Number of compliant resources")
    violations_by_policy: Dict[str, int] = Field(default_factory=dict, description="Violations grouped by policy ID")
    remediations_executed: int = Field(..., description="Number of remediation actions executed")
    user_confirmations: int = Field(..., description="Number of user confirmations received")
    compliance_rate: float = Field(..., description="Overall compliance rate (0.0 to 1.0)")
    generated_at: datetime = Field(default_factory=datetime.utcnow, description="When the report was generated")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }
