"""Action executor for applying remediation actions to AWS resources."""

import logging
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Set

import boto3
from botocore.exceptions import ClientError, NoCredentialsError, CredentialsError

from .models import (
    RemediationAction,
    ActionType,
    ExecutionResult,
    ExecutionStatus,
    AWSResource,
    ResourceType,
    NotificationMessage,
    NotificationSeverity,
    NotificationChannelConfig,
)
from .retry_handler import RetryableClient, RetryConfig
from .rate_limiter import RateLimiter
from .notification_channels import NotificationChannel, NotificationChannelFactory

logger = logging.getLogger(__name__)


class ValidationResult:
    """Result of action validation."""
    
    def __init__(self, valid: bool, errors: list[str]):
        self.valid = valid
        self.errors = errors


class RollbackResult:
    """Result of action rollback."""
    
    def __init__(self, success: bool, message: str):
        self.success = success
        self.message = message


class ActionExecutor:
    """Executes approved remediation actions on AWS resources."""
    
    def __init__(
        self,
        aws_region: str = "us-east-1",
        aws_profile: Optional[str] = None,
        retry_config: Optional[RetryConfig] = None,
        rate_limiter: Optional[RateLimiter] = None,
        notification_channels: Optional[List[NotificationChannel]] = None
    ):
        """Initialize the action executor.
        
        Args:
            aws_region: Default AWS region for operations
            aws_profile: Optional AWS profile to use for credentials
            retry_config: Optional retry configuration for AWS API calls
            rate_limiter: Optional rate limiter for AWS API calls
            notification_channels: Optional list of notification channels for error alerts
        """
        self.aws_region = aws_region
        self.aws_profile = aws_profile
        self.retry_config = retry_config or RetryConfig()
        self.rate_limiter = rate_limiter or RateLimiter(requests_per_second=10.0)
        self.notification_channels = notification_channels or []
        
        # Track executed actions for idempotency
        self._executed_actions: Set[str] = set()
        
        # Track execution history
        self._execution_history: Dict[str, ExecutionResult] = {}
        
        # Initialize AWS clients (will be created per-region as needed)
        self._clients: Dict[str, any] = {}
        
        # Track credential refresh attempts
        self._credential_refresh_attempts = 0
        self._max_credential_refresh_attempts = 3
    
    def _get_client(self, service: str, region: Optional[str] = None) -> any:
        """Get or create an AWS service client with retry logic.
        
        Args:
            service: AWS service name (e.g., 'ec2', 's3', 'iam')
            region: AWS region (uses default if not specified)
            
        Returns:
            Boto3 client for the service wrapped with retry logic
            
        Raises:
            NoCredentialsError: If AWS credentials are not available
            CredentialsError: If AWS credentials are invalid
        """
        region = region or self.aws_region
        client_key = f"{service}:{region}"
        
        if client_key not in self._clients:
            try:
                session_kwargs = {}
                if self.aws_profile:
                    session_kwargs['profile_name'] = self.aws_profile
                
                session = boto3.Session(**session_kwargs)
                base_client = session.client(service, region_name=region)
                
                # Wrap client with retry logic
                self._clients[client_key] = RetryableClient(base_client, self.retry_config)
            
            except (NoCredentialsError, CredentialsError) as e:
                logger.error(f"Failed to create AWS client: {e}")
                self._handle_credential_error(e)
                raise
        
        return self._clients[client_key]
    
    def _handle_credential_error(self, error: Exception) -> None:
        """Handle AWS credential errors.
        
        Args:
            error: The credential error that occurred
        """
        self._credential_refresh_attempts += 1
        
        logger.error(f"AWS credential error (attempt {self._credential_refresh_attempts}/{self._max_credential_refresh_attempts}): {error}")
        
        # Try to refresh credentials
        if self._credential_refresh_attempts < self._max_credential_refresh_attempts:
            logger.info("Attempting to refresh AWS credentials...")
            
            try:
                # Clear cached clients to force credential refresh
                self._clients.clear()
                
                # Try to create a new session
                session_kwargs = {}
                if self.aws_profile:
                    session_kwargs['profile_name'] = self.aws_profile
                
                session = boto3.Session(**session_kwargs)
                # Test credentials by getting caller identity
                sts = session.client('sts')
                sts.get_caller_identity()
                
                logger.info("Successfully refreshed AWS credentials")
                self._credential_refresh_attempts = 0  # Reset counter on success
                
            except Exception as refresh_error:
                logger.error(f"Failed to refresh credentials: {refresh_error}")
                
                # If we've exhausted attempts, notify user
                if self._credential_refresh_attempts >= self._max_credential_refresh_attempts:
                    self._notify_unrecoverable_error(
                        error_type="CredentialError",
                        error_message=str(error),
                        context="Failed to refresh AWS credentials after multiple attempts"
                    )
        else:
            # Exhausted refresh attempts
            self._notify_unrecoverable_error(
                error_type="CredentialError",
                error_message=str(error),
                context="Maximum credential refresh attempts exceeded"
            )
    
    def _log_error(self, error_type: str, error_message: str, context: Optional[str] = None) -> None:
        """Log an error with full context.
        
        Args:
            error_type: Type of error (e.g., 'ValidationError', 'APIError')
            error_message: The error message
            context: Optional additional context
        """
        log_message = f"[{error_type}] {error_message}"
        if context:
            log_message += f" | Context: {context}"
        
        logger.error(log_message)
    
    def _notify_unrecoverable_error(
        self,
        error_type: str,
        error_message: str,
        context: Optional[str] = None,
        resource: Optional[AWSResource] = None,
        action: Optional[RemediationAction] = None
    ) -> None:
        """Notify users of an unrecoverable error.
        
        Args:
            error_type: Type of error
            error_message: The error message
            context: Optional additional context
            resource: Optional resource involved in the error
            action: Optional action that failed
        """
        # Log the error
        self._log_error(error_type, error_message, context)
        
        # Build notification message
        subject = f"Governance Agent Unrecoverable Error: {error_type}"
        
        body_parts = [
            f"An unrecoverable error occurred in the AWS Governance Agent:",
            f"",
            f"Error Type: {error_type}",
            f"Error Message: {error_message}",
        ]
        
        if context:
            body_parts.append(f"Context: {context}")
        
        if resource:
            body_parts.extend([
                f"",
                f"Affected Resource:",
                f"  - ID: {resource.resource_id}",
                f"  - Type: {resource.resource_type}",
                f"  - Region: {resource.region}",
                f"  - Account: {resource.account_id}",
            ])
        
        if action:
            body_parts.extend([
                f"",
                f"Failed Action:",
                f"  - ID: {action.action_id}",
                f"  - Type: {action.action_type}",
            ])
        
        body_parts.extend([
            f"",
            f"Please investigate and take appropriate action.",
        ])
        
        body = "\n".join(body_parts)
        
        # Create notification message
        notification = NotificationMessage(
            subject=subject,
            body=body,
            severity=NotificationSeverity.CRITICAL,
            prompt=None
        )
        
        # Send through all notification channels
        for channel in self.notification_channels:
            try:
                channel.send(notification)
            except Exception as e:
                logger.error(f"Failed to send notification through channel: {e}")
    
    def _handle_execution_error(
        self,
        error: Exception,
        action: RemediationAction,
        resource: AWSResource,
        execution_id: str
    ) -> ExecutionResult:
        """Handle an error during action execution.
        
        Args:
            error: The exception that occurred
            action: The action that failed
            resource: The resource involved
            execution_id: The execution ID
            
        Returns:
            ExecutionResult with error details
        """
        error_type = type(error).__name__
        error_message = str(error)
        
        # Log the error
        self._log_error(
            error_type=error_type,
            error_message=error_message,
            context=f"Action: {action.action_id}, Resource: {resource.resource_id}"
        )
        
        # Determine if error is recoverable
        is_recoverable = self._is_recoverable_error(error)
        
        if not is_recoverable:
            # Notify user of unrecoverable error
            self._notify_unrecoverable_error(
                error_type=error_type,
                error_message=error_message,
                context=f"Failed to execute action {action.action_type}",
                resource=resource,
                action=action
            )
        
        # Create failure result
        return ExecutionResult(
            execution_id=execution_id,
            action=action,
            success=False,
            error_message=f"{error_type}: {error_message}",
            executed_at=datetime.utcnow(),
            changes_applied=[],
            status=ExecutionStatus.FAILED
        )
    
    def _is_recoverable_error(self, error: Exception) -> bool:
        """Determine if an error is recoverable.
        
        Args:
            error: The exception to check
            
        Returns:
            True if the error might be recoverable with retry
        """
        # Credential errors are potentially recoverable with refresh
        if isinstance(error, (NoCredentialsError, CredentialsError)):
            return self._credential_refresh_attempts < self._max_credential_refresh_attempts
        
        # Client errors with specific codes might be recoverable
        if isinstance(error, ClientError):
            error_code = error.response.get('Error', {}).get('Code', '')
            
            # These are typically not recoverable
            unrecoverable_codes = {
                'AccessDenied',
                'UnauthorizedOperation',
                'InvalidParameterValue',
                'InvalidParameterCombination',
                'ResourceNotFoundException',
                'NoSuchEntity',
            }
            
            return error_code not in unrecoverable_codes
        
        # Network errors are typically recoverable
        if isinstance(error, (ConnectionError, TimeoutError)):
            return True
        
        # Other errors are assumed unrecoverable
        return False
    
    def validate_action(self, action: RemediationAction) -> ValidationResult:
        """Validate an action before execution.
        
        Args:
            action: The action to validate
            
        Returns:
            ValidationResult indicating if the action is valid
        """
        # Use the action's built-in validation
        is_valid, errors = action.validate_action()
        
        # Additional validation: check if action was already executed
        if action.action_id in self._executed_actions:
            errors.append(f"Action {action.action_id} has already been executed (idempotency check)")
            is_valid = False
        
        return ValidationResult(valid=is_valid, errors=errors)
    
    def execute_action(self, action: RemediationAction, resource: AWSResource) -> ExecutionResult:
        """Execute a remediation action on an AWS resource.
        
        Args:
            action: The action to execute
            resource: The resource to apply the action to
            
        Returns:
            ExecutionResult with execution details
        """
        execution_id = str(uuid.uuid4())
        
        # Validate action first
        validation = self.validate_action(action)
        if not validation.valid:
            result = ExecutionResult(
                execution_id=execution_id,
                action=action,
                success=False,
                error_message=f"Validation failed: {', '.join(validation.errors)}",
                executed_at=datetime.utcnow(),
                changes_applied=[],
                status=ExecutionStatus.FAILED
            )
            self._execution_history[execution_id] = result
            
            # Log validation error
            self._log_error(
                error_type="ValidationError",
                error_message=', '.join(validation.errors),
                context=f"Action: {action.action_id}, Resource: {resource.resource_id}"
            )
            
            return result
        
        # Mark action as in progress
        logger.info(f"Executing action {action.action_id} ({action.action_type}) on resource {resource.resource_id}")
        
        # Acquire rate limit permission before executing
        with self.rate_limiter:
            try:
                # Execute based on action type
                if action.action_type == ActionType.ADD_TAG:
                    changes = self._execute_add_tag(action, resource)
                elif action.action_type == ActionType.REMOVE_TAG:
                    changes = self._execute_remove_tag(action, resource)
                elif action.action_type == ActionType.STOP_RESOURCE:
                    changes = self._execute_stop_resource(action, resource)
                elif action.action_type == ActionType.DELETE_RESOURCE:
                    changes = self._execute_delete_resource(action, resource)
                elif action.action_type == ActionType.MODIFY_CONFIGURATION:
                    changes = self._execute_modify_configuration(action, resource)
                elif action.action_type == ActionType.ENABLE_ENCRYPTION:
                    changes = self._execute_enable_encryption(action, resource)
                elif action.action_type == ActionType.APPLY_SECURITY_GROUP:
                    changes = self._execute_apply_security_group(action, resource)
                else:
                    raise ValueError(f"Unsupported action type: {action.action_type}")
                
                # Mark action as executed (idempotency)
                self._executed_actions.add(action.action_id)
                
                # Create success result
                result = ExecutionResult(
                    execution_id=execution_id,
                    action=action,
                    success=True,
                    error_message=None,
                    executed_at=datetime.utcnow(),
                    changes_applied=changes,
                    status=ExecutionStatus.SUCCESS
                )
                
                logger.info(f"Successfully executed action {action.action_id}")
                
            except ClientError as e:
                # Check for Retry-After header
                response = e.response
                headers = response.get('ResponseMetadata', {}).get('HTTPHeaders', {})
                retry_after = headers.get('Retry-After') or headers.get('retry-after')
                
                if retry_after:
                    try:
                        self.rate_limiter.set_retry_after(int(retry_after))
                    except (ValueError, TypeError):
                        logger.warning(f"Invalid Retry-After value: {retry_after}")
                
                # Handle the error
                result = self._handle_execution_error(e, action, resource, execution_id)
            
            except (NoCredentialsError, CredentialsError) as e:
                # Handle credential errors
                self._handle_credential_error(e)
                result = self._handle_execution_error(e, action, resource, execution_id)
            
            except Exception as e:
                # Handle all other errors
                result = self._handle_execution_error(e, action, resource, execution_id)
        
        # Store execution history
        self._execution_history[execution_id] = result
        return result
    
    def _execute_add_tag(self, action: RemediationAction, resource: AWSResource) -> list[str]:
        """Execute ADD_TAG action."""
        key = action.parameters['key']
        value = action.parameters['value']
        
        if resource.resource_type == ResourceType.EC2_INSTANCE:
            client = self._get_client('ec2', resource.region)
            client.create_tags(
                Resources=[resource.resource_id],
                Tags=[{'Key': key, 'Value': value}]
            )
            return [f"Added tag {key}={value} to EC2 instance {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.S3_BUCKET:
            client = self._get_client('s3', resource.region)
            # Get existing tags
            try:
                response = client.get_bucket_tagging(Bucket=resource.resource_id)
                tags = response.get('TagSet', [])
            except ClientError as e:
                if e.response['Error']['Code'] == 'NoSuchTagSet':
                    tags = []
                else:
                    raise
            
            # Add new tag
            tags.append({'Key': key, 'Value': value})
            client.put_bucket_tagging(
                Bucket=resource.resource_id,
                Tagging={'TagSet': tags}
            )
            return [f"Added tag {key}={value} to S3 bucket {resource.resource_id}"]
        
        elif resource.resource_type in [ResourceType.IAM_ROLE, ResourceType.IAM_USER]:
            client = self._get_client('iam')
            if resource.resource_type == ResourceType.IAM_ROLE:
                client.tag_role(RoleName=resource.resource_id, Tags=[{'Key': key, 'Value': value}])
                return [f"Added tag {key}={value} to IAM role {resource.resource_id}"]
            else:
                client.tag_user(UserName=resource.resource_id, Tags=[{'Key': key, 'Value': value}])
                return [f"Added tag {key}={value} to IAM user {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.RDS_INSTANCE:
            client = self._get_client('rds', resource.region)
            # RDS uses ARN for tagging
            arn = f"arn:aws:rds:{resource.region}:{resource.account_id}:db:{resource.resource_id}"
            client.add_tags_to_resource(
                ResourceName=arn,
                Tags=[{'Key': key, 'Value': value}]
            )
            return [f"Added tag {key}={value} to RDS instance {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.LAMBDA_FUNCTION:
            client = self._get_client('lambda', resource.region)
            arn = f"arn:aws:lambda:{resource.region}:{resource.account_id}:function:{resource.resource_id}"
            client.tag_resource(Resource=arn, Tags={key: value})
            return [f"Added tag {key}={value} to Lambda function {resource.resource_id}"]
        
        else:
            raise ValueError(f"ADD_TAG not implemented for {resource.resource_type}")
    
    def _execute_remove_tag(self, action: RemediationAction, resource: AWSResource) -> list[str]:
        """Execute REMOVE_TAG action."""
        key = action.parameters['key']
        
        if resource.resource_type == ResourceType.EC2_INSTANCE:
            client = self._get_client('ec2', resource.region)
            client.delete_tags(Resources=[resource.resource_id], Tags=[{'Key': key}])
            return [f"Removed tag {key} from EC2 instance {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.S3_BUCKET:
            client = self._get_client('s3', resource.region)
            response = client.get_bucket_tagging(Bucket=resource.resource_id)
            tags = [t for t in response.get('TagSet', []) if t['Key'] != key]
            
            if tags:
                client.put_bucket_tagging(Bucket=resource.resource_id, Tagging={'TagSet': tags})
            else:
                client.delete_bucket_tagging(Bucket=resource.resource_id)
            
            return [f"Removed tag {key} from S3 bucket {resource.resource_id}"]
        
        elif resource.resource_type in [ResourceType.IAM_ROLE, ResourceType.IAM_USER]:
            client = self._get_client('iam')
            if resource.resource_type == ResourceType.IAM_ROLE:
                client.untag_role(RoleName=resource.resource_id, TagKeys=[key])
                return [f"Removed tag {key} from IAM role {resource.resource_id}"]
            else:
                client.untag_user(UserName=resource.resource_id, TagKeys=[key])
                return [f"Removed tag {key} from IAM user {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.RDS_INSTANCE:
            client = self._get_client('rds', resource.region)
            arn = f"arn:aws:rds:{resource.region}:{resource.account_id}:db:{resource.resource_id}"
            client.remove_tags_from_resource(ResourceName=arn, TagKeys=[key])
            return [f"Removed tag {key} from RDS instance {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.LAMBDA_FUNCTION:
            client = self._get_client('lambda', resource.region)
            arn = f"arn:aws:lambda:{resource.region}:{resource.account_id}:function:{resource.resource_id}"
            client.untag_resource(Resource=arn, TagKeys=[key])
            return [f"Removed tag {key} from Lambda function {resource.resource_id}"]
        
        else:
            raise ValueError(f"REMOVE_TAG not implemented for {resource.resource_type}")
    
    def _execute_stop_resource(self, action: RemediationAction, resource: AWSResource) -> list[str]:
        """Execute STOP_RESOURCE action."""
        if resource.resource_type == ResourceType.EC2_INSTANCE:
            client = self._get_client('ec2', resource.region)
            client.stop_instances(InstanceIds=[resource.resource_id])
            return [f"Stopped EC2 instance {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.RDS_INSTANCE:
            client = self._get_client('rds', resource.region)
            client.stop_db_instance(DBInstanceIdentifier=resource.resource_id)
            return [f"Stopped RDS instance {resource.resource_id}"]
        
        else:
            raise ValueError(f"STOP_RESOURCE not supported for {resource.resource_type}")
    
    def _execute_delete_resource(self, action: RemediationAction, resource: AWSResource) -> list[str]:
        """Execute DELETE_RESOURCE action."""
        if resource.resource_type == ResourceType.EC2_INSTANCE:
            client = self._get_client('ec2', resource.region)
            client.terminate_instances(InstanceIds=[resource.resource_id])
            return [f"Terminated EC2 instance {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.S3_BUCKET:
            client = self._get_client('s3', resource.region)
            # Note: Bucket must be empty to delete
            client.delete_bucket(Bucket=resource.resource_id)
            return [f"Deleted S3 bucket {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.IAM_ROLE:
            client = self._get_client('iam')
            client.delete_role(RoleName=resource.resource_id)
            return [f"Deleted IAM role {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.IAM_USER:
            client = self._get_client('iam')
            client.delete_user(UserName=resource.resource_id)
            return [f"Deleted IAM user {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.RDS_INSTANCE:
            client = self._get_client('rds', resource.region)
            client.delete_db_instance(
                DBInstanceIdentifier=resource.resource_id,
                SkipFinalSnapshot=action.parameters.get('skip_final_snapshot', True)
            )
            return [f"Deleted RDS instance {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.LAMBDA_FUNCTION:
            client = self._get_client('lambda', resource.region)
            client.delete_function(FunctionName=resource.resource_id)
            return [f"Deleted Lambda function {resource.resource_id}"]
        
        else:
            raise ValueError(f"DELETE_RESOURCE not implemented for {resource.resource_type}")
    
    def _execute_modify_configuration(self, action: RemediationAction, resource: AWSResource) -> list[str]:
        """Execute MODIFY_CONFIGURATION action."""
        configuration = action.parameters.get('configuration', {})
        changes = []
        
        if resource.resource_type == ResourceType.EC2_INSTANCE:
            client = self._get_client('ec2', resource.region)
            
            # Example: Modify instance type
            if 'instance_type' in configuration:
                client.modify_instance_attribute(
                    InstanceId=resource.resource_id,
                    InstanceType={'Value': configuration['instance_type']}
                )
                changes.append(f"Modified instance type to {configuration['instance_type']}")
            
            # Example: Modify monitoring
            if 'monitoring' in configuration:
                if configuration['monitoring']:
                    client.monitor_instances(InstanceIds=[resource.resource_id])
                    changes.append("Enabled detailed monitoring")
                else:
                    client.unmonitor_instances(InstanceIds=[resource.resource_id])
                    changes.append("Disabled detailed monitoring")
        
        elif resource.resource_type == ResourceType.S3_BUCKET:
            client = self._get_client('s3', resource.region)
            
            # Example: Modify versioning
            if 'versioning' in configuration:
                status = 'Enabled' if configuration['versioning'] else 'Suspended'
                client.put_bucket_versioning(
                    Bucket=resource.resource_id,
                    VersioningConfiguration={'Status': status}
                )
                changes.append(f"Set versioning to {status}")
            
            # Example: Modify public access block
            if 'block_public_access' in configuration:
                client.put_public_access_block(
                    Bucket=resource.resource_id,
                    PublicAccessBlockConfiguration={
                        'BlockPublicAcls': configuration['block_public_access'],
                        'IgnorePublicAcls': configuration['block_public_access'],
                        'BlockPublicPolicy': configuration['block_public_access'],
                        'RestrictPublicBuckets': configuration['block_public_access']
                    }
                )
                changes.append(f"Set public access block to {configuration['block_public_access']}")
        
        if not changes:
            changes.append("Modified configuration (no specific changes tracked)")
        
        return changes
    
    def _execute_enable_encryption(self, action: RemediationAction, resource: AWSResource) -> list[str]:
        """Execute ENABLE_ENCRYPTION action."""
        if resource.resource_type == ResourceType.S3_BUCKET:
            client = self._get_client('s3', resource.region)
            kms_key_id = action.parameters.get('kms_key_id')
            
            encryption_config = {
                'Rules': [{
                    'ApplyServerSideEncryptionByDefault': {
                        'SSEAlgorithm': 'aws:kms' if kms_key_id else 'AES256'
                    }
                }]
            }
            
            if kms_key_id:
                encryption_config['Rules'][0]['ApplyServerSideEncryptionByDefault']['KMSMasterKeyID'] = kms_key_id
            
            client.put_bucket_encryption(
                Bucket=resource.resource_id,
                ServerSideEncryptionConfiguration=encryption_config
            )
            return [f"Enabled encryption on S3 bucket {resource.resource_id}"]
        
        elif resource.resource_type == ResourceType.RDS_INSTANCE:
            # Note: Encryption must be enabled at creation time for RDS
            # This would require creating a snapshot, copying with encryption, and restoring
            raise NotImplementedError("RDS encryption must be enabled at creation time")
        
        else:
            raise ValueError(f"ENABLE_ENCRYPTION not supported for {resource.resource_type}")
    
    def _execute_apply_security_group(self, action: RemediationAction, resource: AWSResource) -> list[str]:
        """Execute APPLY_SECURITY_GROUP action."""
        if resource.resource_type == ResourceType.EC2_INSTANCE:
            client = self._get_client('ec2', resource.region)
            security_group_id = action.parameters['security_group_id']
            
            client.modify_instance_attribute(
                InstanceId=resource.resource_id,
                Groups=[security_group_id]
            )
            return [f"Applied security group {security_group_id} to EC2 instance {resource.resource_id}"]
        
        else:
            raise ValueError(f"APPLY_SECURITY_GROUP only supported for EC2 instances")
    
    def get_execution_status(self, execution_id: str) -> Optional[ExecutionResult]:
        """Get the status of an execution.
        
        Args:
            execution_id: The execution ID to query
            
        Returns:
            ExecutionResult if found, None otherwise
        """
        return self._execution_history.get(execution_id)
    
    def rollback_action(self, execution_id: str) -> RollbackResult:
        """Attempt to rollback a previously executed action.
        
        Args:
            execution_id: The execution ID to rollback
            
        Returns:
            RollbackResult indicating success or failure
        """
        execution = self._execution_history.get(execution_id)
        
        if not execution:
            return RollbackResult(
                success=False,
                message=f"Execution {execution_id} not found"
            )
        
        if not execution.success:
            return RollbackResult(
                success=False,
                message=f"Cannot rollback failed execution {execution_id}"
            )
        
        # Rollback logic would be action-specific
        # For now, return not implemented
        return RollbackResult(
            success=False,
            message="Rollback not yet implemented"
        )
