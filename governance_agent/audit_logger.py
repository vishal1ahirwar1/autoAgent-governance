"""Audit logging functionality for the AWS Governance Agent."""

import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

from .models.audit import AuditEntry, ComplianceReport, EventType, TimePeriod
from .models.resource import AWSResource
from .models.policy import EvaluationResult
from .models.prompt import Prompt, UserResponse
from .models.action import ExecutionResult


logger = logging.getLogger(__name__)


class AuditLogger:
    """
    Manages audit logging for all governance activities.
    
    Logs events to both DynamoDB (for recent entries) and S3 (for long-term archival).
    Supports batch writing for performance and generates compliance reports.
    """
    
    def __init__(
        self,
        dynamodb_client: Optional[Any] = None,
        s3_client: Optional[Any] = None,
        dynamodb_table_name: Optional[str] = None,
        s3_bucket_name: Optional[str] = None,
        batch_size: int = 25,
    ):
        """
        Initialize the audit logger.
        
        Args:
            dynamodb_client: Boto3 DynamoDB client for persisting recent entries
            s3_client: Boto3 S3 client for long-term archival
            dynamodb_table_name: Name of the DynamoDB table for audit entries
            s3_bucket_name: Name of the S3 bucket for audit archives
            batch_size: Number of entries to batch before writing to storage
        """
        self.dynamodb_client = dynamodb_client
        self.s3_client = s3_client
        self.dynamodb_table_name = dynamodb_table_name
        self.s3_bucket_name = s3_bucket_name
        self.batch_size = batch_size
        
        # In-memory batch buffer
        self._batch_buffer: List[AuditEntry] = []
        
        # In-memory cache of recent entries (for testing and quick access)
        self._recent_entries: List[AuditEntry] = []
        self._max_recent_entries = 1000
    
    def log_discovery(self, resources: List[AWSResource]) -> None:
        """
        Log a resource discovery event.
        
        Args:
            resources: List of discovered resources
        """
        entry = AuditEntry(
            entry_id=str(uuid4()),
            timestamp=datetime.utcnow(),
            event_type=EventType.RESOURCE_DISCOVERED,
            actor="SYSTEM",
            result=f"Discovered {len(resources)} resources",
            metadata={
                "resource_count": len(resources),
                "resource_types": list(set(r.resource_type.value for r in resources)),
            },
        )
        self._write_entry(entry)
        logger.info(f"Logged discovery of {len(resources)} resources")
    
    def log_evaluation(self, result: EvaluationResult) -> None:
        """
        Log a policy evaluation event.
        
        Args:
            result: The evaluation result
        """
        entry = AuditEntry(
            entry_id=str(uuid4()),
            timestamp=datetime.utcnow(),
            event_type=EventType.POLICY_EVALUATED,
            actor="SYSTEM",
            resource=result.resource,
            action=f"Evaluated policy {result.policy.policy_id}",
            result="COMPLIANT" if result.compliant else "NON_COMPLIANT",
            metadata={
                "policy_id": result.policy.policy_id,
                "policy_name": result.policy.name,
                "compliant": result.compliant,
                "violation_count": len(result.violations),
                "violations": [
                    {
                        "policy_id": v.policy_id,
                        "message": v.message,
                        "actual_value": str(v.actual_value),
                    }
                    for v in result.violations
                ],
            },
        )
        self._write_entry(entry)
        logger.debug(f"Logged evaluation for resource {result.resource.resource_id}")
    
    def log_prompt(self, prompt: Prompt) -> None:
        """
        Log a prompt creation event.
        
        Args:
            prompt: The created prompt
        """
        entry = AuditEntry(
            entry_id=str(uuid4()),
            timestamp=datetime.utcnow(),
            event_type=EventType.PROMPT_CREATED,
            actor="SYSTEM",
            resource=prompt.resource_details,
            action="Created prompt",
            result=f"Prompt {prompt.prompt_id} created",
            metadata={
                "prompt_id": prompt.prompt_id,
                "prompt_type": prompt.prompt_type.value,
                "priority": prompt.priority.value,
                "context": prompt.context,
            },
        )
        self._write_entry(entry)
        logger.info(f"Logged prompt creation: {prompt.prompt_id}")
    
    def log_user_response(self, response: UserResponse) -> None:
        """
        Log a user response event.
        
        Args:
            response: The user response
        """
        entry = AuditEntry(
            entry_id=str(uuid4()),
            timestamp=datetime.utcnow(),
            event_type=EventType.USER_RESPONSE,
            actor=response.user_id,
            action=f"Responded to prompt {response.prompt_id}",
            result=response.response,
            metadata={
                "prompt_id": response.prompt_id,
                "response": response.response,
            },
        )
        self._write_entry(entry)
        logger.info(f"Logged user response from {response.user_id}")
    
    def log_execution(self, result: ExecutionResult) -> None:
        """
        Log an action execution event.
        
        Args:
            result: The execution result
        """
        event_type = EventType.ACTION_EXECUTED if result.success else EventType.ACTION_FAILED
        
        entry = AuditEntry(
            entry_id=str(uuid4()),
            timestamp=datetime.utcnow(),
            event_type=event_type,
            actor=result.action.approved_by or "SYSTEM",
            resource=result.action.target_resource,
            action=f"{result.action.action_type.value} on {result.action.target_resource.resource_id}",
            result="SUCCESS" if result.success else f"FAILED: {result.error_message}",
            metadata={
                "execution_id": result.execution_id,
                "action_id": result.action.action_id,
                "action_type": result.action.action_type.value,
                "success": result.success,
                "error_message": result.error_message,
                "changes_applied": result.changes_applied,
                "status": result.status.value,
            },
        )
        self._write_entry(entry)
        logger.info(f"Logged execution result: {result.execution_id}")
    
    def log_error(self, error_message: str, context: Optional[Dict[str, Any]] = None) -> None:
        """
        Log an error event.
        
        Args:
            error_message: Description of the error
            context: Additional context about the error
        """
        entry = AuditEntry(
            entry_id=str(uuid4()),
            timestamp=datetime.utcnow(),
            event_type=EventType.ERROR_OCCURRED,
            actor="SYSTEM",
            action="Error occurred",
            result=error_message,
            metadata=context or {},
        )
        self._write_entry(entry)
        logger.error(f"Logged error: {error_message}")
    
    def log_configuration_loaded(self, config_source: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        """
        Log a configuration loading event.
        
        Args:
            config_source: Source of the configuration (e.g., "S3", "Parameter Store")
            metadata: Additional metadata about the configuration
        """
        entry = AuditEntry(
            entry_id=str(uuid4()),
            timestamp=datetime.utcnow(),
            event_type=EventType.CONFIGURATION_LOADED,
            actor="SYSTEM",
            action=f"Loaded configuration from {config_source}",
            result="SUCCESS",
            metadata=metadata or {},
        )
        self._write_entry(entry)
        logger.info(f"Logged configuration load from {config_source}")
    
    def _write_entry(self, entry: AuditEntry) -> None:
        """
        Write an audit entry to storage.
        
        Adds the entry to the batch buffer and flushes if batch size is reached.
        Also maintains in-memory cache of recent entries.
        
        Args:
            entry: The audit entry to write
        """
        # Add to batch buffer
        self._batch_buffer.append(entry)
        
        # Add to recent entries cache
        self._recent_entries.append(entry)
        if len(self._recent_entries) > self._max_recent_entries:
            self._recent_entries.pop(0)
        
        # Flush if batch size reached
        if len(self._batch_buffer) >= self.batch_size:
            self.flush()
    
    def flush(self) -> None:
        """
        Flush the batch buffer to storage.
        
        Writes all buffered entries to DynamoDB and S3.
        """
        if not self._batch_buffer:
            return
        
        entries_to_write = self._batch_buffer.copy()
        self._batch_buffer.clear()
        
        # Write to DynamoDB
        if self.dynamodb_client and self.dynamodb_table_name:
            self._write_to_dynamodb(entries_to_write)
        
        # Write to S3
        if self.s3_client and self.s3_bucket_name:
            self._write_to_s3(entries_to_write)
        
        logger.debug(f"Flushed {len(entries_to_write)} audit entries to storage")
    
    def _write_to_dynamodb(self, entries: List[AuditEntry]) -> None:
        """
        Write audit entries to DynamoDB.
        
        Args:
            entries: List of audit entries to write
        """
        try:
            # Use batch write for efficiency
            with self.dynamodb_client.batch_writer() as batch:
                for entry in entries:
                    batch.put_item(Item=entry.to_dynamodb_item())
            logger.debug(f"Wrote {len(entries)} entries to DynamoDB")
        except Exception as e:
            logger.error(f"Failed to write to DynamoDB: {e}")
            # Don't raise - we don't want to fail the entire operation
    
    def _write_to_s3(self, entries: List[AuditEntry]) -> None:
        """
        Write audit entries to S3 for long-term archival.
        
        Args:
            entries: List of audit entries to write
        """
        try:
            # Group entries by date for organized storage
            entries_by_date: Dict[str, List[AuditEntry]] = {}
            for entry in entries:
                date_key = entry.timestamp.strftime("%Y/%m/%d")
                if date_key not in entries_by_date:
                    entries_by_date[date_key] = []
                entries_by_date[date_key].append(entry)
            
            # Write each date's entries to a separate file
            for date_key, date_entries in entries_by_date.items():
                timestamp = datetime.utcnow().strftime("%H%M%S")
                s3_key = f"audit-logs/{date_key}/entries-{timestamp}.json"
                
                # Convert entries to JSON
                entries_json = [json.loads(entry.to_s3_json()) for entry in date_entries]
                content = json.dumps(entries_json, indent=2)
                
                # Upload to S3
                self.s3_client.put_object(
                    Bucket=self.s3_bucket_name,
                    Key=s3_key,
                    Body=content.encode('utf-8'),
                    ContentType='application/json',
                )
            
            logger.debug(f"Wrote {len(entries)} entries to S3")
        except Exception as e:
            logger.error(f"Failed to write to S3: {e}")
            # Don't raise - we don't want to fail the entire operation
    
    def get_recent_entries(self, limit: int = 100) -> List[AuditEntry]:
        """
        Get recent audit entries from the in-memory cache.
        
        Args:
            limit: Maximum number of entries to return
            
        Returns:
            List of recent audit entries
        """
        return self._recent_entries[-limit:]
    
    def get_entries_by_type(self, event_type: EventType, limit: int = 100) -> List[AuditEntry]:
        """
        Get recent audit entries of a specific type.
        
        Args:
            event_type: Type of events to retrieve
            limit: Maximum number of entries to return
            
        Returns:
            List of audit entries matching the event type
        """
        matching_entries = [
            entry for entry in self._recent_entries
            if entry.event_type == event_type
        ]
        return matching_entries[-limit:]
    
    def generate_compliance_report(self, period: TimePeriod) -> ComplianceReport:
        """
        Generate a compliance report for a given time period.
        
        Args:
            period: Time period to generate the report for
            
        Returns:
            Compliance report with metrics and statistics
        """
        # Filter entries within the time period
        period_entries = [
            entry for entry in self._recent_entries
            if period.start <= entry.timestamp <= period.end
        ]
        
        # Calculate metrics
        total_resources = len(set(
            entry.resource.resource_id
            for entry in period_entries
            if entry.resource and entry.event_type == EventType.POLICY_EVALUATED
        ))
        
        # Count compliant resources
        evaluation_entries = [
            entry for entry in period_entries
            if entry.event_type == EventType.POLICY_EVALUATED
        ]
        
        compliant_resources = len([
            entry for entry in evaluation_entries
            if entry.result == "COMPLIANT"
        ])
        
        # Count violations by policy
        violations_by_policy: Dict[str, int] = {}
        for entry in evaluation_entries:
            if entry.result == "NON_COMPLIANT" and "policy_id" in entry.metadata:
                policy_id = entry.metadata["policy_id"]
                violations_by_policy[policy_id] = violations_by_policy.get(policy_id, 0) + 1
        
        # Count remediations executed
        remediations_executed = len([
            entry for entry in period_entries
            if entry.event_type == EventType.ACTION_EXECUTED
        ])
        
        # Count user confirmations
        user_confirmations = len([
            entry for entry in period_entries
            if entry.event_type == EventType.USER_RESPONSE
        ])
        
        # Calculate compliance rate
        compliance_rate = (
            compliant_resources / total_resources
            if total_resources > 0
            else 1.0
        )
        
        report = ComplianceReport(
            period=period,
            total_resources=total_resources,
            compliant_resources=compliant_resources,
            violations_by_policy=violations_by_policy,
            remediations_executed=remediations_executed,
            user_confirmations=user_confirmations,
            compliance_rate=compliance_rate,
            generated_at=datetime.utcnow(),
        )
        
        logger.info(f"Generated compliance report for period {period.start} to {period.end}")
        return report
    
    def format_report_as_text(self, report: ComplianceReport) -> str:
        """
        Format a compliance report as human-readable text.
        
        Args:
            report: The compliance report to format
            
        Returns:
            Formatted text representation of the report
        """
        lines = [
            "=" * 60,
            "AWS GOVERNANCE COMPLIANCE REPORT",
            "=" * 60,
            "",
            f"Report Period: {report.period.start.strftime('%Y-%m-%d %H:%M:%S')} to {report.period.end.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Generated At: {report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "SUMMARY",
            "-" * 60,
            f"Total Resources Evaluated: {report.total_resources}",
            f"Compliant Resources: {report.compliant_resources}",
            f"Non-Compliant Resources: {report.total_resources - report.compliant_resources}",
            f"Compliance Rate: {report.compliance_rate * 100:.2f}%",
            "",
            f"Remediation Actions Executed: {report.remediations_executed}",
            f"User Confirmations Received: {report.user_confirmations}",
            "",
        ]
        
        if report.violations_by_policy:
            lines.extend([
                "VIOLATIONS BY POLICY",
                "-" * 60,
            ])
            for policy_id, count in sorted(report.violations_by_policy.items(), key=lambda x: x[1], reverse=True):
                lines.append(f"  {policy_id}: {count} violations")
            lines.append("")
        
        lines.append("=" * 60)
        
        return "\n".join(lines)
    
    def export_report_to_json(self, report: ComplianceReport) -> str:
        """
        Export a compliance report as JSON.
        
        Args:
            report: The compliance report to export
            
        Returns:
            JSON string representation of the report
        """
        return report.model_dump_json(indent=2)
    
    def save_report_to_s3(self, report: ComplianceReport, report_name: Optional[str] = None) -> Optional[str]:
        """
        Save a compliance report to S3.
        
        Args:
            report: The compliance report to save
            report_name: Optional custom name for the report file
            
        Returns:
            S3 key of the saved report, or None if S3 is not configured
        """
        if not self.s3_client or not self.s3_bucket_name:
            logger.warning("S3 not configured, cannot save report")
            return None
        
        try:
            # Generate report filename
            if not report_name:
                timestamp = report.generated_at.strftime("%Y%m%d-%H%M%S")
                report_name = f"compliance-report-{timestamp}"
            
            # Create S3 key
            date_path = report.generated_at.strftime("%Y/%m/%d")
            s3_key = f"compliance-reports/{date_path}/{report_name}.json"
            
            # Upload report
            self.s3_client.put_object(
                Bucket=self.s3_bucket_name,
                Key=s3_key,
                Body=self.export_report_to_json(report).encode('utf-8'),
                ContentType='application/json',
            )
            
            logger.info(f"Saved compliance report to S3: {s3_key}")
            return s3_key
        except Exception as e:
            logger.error(f"Failed to save report to S3: {e}")
            return None
