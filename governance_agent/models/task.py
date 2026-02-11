"""Task scheduling data models."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class TaskType(str, Enum):
    """Types of governance tasks."""
    
    RESOURCE_DISCOVERY = "resource_discovery"
    POLICY_EVALUATION = "policy_evaluation"
    REMEDIATION = "remediation"
    COMPLIANCE_REPORT = "compliance_report"
    CONFIGURATION_RELOAD = "configuration_reload"


class TaskPriority(int, Enum):
    """Priority levels for tasks."""
    
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class TaskStatus(str, Enum):
    """Status of a scheduled task."""
    
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ScheduleType(str, Enum):
    """Types of task schedules."""
    
    PERIODIC = "periodic"
    EVENT_DRIVEN = "event_driven"
    ONE_TIME = "one_time"


class GovernanceTask(BaseModel):
    """A governance task to be executed."""
    
    task_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique task identifier")
    task_type: TaskType = Field(..., description="Type of governance task")
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM, description="Task priority")
    status: TaskStatus = Field(default=TaskStatus.PENDING, description="Current task status")
    schedule_type: ScheduleType = Field(..., description="How the task is scheduled")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Task-specific parameters")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="When the task was created")
    scheduled_at: Optional[datetime] = Field(default=None, description="When the task is scheduled to run")
    started_at: Optional[datetime] = Field(default=None, description="When the task started execution")
    completed_at: Optional[datetime] = Field(default=None, description="When the task completed")
    error_message: Optional[str] = Field(default=None, description="Error message if task failed")
    result: Optional[Dict[str, Any]] = Field(default=None, description="Task execution result")
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True


class PeriodicSchedule(BaseModel):
    """Configuration for periodic task execution."""
    
    interval_seconds: int = Field(..., description="Interval between executions in seconds", gt=0)
    task_type: TaskType = Field(..., description="Type of task to execute")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Task parameters")
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM, description="Task priority")
    enabled: bool = Field(default=True, description="Whether the schedule is enabled")
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True


class EventPattern(BaseModel):
    """Pattern for matching AWS events."""
    
    source: str = Field(..., description="Event source (e.g., 'aws.ec2')")
    detail_type: str = Field(..., description="Event detail type")
    resource_types: list[str] = Field(default_factory=list, description="Resource types to match")
    filters: Dict[str, Any] = Field(default_factory=dict, description="Additional event filters")
    
    def matches(self, event: Dict[str, Any]) -> bool:
        """Check if an event matches this pattern."""
        if event.get("source") != self.source:
            return False
        if event.get("detail-type") != self.detail_type:
            return False
        
        # Check resource type filters if specified
        if self.resource_types:
            event_resources = event.get("resources", [])
            if not any(rt in str(event_resources) for rt in self.resource_types):
                return False
        
        # Check additional filters
        for key, value in self.filters.items():
            if event.get(key) != value:
                return False
        
        return True


class EventDrivenSchedule(BaseModel):
    """Configuration for event-driven task execution."""
    
    event_pattern: EventPattern = Field(..., description="Pattern to match events")
    task_type: TaskType = Field(..., description="Type of task to execute")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Task parameters")
    priority: TaskPriority = Field(default=TaskPriority.HIGH, description="Task priority")
    enabled: bool = Field(default=True, description="Whether the schedule is enabled")
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True
