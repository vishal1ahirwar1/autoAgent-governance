"""State persistence for task scheduler using DynamoDB."""

import json
import logging
from datetime import datetime
from typing import Dict, List, Optional

import boto3
from botocore.exceptions import ClientError

from governance_agent.models.task import GovernanceTask, TaskStatus
from governance_agent.models.prompt import ConfirmationRequest

logger = logging.getLogger(__name__)


class SchedulerStatePersistence:
    """
    Handles persistence of scheduler state to DynamoDB.
    
    Stores:
    - Task queue state
    - Pending confirmations
    - Task execution history
    """
    
    def __init__(
        self,
        table_name: str,
        region: str = "us-east-1",
        dynamodb_client: Optional[any] = None,
    ):
        """
        Initialize state persistence.
        
        Args:
            table_name: DynamoDB table name for state storage
            region: AWS region
            dynamodb_client: Optional boto3 DynamoDB client (for testing)
        """
        self.table_name = table_name
        self.region = region
        
        if dynamodb_client:
            self.dynamodb = dynamodb_client
        else:
            self.dynamodb = boto3.client("dynamodb", region_name=region)
        
        logger.info(f"SchedulerStatePersistence initialized with table {table_name}")
    
    def save_task(self, task: GovernanceTask) -> None:
        """
        Save a task to DynamoDB.
        
        Args:
            task: Task to save
        """
        try:
            item = {
                "PK": {"S": f"TASK#{task.task_id}"},
                "SK": {"S": "METADATA"},
                "task_id": {"S": task.task_id},
                "task_type": {"S": task.task_type},
                "priority": {"N": str(task.priority.value)},
                "status": {"S": task.status},
                "schedule_type": {"S": task.schedule_type},
                "parameters": {"S": json.dumps(task.parameters)},
                "created_at": {"S": task.created_at.isoformat()},
            }
            
            if task.scheduled_at:
                item["scheduled_at"] = {"S": task.scheduled_at.isoformat()}
            if task.started_at:
                item["started_at"] = {"S": task.started_at.isoformat()}
            if task.completed_at:
                item["completed_at"] = {"S": task.completed_at.isoformat()}
            if task.error_message:
                item["error_message"] = {"S": task.error_message}
            if task.result:
                item["result"] = {"S": json.dumps(task.result)}
            
            self.dynamodb.put_item(
                TableName=self.table_name,
                Item=item,
            )
            
            logger.debug(f"Saved task {task.task_id} to DynamoDB")
            
        except ClientError as e:
            logger.error(f"Failed to save task {task.task_id}: {e}")
            raise
    
    def load_task(self, task_id: str) -> Optional[GovernanceTask]:
        """
        Load a task from DynamoDB.
        
        Args:
            task_id: Task identifier
            
        Returns:
            Task if found, None otherwise
        """
        try:
            response = self.dynamodb.get_item(
                TableName=self.table_name,
                Key={
                    "PK": {"S": f"TASK#{task_id}"},
                    "SK": {"S": "METADATA"},
                },
            )
            
            if "Item" not in response:
                return None
            
            item = response["Item"]
            
            task = GovernanceTask(
                task_id=item["task_id"]["S"],
                task_type=item["task_type"]["S"],
                priority=int(item["priority"]["N"]),
                status=item["status"]["S"],
                schedule_type=item["schedule_type"]["S"],
                parameters=json.loads(item["parameters"]["S"]),
                created_at=datetime.fromisoformat(item["created_at"]["S"]),
            )
            
            if "scheduled_at" in item:
                task.scheduled_at = datetime.fromisoformat(item["scheduled_at"]["S"])
            if "started_at" in item:
                task.started_at = datetime.fromisoformat(item["started_at"]["S"])
            if "completed_at" in item:
                task.completed_at = datetime.fromisoformat(item["completed_at"]["S"])
            if "error_message" in item:
                task.error_message = item["error_message"]["S"]
            if "result" in item:
                task.result = json.loads(item["result"]["S"])
            
            logger.debug(f"Loaded task {task_id} from DynamoDB")
            return task
            
        except ClientError as e:
            logger.error(f"Failed to load task {task_id}: {e}")
            raise
    
    def load_pending_tasks(self) -> List[GovernanceTask]:
        """
        Load all pending tasks from DynamoDB.
        
        Returns:
            List of tasks with PENDING status
        """
        try:
            # Query for all tasks with PENDING status
            response = self.dynamodb.query(
                TableName=self.table_name,
                IndexName="StatusIndex",  # Assumes GSI on status
                KeyConditionExpression="status = :status",
                ExpressionAttributeValues={
                    ":status": {"S": TaskStatus.PENDING},
                },
            )
            
            tasks = []
            for item in response.get("Items", []):
                task = GovernanceTask(
                    task_id=item["task_id"]["S"],
                    task_type=item["task_type"]["S"],
                    priority=int(item["priority"]["N"]),
                    status=item["status"]["S"],
                    schedule_type=item["schedule_type"]["S"],
                    parameters=json.loads(item["parameters"]["S"]),
                    created_at=datetime.fromisoformat(item["created_at"]["S"]),
                )
                
                if "scheduled_at" in item:
                    task.scheduled_at = datetime.fromisoformat(item["scheduled_at"]["S"])
                
                tasks.append(task)
            
            logger.info(f"Loaded {len(tasks)} pending tasks from DynamoDB")
            return tasks
            
        except ClientError as e:
            # If GSI doesn't exist, fall back to scan (less efficient)
            logger.warning(f"Failed to query by status, falling back to scan: {e}")
            return self._scan_pending_tasks()
    
    def _scan_pending_tasks(self) -> List[GovernanceTask]:
        """Scan for pending tasks (fallback method)."""
        try:
            response = self.dynamodb.scan(
                TableName=self.table_name,
                FilterExpression="begins_with(PK, :pk_prefix) AND status = :status",
                ExpressionAttributeValues={
                    ":pk_prefix": {"S": "TASK#"},
                    ":status": {"S": TaskStatus.PENDING},
                },
            )
            
            tasks = []
            for item in response.get("Items", []):
                task = GovernanceTask(
                    task_id=item["task_id"]["S"],
                    task_type=item["task_type"]["S"],
                    priority=int(item["priority"]["N"]),
                    status=item["status"]["S"],
                    schedule_type=item["schedule_type"]["S"],
                    parameters=json.loads(item["parameters"]["S"]),
                    created_at=datetime.fromisoformat(item["created_at"]["S"]),
                )
                
                if "scheduled_at" in item:
                    task.scheduled_at = datetime.fromisoformat(item["scheduled_at"]["S"])
                
                tasks.append(task)
            
            logger.info(f"Scanned {len(tasks)} pending tasks from DynamoDB")
            return tasks
            
        except ClientError as e:
            logger.error(f"Failed to scan pending tasks: {e}")
            raise
    
    def save_confirmation(self, confirmation: ConfirmationRequest) -> None:
        """
        Save a pending confirmation request to DynamoDB.
        
        Args:
            confirmation: Confirmation request to save
        """
        try:
            item = {
                "PK": {"S": f"CONFIRMATION#{confirmation.prompt_id}"},
                "SK": {"S": "METADATA"},
                "prompt_id": {"S": confirmation.prompt_id},
                "prompt_type": {"S": confirmation.prompt_type},
                "context": {"S": confirmation.context},
                "options": {"S": json.dumps(confirmation.options)},
                "created_at": {"S": confirmation.created_at.isoformat()},
                "expires_at": {"S": confirmation.expires_at.isoformat()},
                "priority": {"N": str(confirmation.priority.value)},
                "default_behavior": {"S": confirmation.default_behavior},
            }
            
            if confirmation.resource_details:
                item["resource_details"] = {"S": confirmation.resource_details.model_dump_json()}
            
            if confirmation.action:
                item["action"] = {"S": confirmation.action.model_dump_json()}
            
            if confirmation.impact_assessment:
                item["impact_assessment"] = {"S": confirmation.impact_assessment}
            
            self.dynamodb.put_item(
                TableName=self.table_name,
                Item=item,
            )
            
            logger.debug(f"Saved confirmation {confirmation.prompt_id} to DynamoDB")
            
        except ClientError as e:
            logger.error(f"Failed to save confirmation {confirmation.prompt_id}: {e}")
            raise
    
    def load_confirmation(self, prompt_id: str) -> Optional[ConfirmationRequest]:
        """
        Load a confirmation request from DynamoDB.
        
        Args:
            prompt_id: Prompt identifier
            
        Returns:
            Confirmation request if found, None otherwise
        """
        try:
            response = self.dynamodb.get_item(
                TableName=self.table_name,
                Key={
                    "PK": {"S": f"CONFIRMATION#{prompt_id}"},
                    "SK": {"S": "METADATA"},
                },
            )
            
            if "Item" not in response:
                return None
            
            item = response["Item"]
            
            # Note: This is a simplified reconstruction
            # In a real implementation, you'd need to properly deserialize
            # the resource_details and action objects
            confirmation = ConfirmationRequest(
                prompt_id=item["prompt_id"]["S"],
                prompt_type=item["prompt_type"]["S"],
                context=item["context"]["S"],
                options=json.loads(item["options"]["S"]),
                created_at=datetime.fromisoformat(item["created_at"]["S"]),
                expires_at=datetime.fromisoformat(item["expires_at"]["S"]),
                priority=int(item["priority"]["N"]),
                default_behavior=item["default_behavior"]["S"],
                action=None,  # Would need proper deserialization
                impact_assessment=item.get("impact_assessment", {}).get("S", ""),
            )
            
            logger.debug(f"Loaded confirmation {prompt_id} from DynamoDB")
            return confirmation
            
        except ClientError as e:
            logger.error(f"Failed to load confirmation {prompt_id}: {e}")
            raise
    
    def load_pending_confirmations(self) -> List[ConfirmationRequest]:
        """
        Load all pending confirmation requests from DynamoDB.
        
        Returns:
            List of pending confirmation requests
        """
        try:
            response = self.dynamodb.scan(
                TableName=self.table_name,
                FilterExpression="begins_with(PK, :pk_prefix)",
                ExpressionAttributeValues={
                    ":pk_prefix": {"S": "CONFIRMATION#"},
                },
            )
            
            confirmations = []
            for item in response.get("Items", []):
                # Simplified reconstruction
                confirmation = ConfirmationRequest(
                    prompt_id=item["prompt_id"]["S"],
                    prompt_type=item["prompt_type"]["S"],
                    context=item["context"]["S"],
                    options=json.loads(item["options"]["S"]),
                    created_at=datetime.fromisoformat(item["created_at"]["S"]),
                    expires_at=datetime.fromisoformat(item["expires_at"]["S"]),
                    priority=int(item["priority"]["N"]),
                    default_behavior=item["default_behavior"]["S"],
                    action=None,
                    impact_assessment=item.get("impact_assessment", {}).get("S", ""),
                )
                confirmations.append(confirmation)
            
            logger.info(f"Loaded {len(confirmations)} pending confirmations from DynamoDB")
            return confirmations
            
        except ClientError as e:
            logger.error(f"Failed to load pending confirmations: {e}")
            raise
    
    def delete_confirmation(self, prompt_id: str) -> None:
        """
        Delete a confirmation request from DynamoDB.
        
        Args:
            prompt_id: Prompt identifier
        """
        try:
            self.dynamodb.delete_item(
                TableName=self.table_name,
                Key={
                    "PK": {"S": f"CONFIRMATION#{prompt_id}"},
                    "SK": {"S": "METADATA"},
                },
            )
            
            logger.debug(f"Deleted confirmation {prompt_id} from DynamoDB")
            
        except ClientError as e:
            logger.error(f"Failed to delete confirmation {prompt_id}: {e}")
            raise
    
    def restore_state(self) -> Dict[str, any]:
        """
        Restore scheduler state from DynamoDB on restart.
        
        Returns:
            Dictionary containing:
            - pending_tasks: List of pending tasks
            - pending_confirmations: List of pending confirmations
        """
        logger.info("Restoring scheduler state from DynamoDB")
        
        pending_tasks = self.load_pending_tasks()
        pending_confirmations = self.load_pending_confirmations()
        
        logger.info(
            f"Restored state: {len(pending_tasks)} pending tasks, "
            f"{len(pending_confirmations)} pending confirmations"
        )
        
        return {
            "pending_tasks": pending_tasks,
            "pending_confirmations": pending_confirmations,
        }
