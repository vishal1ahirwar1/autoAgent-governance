"""Policy and evaluation data models."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, validator

from .resource import AWSResource


class PolicyType(str, Enum):
    """Types of governance policies."""
    
    TAGGING = "tagging"
    SECURITY = "security"
    COST = "cost"
    COMPLIANCE = "compliance"


class Severity(int, Enum):
    """Severity levels for policy violations."""
    
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class Condition(BaseModel):
    """A condition that must be met for policy compliance."""
    
    field: str = Field(..., description="Field to evaluate")
    operator: str = Field(..., description="Comparison operator (eq, ne, contains, etc.)")
    value: Any = Field(..., description="Expected value")
    
    @validator('operator')
    def validate_operator(cls, v):
        """Validate that operator is supported."""
        valid_operators = ['eq', 'ne', 'lt', 'le', 'gt', 'ge', 'contains', 'not_contains', 'exists', 'not_exists', 'in', 'not_in']
        if v not in valid_operators:
            raise ValueError(f"Operator must be one of {valid_operators}, got '{v}'")
        return v
    
    def evaluate(self, resource: AWSResource) -> bool:
        """Evaluate this condition against a resource.
        
        Args:
            resource: The AWS resource to evaluate
            
        Returns:
            True if the condition is met, False otherwise
        """
        # Get the actual value from the resource
        actual_value = self._get_field_value(resource, self.field)
        
        # Apply the operator
        if self.operator == 'eq':
            return actual_value == self.value
        elif self.operator == 'ne':
            return actual_value != self.value
        elif self.operator == 'lt':
            return actual_value < self.value
        elif self.operator == 'le':
            return actual_value <= self.value
        elif self.operator == 'gt':
            return actual_value > self.value
        elif self.operator == 'ge':
            return actual_value >= self.value
        elif self.operator == 'contains':
            return self.value in actual_value if actual_value else False
        elif self.operator == 'not_contains':
            return self.value not in actual_value if actual_value else True
        elif self.operator == 'exists':
            return actual_value is not None
        elif self.operator == 'not_exists':
            return actual_value is None
        elif self.operator == 'in':
            return actual_value in self.value if isinstance(self.value, (list, tuple, set)) else False
        elif self.operator == 'not_in':
            return actual_value not in self.value if isinstance(self.value, (list, tuple, set)) else True
        else:
            raise ValueError(f"Unsupported operator: {self.operator}")
    
    def _get_field_value(self, resource: AWSResource, field: str) -> Any:
        """Get a field value from a resource, supporting nested fields.
        
        Args:
            resource: The resource to extract the field from
            field: The field path (e.g., 'tags.Environment' or 'state')
            
        Returns:
            The field value, or None if not found
        """
        parts = field.split('.')
        value = resource
        
        for part in parts:
            if isinstance(value, dict):
                value = value.get(part)
            elif hasattr(value, part):
                value = getattr(value, part)
            else:
                return None
                
            if value is None:
                return None
        
        return value
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True


class RemediationConfig(BaseModel):
    """Configuration for automatic remediation."""
    
    auto_remediate: bool = Field(default=False, description="Whether automatic remediation is allowed")
    action_type: str = Field(..., description="Type of remediation action to take")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Parameters for the remediation action")


class Policy(BaseModel):
    """A governance policy that defines compliance rules."""
    
    policy_id: str = Field(..., description="Unique identifier for the policy")
    name: str = Field(..., description="Human-readable policy name")
    description: str = Field(..., description="Description of what the policy enforces")
    policy_type: PolicyType = Field(..., description="Type of policy")
    resource_types: List[str] = Field(..., description="Resource types this policy applies to")
    conditions: List[Condition] = Field(..., description="Conditions that must be met for compliance")
    remediation: RemediationConfig = Field(..., description="Remediation configuration")
    requires_confirmation: bool = Field(default=True, description="Whether remediation requires user confirmation")
    severity: Severity = Field(default=Severity.MEDIUM, description="Severity level of violations")
    
    @validator('resource_types')
    def validate_resource_types(cls, v):
        """Validate that at least one resource type is specified."""
        if not v or len(v) == 0:
            raise ValueError("Policy must specify at least one resource type")
        return v
    
    @validator('conditions')
    def validate_conditions(cls, v):
        """Validate that at least one condition is specified."""
        if not v or len(v) == 0:
            raise ValueError("Policy must specify at least one condition")
        return v
    
    def validate_syntax(self) -> tuple[bool, List[str]]:
        """Validate the policy syntax and configuration.
        
        Returns:
            A tuple of (is_valid, error_messages)
        """
        errors = []
        
        # Check required fields
        if not self.policy_id:
            errors.append("Policy must have a policy_id")
        if not self.name:
            errors.append("Policy must have a name")
        if not self.resource_types:
            errors.append("Policy must specify at least one resource type")
        if not self.conditions:
            errors.append("Policy must specify at least one condition")
        
        # Validate remediation config
        if self.remediation.auto_remediate and not self.remediation.action_type:
            errors.append("Auto-remediation requires an action_type")
        
        # Validate conditions
        for i, condition in enumerate(self.conditions):
            if not condition.field:
                errors.append(f"Condition {i} must have a field")
            if not condition.operator:
                errors.append(f"Condition {i} must have an operator")
        
        return len(errors) == 0, errors
    
    def applies_to_resource(self, resource: AWSResource) -> bool:
        """Check if this policy applies to a given resource.
        
        Args:
            resource: The resource to check
            
        Returns:
            True if the policy applies to this resource type
        """
        return resource.resource_type in self.resource_types or resource.resource_type.value in self.resource_types
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True


class Violation(BaseModel):
    """A policy violation detected on a resource."""
    
    policy_id: str = Field(..., description="ID of the violated policy")
    condition: Condition = Field(..., description="The condition that was violated")
    actual_value: Any = Field(..., description="The actual value found on the resource")
    message: str = Field(..., description="Human-readable violation message")


class EvaluationResult(BaseModel):
    """Result of evaluating a resource against a policy."""
    
    resource: AWSResource = Field(..., description="The evaluated resource")
    policy: Policy = Field(..., description="The policy used for evaluation")
    compliant: bool = Field(..., description="Whether the resource is compliant")
    violations: List[Violation] = Field(default_factory=list, description="List of violations found")
    recommended_action: Optional[str] = Field(None, description="Recommended remediation action")
    evaluated_at: datetime = Field(default_factory=datetime.utcnow, description="When the evaluation occurred")
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }
