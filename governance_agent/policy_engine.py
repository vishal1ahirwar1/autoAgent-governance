"""Policy Evaluation Engine for AWS Governance Agent."""

from typing import List, Optional

from .models import (
    AWSResource,
    EvaluationResult,
    Policy,
    Violation,
)


class PolicyEvaluationEngine:
    """Engine for evaluating AWS resources against governance policies."""
    
    def __init__(self):
        """Initialize the policy evaluation engine."""
        self._policies: List[Policy] = []
    
    def load_policies(self, policies: List[Policy]) -> None:
        """Load policies into the engine.
        
        Args:
            policies: List of policies to load
            
        Raises:
            ValueError: If any policy has invalid syntax
        """
        validated_policies = []
        
        for policy in policies:
            is_valid, errors = policy.validate_syntax()
            if not is_valid:
                raise ValueError(f"Invalid policy '{policy.policy_id}': {', '.join(errors)}")
            validated_policies.append(policy)
        
        self._policies = validated_policies
    
    def evaluate_resource(self, resource: AWSResource) -> List[EvaluationResult]:
        """Evaluate a resource against all applicable policies.
        
        Args:
            resource: The AWS resource to evaluate
            
        Returns:
            List of evaluation results, one per applicable policy
        """
        results = []
        
        for policy in self._policies:
            if policy.applies_to_resource(resource):
                result = self._evaluate_against_policy(resource, policy)
                results.append(result)
        
        return results
    
    def evaluate_all_resources(self, resources: List[AWSResource]) -> List[EvaluationResult]:
        """Evaluate multiple resources against all policies.
        
        Args:
            resources: List of AWS resources to evaluate
            
        Returns:
            List of all evaluation results
        """
        all_results = []
        
        for resource in resources:
            results = self.evaluate_resource(resource)
            all_results.extend(results)
        
        return all_results
    
    def validate_policy(self, policy: Policy) -> tuple[bool, List[str]]:
        """Validate a policy's syntax and configuration.
        
        Args:
            policy: The policy to validate
            
        Returns:
            A tuple of (is_valid, error_messages)
        """
        return policy.validate_syntax()
    
    def _evaluate_against_policy(self, resource: AWSResource, policy: Policy) -> EvaluationResult:
        """Evaluate a resource against a single policy.
        
        Args:
            resource: The resource to evaluate
            policy: The policy to evaluate against
            
        Returns:
            An evaluation result
        """
        violations = []
        
        # Check each condition
        for condition in policy.conditions:
            try:
                if not condition.evaluate(resource):
                    # Condition not met - create a violation
                    actual_value = condition._get_field_value(resource, condition.field)
                    violation = Violation(
                        policy_id=policy.policy_id,
                        condition=condition,
                        actual_value=actual_value,
                        message=self._generate_violation_message(condition, actual_value)
                    )
                    violations.append(violation)
            except Exception as e:
                # If evaluation fails, treat it as a violation
                violation = Violation(
                    policy_id=policy.policy_id,
                    condition=condition,
                    actual_value=None,
                    message=f"Failed to evaluate condition: {str(e)}"
                )
                violations.append(violation)
        
        # Determine compliance
        compliant = len(violations) == 0
        
        # Generate recommended action if not compliant
        recommended_action = None
        if not compliant and policy.remediation.action_type:
            recommended_action = policy.remediation.action_type
        
        return EvaluationResult(
            resource=resource,
            policy=policy,
            compliant=compliant,
            violations=violations,
            recommended_action=recommended_action
        )
    
    def _generate_violation_message(self, condition, actual_value) -> str:
        """Generate a human-readable violation message.
        
        Args:
            condition: The violated condition
            actual_value: The actual value found
            
        Returns:
            A descriptive message
        """
        operator_descriptions = {
            'eq': 'should equal',
            'ne': 'should not equal',
            'lt': 'should be less than',
            'le': 'should be less than or equal to',
            'gt': 'should be greater than',
            'ge': 'should be greater than or equal to',
            'contains': 'should contain',
            'not_contains': 'should not contain',
            'exists': 'should exist',
            'not_exists': 'should not exist',
            'in': 'should be in',
            'not_in': 'should not be in',
        }
        
        operator_desc = operator_descriptions.get(condition.operator, condition.operator)
        
        if condition.operator in ['exists', 'not_exists']:
            return f"Field '{condition.field}' {operator_desc}"
        else:
            return f"Field '{condition.field}' {operator_desc} '{condition.value}', but found '{actual_value}'"
