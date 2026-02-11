"""Main GovernanceAgent orchestrator class."""

import logging
import signal
import sys
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from governance_agent.discovery import ResourceDiscoveryEngine, ResourceFilters
from governance_agent.policy_engine import PolicyEvaluationEngine
from governance_agent.prompt_manager import PromptManager, PromptContext
from governance_agent.action_executor import ActionExecutor
from governance_agent.audit_logger import AuditLogger
from governance_agent.task_scheduler import TaskScheduler
from governance_agent.scheduler_state_persistence import SchedulerStatePersistence
from governance_agent.models import (
    Configuration,
    AWSResource,
    EvaluationResult,
    RemediationAction,
    UserResponse,
    TaskType,
    TaskPriority,
    Severity,
    Priority,
    DefaultBehavior,
)

logger = logging.getLogger(__name__)


class GovernanceAgent:
    """
    Main orchestrator for the AWS Governance Agent.
    
    Coordinates all components to implement the governance workflow:
    1. Resource discovery
    2. Policy evaluation
    3. Prompt/confirmation management
    4. Action execution
    5. Audit logging
    """
    
    def __init__(self, config: Configuration):
        """
        Initialize the governance agent with configuration.
        
        Args:
            config: Configuration object with all settings
        """
        self.config = config
        self._running = False
        self._shutdown_event = threading.Event()
        
        logger.info("Initializing AWS Governance Agent")
        
        # Initialize components
        self.discovery_engine = ResourceDiscoveryEngine()
        self.policy_engine = PolicyEvaluationEngine()
        self.audit_logger = AuditLogger(
            dynamodb_table_name=config.audit_storage.dynamodb_table,
            s3_bucket_name=config.audit_storage.s3_bucket,
        )
        
        # Initialize prompt manager with notification channels
        self.prompt_manager = PromptManager(
            default_timeout=config.timeout_defaults.get("confirmation_default", 3600),
            notification_channels=config.notification_channels,
        )
        
        # Initialize action executor
        self.action_executor = ActionExecutor(
            aws_region=config.aws_regions[0] if config.aws_regions else "us-east-1",
            retry_config=config.retry_policy,
        )
        
        # Initialize task scheduler with state persistence
        state_persistence = SchedulerStatePersistence(
            dynamodb_table_name=config.audit_storage.dynamodb_table,
        )
        self.task_scheduler = TaskScheduler(state_persistence=state_persistence)
        
        # Register task handlers
        self._register_task_handlers()
        
        # Register signal handlers for graceful shutdown
        self._register_signal_handlers()
        
        logger.info("AWS Governance Agent initialized successfully")
    
    def _register_task_handlers(self) -> None:
        """Register handlers for different task types."""
        self.task_scheduler.register_task_handler(
            TaskType.RESOURCE_DISCOVERY,
            self._handle_discovery_task
        )
        self.task_scheduler.register_task_handler(
            TaskType.POLICY_EVALUATION,
            self._handle_evaluation_task
        )
        self.task_scheduler.register_task_handler(
            TaskType.COMPLIANCE_REPORT,
            self._handle_compliance_report_task
        )
        self.task_scheduler.register_task_handler(
            TaskType.CLEANUP,
            self._handle_cleanup_task
        )
    
    def _register_signal_handlers(self) -> None:
        """Register signal handlers for graceful shutdown."""
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame) -> None:
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, initiating graceful shutdown")
        self.shutdown()
    
    def start(self) -> None:
        """Start the governance agent."""
        if self._running:
            logger.warning("Governance agent is already running")
            return
        
        logger.info("Starting AWS Governance Agent")
        self._running = True
        
        # Load policies
        self._load_policies()
        
        # Start task scheduler
        self.task_scheduler.start()
        
        # Schedule periodic discovery task
        self.task_scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=self.config.discovery_interval,
            priority=TaskPriority.HIGH,
        )
        
        # Schedule periodic cleanup task for expired prompts
        self.task_scheduler.schedule_periodic_task(
            task_type=TaskType.CLEANUP,
            interval_seconds=60,  # Check every minute
            priority=TaskPriority.LOW,
        )
        
        logger.info("AWS Governance Agent started successfully")
        
        # Log startup event
        self.audit_logger.log_configuration_loaded(
            config_source=self.config.policy_source,
            metadata={
                "regions": self.config.aws_regions,
                "accounts": self.config.aws_accounts,
                "discovery_interval": self.config.discovery_interval,
            }
        )
    
    def _load_policies(self) -> None:
        """Load policies from the configured source."""
        try:
            logger.info(f"Loading policies from {self.config.policy_source}")
            
            # In a real implementation, this would load from S3, file system, etc.
            # For now, we'll just initialize with an empty list
            policies = []
            
            self.policy_engine.load_policies(policies)
            
            logger.info(f"Loaded {len(policies)} policies")
            
        except Exception as e:
            logger.error(f"Failed to load policies: {e}")
            self.audit_logger.log_error(
                error_message=f"Failed to load policies: {e}",
                context={"policy_source": self.config.policy_source}
            )
            raise
    
    def _handle_discovery_task(self, parameters: Dict[str, Any]) -> str:
        """
        Handle resource discovery task.
        
        Args:
            parameters: Task parameters
            
        Returns:
            Task result description
        """
        logger.info("Executing resource discovery task")
        
        try:
            # Create filters from configuration
            filters = ResourceFilters(
                regions=self.config.aws_regions,
                account_ids=self.config.aws_accounts,
            )
            
            # Discover resources
            resources = self.discovery_engine.discover_resources(filters)
            
            # Log discovery
            self.audit_logger.log_discovery(resources)
            
            # Trigger policy evaluation for discovered resources
            if resources:
                self.task_scheduler.schedule_periodic_task(
                    task_type=TaskType.POLICY_EVALUATION,
                    interval_seconds=0,  # Execute immediately
                    parameters={"resources": [r.resource_id for r in resources]},
                    priority=TaskPriority.HIGH,
                )
            
            return f"Discovered {len(resources)} resources"
            
        except Exception as e:
            logger.error(f"Discovery task failed: {e}", exc_info=True)
            self.audit_logger.log_error(
                error_message=f"Discovery task failed: {e}",
                context={"task": "resource_discovery"}
            )
            raise
    
    def _handle_evaluation_task(self, parameters: Dict[str, Any]) -> str:
        """
        Handle policy evaluation task.
        
        Args:
            parameters: Task parameters (may include specific resource IDs)
            
        Returns:
            Task result description
        """
        logger.info("Executing policy evaluation task")
        
        try:
            # Get resources to evaluate
            resource_ids = parameters.get("resources", [])
            
            if resource_ids:
                # Evaluate specific resources
                inventory = self.discovery_engine.get_resource_inventory()
                resources = [inventory.get(rid) for rid in resource_ids if inventory.get(rid)]
            else:
                # Evaluate all resources
                inventory = self.discovery_engine.get_resource_inventory()
                resources = inventory.get_all()
            
            # Evaluate resources against policies
            evaluation_results = self.policy_engine.evaluate_all_resources(resources)
            
            # Log evaluations
            for result in evaluation_results:
                self.audit_logger.log_evaluation(result)
            
            # Process non-compliant resources
            non_compliant_results = [r for r in evaluation_results if not r.compliant]
            
            for result in non_compliant_results:
                self._process_policy_violation(result)
            
            compliant_count = len(evaluation_results) - len(non_compliant_results)
            
            return f"Evaluated {len(evaluation_results)} resources: {compliant_count} compliant, {len(non_compliant_results)} non-compliant"
            
        except Exception as e:
            logger.error(f"Evaluation task failed: {e}", exc_info=True)
            self.audit_logger.log_error(
                error_message=f"Evaluation task failed: {e}",
                context={"task": "policy_evaluation"}
            )
            raise
    
    def _process_policy_violation(self, result: EvaluationResult) -> None:
        """
        Process a policy violation by routing to auto-remediation or manual confirmation.
        
        Args:
            result: The evaluation result with violations
        """
        logger.info(
            f"Processing policy violation for resource {result.resource.resource_id} "
            f"(policy: {result.policy.policy_id})"
        )
        
        # Check if remediation action is available
        if not result.recommended_action:
            logger.warning(
                f"No remediation action available for policy {result.policy.policy_id}"
            )
            return
        
        # Create remediation action
        action = RemediationAction(
            action_type=result.recommended_action,
            target_resource=result.resource,
            parameters=result.policy.remediation.parameters,
        )
        
        # Determine if auto-remediation is allowed based on severity threshold
        should_auto_remediate = self._should_auto_remediate(result.policy.severity)
        
        if should_auto_remediate and result.policy.remediation.requires_confirmation is False:
            # Auto-remediate without confirmation
            logger.info(
                f"Auto-remediating resource {result.resource.resource_id} "
                f"(severity: {result.policy.severity})"
            )
            self._execute_remediation(action, result.resource, auto_approved=True)
        else:
            # Request user confirmation
            logger.info(
                f"Requesting confirmation for remediation of {result.resource.resource_id} "
                f"(severity: {result.policy.severity})"
            )
            self._request_confirmation(action, result)
    
    def _should_auto_remediate(self, severity: Severity) -> bool:
        """
        Determine if a policy violation should be auto-remediated based on severity.
        
        Args:
            severity: The policy severity level
            
        Returns:
            True if auto-remediation is allowed, False otherwise
        """
        # Auto-remediate if severity is at or below the configured threshold
        return severity.value <= self.config.auto_remediation_threshold.value
    
    def _request_confirmation(
        self,
        action: RemediationAction,
        result: EvaluationResult
    ) -> None:
        """
        Request user confirmation for a remediation action.
        
        Args:
            action: The remediation action to confirm
            result: The evaluation result that triggered the action
        """
        # Build impact assessment
        impact_parts = [
            f"Policy: {result.policy.name} ({result.policy.policy_id})",
            f"Severity: {result.policy.severity.name}",
            f"Violations: {len(result.violations)}",
        ]
        
        for violation in result.violations:
            impact_parts.append(f"  - {violation.message}")
        
        impact_assessment = "\n".join(impact_parts)
        
        # Map severity to priority
        priority = self._severity_to_priority(result.policy.severity)
        
        # Determine default behavior based on severity
        if result.policy.severity == Severity.CRITICAL:
            default_behavior = DefaultBehavior.ESCALATE
        elif result.policy.severity == Severity.HIGH:
            default_behavior = DefaultBehavior.REJECT
        else:
            default_behavior = DefaultBehavior.REJECT
        
        # Request confirmation
        confirmation = self.prompt_manager.request_confirmation(
            action=action,
            resource=result.resource,
            impact_assessment=impact_assessment,
            default_behavior=default_behavior,
            priority=priority,
        )
        
        # Log the prompt
        self.audit_logger.log_prompt(confirmation)
        
        # Register callbacks for approval/rejection
        self.prompt_manager.register_approval_callback(
            confirmation.prompt_id,
            lambda prompt, response: self._handle_confirmation_approval(
                action, result.resource, response
            )
        )
        
        self.prompt_manager.register_rejection_callback(
            confirmation.prompt_id,
            lambda prompt, response: self._handle_confirmation_rejection(
                action, result.resource, response
            )
        )
    
    def _severity_to_priority(self, severity: Severity) -> Priority:
        """Map policy severity to prompt priority."""
        mapping = {
            Severity.LOW: Priority.LOW,
            Severity.MEDIUM: Priority.MEDIUM,
            Severity.HIGH: Priority.HIGH,
            Severity.CRITICAL: Priority.CRITICAL,
        }
        return mapping.get(severity, Priority.MEDIUM)
    
    def _handle_confirmation_approval(
        self,
        action: RemediationAction,
        resource: AWSResource,
        response: UserResponse
    ) -> None:
        """
        Handle approval of a confirmation request.
        
        Args:
            action: The approved remediation action
            resource: The target resource
            response: The user's approval response
        """
        logger.info(
            f"Confirmation approved by {response.user_id} for action {action.action_id}"
        )
        
        # Log the user response
        self.audit_logger.log_user_response(response)
        
        # Mark action as approved
        action.approved_by = response.user_id
        action.approved_at = response.timestamp
        
        # Execute the remediation
        self._execute_remediation(action, resource, auto_approved=False)
    
    def _handle_confirmation_rejection(
        self,
        action: RemediationAction,
        resource: AWSResource,
        response: UserResponse
    ) -> None:
        """
        Handle rejection of a confirmation request.
        
        Args:
            action: The rejected remediation action
            resource: The target resource
            response: The user's rejection response
        """
        logger.info(
            f"Confirmation rejected by {response.user_id} for action {action.action_id}"
        )
        
        # Log the user response
        self.audit_logger.log_user_response(response)
        
        # Log the cancellation
        self.audit_logger.log_error(
            error_message=f"Remediation action {action.action_id} rejected by user",
            context={
                "action_id": action.action_id,
                "action_type": action.action_type.value,
                "resource_id": resource.resource_id,
                "user_id": response.user_id,
            }
        )
    
    def _execute_remediation(
        self,
        action: RemediationAction,
        resource: AWSResource,
        auto_approved: bool
    ) -> None:
        """
        Execute a remediation action.
        
        Args:
            action: The remediation action to execute
            resource: The target resource
            auto_approved: Whether the action was auto-approved
        """
        if auto_approved:
            action.approved_by = "SYSTEM"
            action.approved_at = datetime.utcnow()
        
        logger.info(
            f"Executing remediation action {action.action_id} on resource {resource.resource_id}"
        )
        
        try:
            # Execute the action
            result = self.action_executor.execute_action(action, resource)
            
            # Log the execution
            self.audit_logger.log_execution(result)
            
            if result.success:
                logger.info(
                    f"Successfully executed action {action.action_id}: "
                    f"{', '.join(result.changes_applied)}"
                )
            else:
                logger.error(
                    f"Failed to execute action {action.action_id}: {result.error_message}"
                )
                
        except Exception as e:
            logger.error(f"Exception during action execution: {e}", exc_info=True)
            self.audit_logger.log_error(
                error_message=f"Exception during action execution: {e}",
                context={
                    "action_id": action.action_id,
                    "resource_id": resource.resource_id,
                }
            )
    
    def _handle_compliance_report_task(self, parameters: Dict[str, Any]) -> str:
        """
        Handle compliance report generation task.
        
        Args:
            parameters: Task parameters (may include time period)
            
        Returns:
            Task result description
        """
        logger.info("Generating compliance report")
        
        try:
            from governance_agent.models.audit import TimePeriod
            from datetime import timedelta
            
            # Default to last 24 hours
            end_time = datetime.utcnow()
            start_time = end_time - timedelta(hours=24)
            
            period = TimePeriod(start=start_time, end=end_time)
            
            # Generate report
            report = self.audit_logger.generate_compliance_report(period)
            
            # Save report to S3
            s3_key = self.audit_logger.save_report_to_s3(report)
            
            logger.info(f"Compliance report generated and saved to {s3_key}")
            
            return f"Generated compliance report: {report.compliance_rate * 100:.2f}% compliant"
            
        except Exception as e:
            logger.error(f"Compliance report task failed: {e}", exc_info=True)
            self.audit_logger.log_error(
                error_message=f"Compliance report task failed: {e}",
                context={"task": "compliance_report"}
            )
            raise
    
    def _handle_cleanup_task(self, parameters: Dict[str, Any]) -> str:
        """
        Handle cleanup task for expired prompts.
        
        Args:
            parameters: Task parameters
            
        Returns:
            Task result description
        """
        try:
            # Clean up expired prompts
            expired_count = self.prompt_manager.cleanup_expired_prompts()
            
            # Flush audit log buffer
            self.audit_logger.flush()
            
            return f"Cleaned up {expired_count} expired prompts"
            
        except Exception as e:
            logger.error(f"Cleanup task failed: {e}", exc_info=True)
            return f"Cleanup task failed: {e}"
    
    def run(self) -> None:
        """
        Run the governance agent main loop.
        
        This method blocks until shutdown is requested.
        """
        self.start()
        
        logger.info("Governance agent is running. Press Ctrl+C to stop.")
        
        # Wait for shutdown signal
        self._shutdown_event.wait()
        
        logger.info("Governance agent main loop exited")
    
    def shutdown(self) -> None:
        """Gracefully shutdown the governance agent."""
        if not self._running:
            logger.warning("Governance agent is not running")
            return
        
        logger.info("Shutting down AWS Governance Agent")
        self._running = False
        
        # Stop task scheduler
        self.task_scheduler.stop()
        
        # Flush audit logs
        self.audit_logger.flush()
        
        # Signal shutdown event
        self._shutdown_event.set()
        
        logger.info("AWS Governance Agent shutdown complete")
    
    def submit_user_response(self, response: UserResponse) -> bool:
        """
        Submit a user response to a prompt.
        
        Args:
            response: The user's response
            
        Returns:
            True if the response was accepted, False otherwise
        """
        return self.prompt_manager.submit_response(response)
    
    def get_pending_prompts(self) -> List:
        """
        Get all pending prompts.
        
        Returns:
            List of pending prompts
        """
        return self.prompt_manager.get_pending_prompts()
