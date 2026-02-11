# Design Document: AWS Governance Agent

## Overview

The AWS Governance Agent is an event-driven autonomous system that continuously monitors AWS infrastructure, enforces governance policies, and coordinates with human operators through a structured prompt-and-confirmation workflow. The system operates as a long-running service that balances automated enforcement with human oversight, ensuring compliance while maintaining operational control.

The agent architecture follows a modular design with clear separation between:
- **Resource monitoring and discovery** - Tracking AWS infrastructure state
- **Policy evaluation** - Determining compliance and required actions
- **User interaction** - Managing prompts and confirmations
- **Action execution** - Applying remediation and governance tasks
- **Audit and reporting** - Recording all activities for compliance

The system is designed to be deployed as a containerized application running on AWS infrastructure (ECS, EKS, or Lambda) with access to AWS APIs through IAM roles.

## Architecture

### High-Level Architecture

```mermaid
graph TB
    subgraph "AWS Governance Agent"
        Scheduler[Task Scheduler]
        Discovery[Resource Discovery Engine]
        PolicyEngine[Policy Evaluation Engine]
        PromptManager[Prompt & Confirmation Manager]
        Executor[Action Executor]
        AuditLog[Audit Logger]
        ConfigManager[Configuration Manager]
    end
    
    subgraph "External Systems"
        AWS[AWS APIs]
        Storage[Audit Storage<br/>S3/DynamoDB]
        Notifications[Notification Channels<br/>SNS/Email/Slack]
        ConfigSource[Configuration Source<br/>S3/Parameter Store]
    end
    
    Scheduler --> Discovery
    Discovery --> AWS
    Discovery --> PolicyEngine
    PolicyEngine --> PromptManager
    PolicyEngine --> Executor
    PromptManager --> Notifications
    PromptManager --> Executor
    Executor --> AWS
    Executor --> AuditLog
    AuditLog --> Storage
    ConfigManager --> ConfigSource
    ConfigManager --> PolicyEngine
```

### Component Interaction Flow

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant D as Discovery
    participant P as Policy Engine
    participant PM as Prompt Manager
    participant E as Executor
    participant A as Audit Logger
    
    S->>D: Trigger discovery scan
    D->>D: Query AWS APIs for resources
    D->>P: Send discovered resources
    P->>P: Evaluate against policies
    
    alt Violation requires confirmation
        P->>PM: Request user confirmation
        PM->>PM: Generate prompt
        PM-->>User: Send notification
        User-->>PM: Provide confirmation
        PM->>E: Execute approved action
    else Auto-remediation allowed
        P->>E: Execute action directly
    end
    
    E->>E: Apply remediation
    E->>A: Log action
    A->>A: Persist audit record
```

## Components and Interfaces

### 1. Task Scheduler

**Responsibility**: Orchestrates periodic governance tasks and responds to AWS events.

**Interface**:
```python
class TaskScheduler:
    def schedule_periodic_task(task: GovernanceTask, interval: Duration) -> TaskId
    def schedule_event_driven_task(event_pattern: EventPattern, task: GovernanceTask) -> TaskId
    def cancel_task(task_id: TaskId) -> bool
    def get_pending_tasks() -> List[TaskId]
```

**Behavior**:
- Maintains a queue of scheduled governance tasks
- Triggers resource discovery scans at configured intervals
- Listens to AWS EventBridge for resource creation/modification events
- Manages task priorities and execution order

### 2. Resource Discovery Engine

**Responsibility**: Discovers and maintains inventory of AWS resources across regions and accounts.

**Interface**:
```python
class ResourceDiscoveryEngine:
    def discover_resources(filters: ResourceFilters) -> List[AWSResource]
    def get_resource_inventory() -> ResourceInventory
    def update_resource_state(resource_id: str, state: ResourceState) -> None
    def remove_resource(resource_id: str) -> None
```

**Data Model**:
```python
class AWSResource:
    resource_id: str
    resource_type: str  # EC2, S3, IAM, etc.
    region: str
    account_id: str
    tags: Dict[str, str]
    state: ResourceState
    discovered_at: datetime
    last_checked: datetime
```

**Behavior**:
- Uses AWS SDK to query resources across configured regions
- Supports multi-account discovery through assumed roles
- Caches resource inventory in memory with periodic refresh
- Detects new, modified, and deleted resources

### 3. Policy Evaluation Engine

**Responsibility**: Evaluates resources against governance policies and determines required actions.

**Interface**:
```python
class PolicyEvaluationEngine:
    def load_policies(source: ConfigurationSource) -> None
    def evaluate_resource(resource: AWSResource) -> EvaluationResult
    def evaluate_all_resources() -> List[EvaluationResult]
    def validate_policy(policy: Policy) -> ValidationResult
```

**Data Model**:
```python
class Policy:
    policy_id: str
    name: str
    description: str
    policy_type: PolicyType  # TAGGING, SECURITY, COST, COMPLIANCE
    resource_types: List[str]
    conditions: List[Condition]
    remediation: RemediationConfig
    requires_confirmation: bool
    severity: Severity  # LOW, MEDIUM, HIGH, CRITICAL

class EvaluationResult:
    resource: AWSResource
    policy: Policy
    compliant: bool
    violations: List[Violation]
    recommended_action: Optional[RemediationAction]
```

**Behavior**:
- Loads policies from configuration source (S3, Parameter Store, local file)
- Evaluates each resource against applicable policies
- Determines if automatic remediation is allowed based on policy configuration
- Generates remediation actions for non-compliant resources

### 4. Prompt and Confirmation Manager

**Responsibility**: Manages user interactions through prompts and confirmation requests.

**Interface**:
```python
class PromptManager:
    def create_prompt(context: PromptContext, options: List[str]) -> PromptId
    def request_confirmation(action: RemediationAction, resource: AWSResource) -> ConfirmationId
    def get_response(prompt_id: PromptId, timeout: Duration) -> Optional[UserResponse]
    def get_pending_prompts() -> List[Prompt]
    def cancel_prompt(prompt_id: PromptId) -> None
```

**Data Model**:
```python
class Prompt:
    prompt_id: str
    prompt_type: PromptType  # INPUT_REQUEST, CONFIRMATION
    context: str
    resource_details: Optional[AWSResource]
    options: List[str]
    created_at: datetime
    expires_at: datetime
    priority: Priority

class UserResponse:
    prompt_id: str
    user_id: str
    response: str
    timestamp: datetime
    
class ConfirmationRequest(Prompt):
    action: RemediationAction
    impact_assessment: str
    default_behavior: DefaultBehavior  # APPROVE, REJECT, ESCALATE
```

**Behavior**:
- Generates structured prompts with context and options
- Sends notifications through configured channels (SNS, email, Slack)
- Tracks pending prompts and manages timeouts
- Applies default behavior when confirmations timeout
- Prioritizes prompts based on severity and impact

### 5. Action Executor

**Responsibility**: Executes approved remediation actions and governance tasks on AWS resources.

**Interface**:
```python
class ActionExecutor:
    def execute_action(action: RemediationAction, resource: AWSResource) -> ExecutionResult
    def validate_action(action: RemediationAction) -> ValidationResult
    def rollback_action(execution_id: str) -> RollbackResult
    def get_execution_status(execution_id: str) -> ExecutionStatus
```

**Data Model**:
```python
class RemediationAction:
    action_id: str
    action_type: ActionType  # TAG, DELETE, MODIFY, STOP, ENCRYPT
    target_resource: AWSResource
    parameters: Dict[str, Any]
    approved_by: Optional[str]
    approved_at: Optional[datetime]

class ExecutionResult:
    execution_id: str
    action: RemediationAction
    success: bool
    error_message: Optional[str]
    executed_at: datetime
    changes_applied: List[str]
```

**Behavior**:
- Validates actions before execution
- Applies changes to AWS resources through AWS SDK
- Implements retry logic with exponential backoff
- Respects AWS API rate limits
- Records all execution attempts and results

### 6. Audit Logger

**Responsibility**: Records all governance activities for compliance and audit purposes.

**Interface**:
```python
class AuditLogger:
    def log_discovery(resources: List[AWSResource]) -> None
    def log_evaluation(result: EvaluationResult) -> None
    def log_prompt(prompt: Prompt) -> None
    def log_user_response(response: UserResponse) -> None
    def log_execution(result: ExecutionResult) -> None
    def generate_compliance_report(period: TimePeriod) -> ComplianceReport
```

**Data Model**:
```python
class AuditEntry:
    entry_id: str
    timestamp: datetime
    event_type: EventType
    actor: str  # SYSTEM or user_id
    resource: Optional[AWSResource]
    action: Optional[str]
    result: str
    metadata: Dict[str, Any]

class ComplianceReport:
    period: TimePeriod
    total_resources: int
    compliant_resources: int
    violations_by_policy: Dict[str, int]
    remediations_executed: int
    user_confirmations: int
    compliance_rate: float
```

**Behavior**:
- Persists audit entries to durable storage (S3, DynamoDB)
- Structures logs for easy querying and analysis
- Generates periodic compliance reports
- Supports audit trail reconstruction

### 7. Configuration Manager

**Responsibility**: Loads and manages agent configuration and policies.

**Interface**:
```python
class ConfigurationManager:
    def load_configuration() -> Configuration
    def reload_configuration() -> None
    def get_policy_configuration() -> List[Policy]
    def validate_configuration() -> ValidationResult
    def watch_for_changes(callback: Callable) -> None
```

**Data Model**:
```python
class Configuration:
    aws_regions: List[str]
    aws_accounts: List[str]
    discovery_interval: Duration
    notification_channels: List[NotificationChannel]
    policy_source: ConfigurationSource
    audit_storage: StorageConfig
    retry_policy: RetryConfig
    timeout_defaults: Dict[str, Duration]
```

**Behavior**:
- Loads configuration from multiple sources (env vars, files, Parameter Store)
- Validates configuration on startup
- Watches for configuration changes and triggers reloads
- Provides configuration to other components

## Infrastructure and Deployment

### AWS Infrastructure Components

The AWS Governance Agent requires the following AWS infrastructure components, which will be defined in CloudFormation templates:

**Compute**:
- **ECS Fargate Service** or **Lambda Function**: Runs the governance agent application
- **ECS Task Definition**: Defines container configuration, resource limits, and IAM role
- **Application Load Balancer** (optional): For health checks and API endpoints

**Storage**:
- **DynamoDB Tables**:
  - `governance-agent-state`: Stores pending prompts, task queue, and execution state
  - `governance-agent-audit`: Stores audit log entries for fast querying
- **S3 Buckets**:
  - `governance-agent-config`: Stores policy configurations and agent settings
  - `governance-agent-audit-archive`: Long-term storage for audit logs and compliance reports

**Networking**:
- **VPC**: Isolated network for agent resources
- **Private Subnets**: For ECS tasks/Lambda functions
- **Security Groups**: Control inbound/outbound traffic
- **VPC Endpoints**: For private access to AWS services (S3, DynamoDB, SNS, STS)

**IAM**:
- **Execution Role**: Allows ECS/Lambda to pull images and write logs
- **Task Role**: Grants agent permissions to:
  - Read/write DynamoDB tables
  - Read/write S3 buckets
  - Describe and modify AWS resources (EC2, S3, IAM, etc.)
  - Publish to SNS topics
  - Assume roles in other accounts (for multi-account governance)

**Monitoring and Notifications**:
- **CloudWatch Log Groups**: Centralized logging for agent operations
- **CloudWatch Alarms**: Alert on errors, high resource usage, or failed tasks
- **SNS Topics**: 
  - `governance-agent-alerts`: Critical alerts and errors
  - `governance-agent-prompts`: User prompts and confirmation requests
- **EventBridge Rules**: Trigger agent on AWS resource events (optional)

**Secrets Management**:
- **Secrets Manager** or **Systems Manager Parameter Store**: Store sensitive configuration (API keys, credentials)

### CloudFormation Template Structure

The infrastructure will be organized into modular CloudFormation templates:

1. **network.yaml**: VPC, subnets, security groups, VPC endpoints
2. **storage.yaml**: DynamoDB tables, S3 buckets
3. **iam.yaml**: IAM roles and policies
4. **compute.yaml**: ECS service or Lambda function
5. **monitoring.yaml**: CloudWatch alarms, SNS topics, EventBridge rules
6. **main.yaml**: Master template that orchestrates all stacks

### Deployment Architecture

```mermaid
graph TB
    subgraph "AWS Account"
        subgraph "VPC"
            subgraph "Private Subnet"
                ECS[ECS Fargate Task<br/>Governance Agent]
            end
            SG[Security Group]
        end
        
        subgraph "Storage"
            DDB1[DynamoDB<br/>State Table]
            DDB2[DynamoDB<br/>Audit Table]
            S3Config[S3<br/>Config Bucket]
            S3Audit[S3<br/>Audit Archive]
        end
        
        subgraph "Monitoring"
            CW[CloudWatch Logs]
            SNS1[SNS<br/>Alerts Topic]
            SNS2[SNS<br/>Prompts Topic]
        end
        
        subgraph "AWS Services"
            EC2[EC2 API]
            S3API[S3 API]
            IAM[IAM API]
            Other[Other AWS APIs]
        end
        
        ECS --> DDB1
        ECS --> DDB2
        ECS --> S3Config
        ECS --> S3Audit
        ECS --> CW
        ECS --> SNS1
        ECS --> SNS2
        ECS --> EC2
        ECS --> S3API
        ECS --> IAM
        ECS --> Other
    end
    
    Users[Users] --> SNS2
    Admins[Admins] --> SNS1
```

### Multi-Account Setup

For multi-account governance, the agent uses cross-account IAM roles:

1. **Central Account**: Runs the governance agent
2. **Target Accounts**: Accounts to be governed
3. **Cross-Account Roles**: Each target account has a role that the agent can assume

```mermaid
graph LR
    subgraph "Central Account"
        Agent[Governance Agent]
    end
    
    subgraph "Target Account 1"
        Role1[GovernanceRole]
        Resources1[AWS Resources]
    end
    
    subgraph "Target Account 2"
        Role2[GovernanceRole]
        Resources2[AWS Resources]
    end
    
    Agent -->|AssumeRole| Role1
    Agent -->|AssumeRole| Role2
    Role1 --> Resources1
    Role2 --> Resources2
```

### Deployment Process

1. **Prerequisites**:
   - AWS CLI configured with appropriate credentials
   - CloudFormation templates in S3 or local directory
   - Configuration files prepared (policies, settings)

2. **Stack Deployment Order**:
   ```bash
   # Deploy network infrastructure
   aws cloudformation create-stack --stack-name governance-agent-network \
     --template-body file://network.yaml
   
   # Deploy storage
   aws cloudformation create-stack --stack-name governance-agent-storage \
     --template-body file://storage.yaml
   
   # Deploy IAM roles
   aws cloudformation create-stack --stack-name governance-agent-iam \
     --template-body file://iam.yaml --capabilities CAPABILITY_IAM
   
   # Deploy monitoring
   aws cloudformation create-stack --stack-name governance-agent-monitoring \
     --template-body file://monitoring.yaml
   
   # Deploy compute (agent application)
   aws cloudformation create-stack --stack-name governance-agent-compute \
     --template-body file://compute.yaml
   ```

3. **Configuration Upload**:
   ```bash
   # Upload policy configurations to S3
   aws s3 cp policies/ s3://governance-agent-config/policies/ --recursive
   
   # Upload agent configuration
   aws s3 cp config.yaml s3://governance-agent-config/config.yaml
   ```

4. **Verification**:
   - Check ECS task or Lambda function is running
   - Verify CloudWatch logs show successful startup
   - Confirm agent can access AWS APIs
   - Test notification delivery

### Configuration Management

The agent loads configuration from multiple sources in priority order:

1. **Environment Variables**: Highest priority, for runtime overrides
2. **S3 Configuration File**: Primary configuration source
3. **Systems Manager Parameter Store**: For sensitive values
4. **Default Values**: Fallback for optional settings

Example configuration structure:
```yaml
# config.yaml
agent:
  name: "governance-agent-prod"
  regions:
    - us-east-1
    - us-west-2
  accounts:
    - "123456789012"
    - "234567890123"

discovery:
  interval: 300  # seconds
  resource_types:
    - ec2:instance
    - s3:bucket
    - iam:role

policies:
  source: s3://governance-agent-config/policies/
  reload_interval: 60  # seconds

notifications:
  channels:
    - type: sns
      topic_arn: arn:aws:sns:us-east-1:123456789012:governance-agent-prompts
      severity_threshold: MEDIUM
    - type: email
      endpoint: admin@example.com
      severity_threshold: HIGH

audit:
  dynamodb_table: governance-agent-audit
  s3_archive_bucket: governance-agent-audit-archive
  archive_after_days: 90

retry:
  max_attempts: 3
  initial_delay: 1
  backoff_multiplier: 2
  max_delay: 30

timeouts:
  confirmation_default: 3600  # 1 hour
  api_call: 30
```

## Data Models

### Core Domain Models

```python
# Resource Types
class ResourceType(Enum):
    EC2_INSTANCE = "ec2:instance"
    S3_BUCKET = "s3:bucket"
    IAM_ROLE = "iam:role"
    IAM_USER = "iam:user"
    RDS_INSTANCE = "rds:instance"
    LAMBDA_FUNCTION = "lambda:function"
    # ... additional types

# Policy Types
class PolicyType(Enum):
    TAGGING = "tagging"
    SECURITY = "security"
    COST = "cost"
    COMPLIANCE = "compliance"

# Severity Levels
class Severity(Enum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4

# Action Types
class ActionType(Enum):
    ADD_TAG = "add_tag"
    REMOVE_TAG = "remove_tag"
    STOP_RESOURCE = "stop_resource"
    DELETE_RESOURCE = "delete_resource"
    MODIFY_CONFIGURATION = "modify_configuration"
    ENABLE_ENCRYPTION = "enable_encryption"
    APPLY_SECURITY_GROUP = "apply_security_group"

# Notification Channels
class NotificationChannel:
    channel_type: ChannelType  # EMAIL, SNS, SLACK
    endpoint: str
    severity_threshold: Severity
```

### State Management

The agent maintains several types of state:

1. **Resource Inventory** - In-memory cache with periodic persistence
2. **Pending Prompts** - Persisted to handle restarts
3. **Task Queue** - Persisted scheduled and pending tasks
4. **Execution History** - Recent execution results for idempotency

State persistence uses DynamoDB for structured data and S3 for audit logs and reports.


## Correctness Properties

A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.

### Property 1: Prompt Structure Completeness

*For any* scenario requiring user input, when a prompt is generated, the prompt should contain context information, required information fields, available options, and be formatted in a structured manner with actionable choices.

**Validates: Requirements 1.1, 1.2, 1.5**

### Property 2: Prompt Identifier Uniqueness

*For any* set of prompts created by the system, all prompt identifiers should be unique across the entire set.

**Validates: Requirements 1.3**

### Property 3: Prompt Prioritization Order

*For any* collection of pending prompts with different urgency and impact levels, the prompts should be ordered such that higher urgency and higher impact prompts appear before lower urgency and lower impact prompts.

**Validates: Requirements 1.4**

### Property 4: Confirmation Request Structure

*For any* remediation action requiring confirmation, the generated confirmation request should contain a description of the proposed action, details of affected AWS resources, and an assessment of potential impact.

**Validates: Requirements 2.1, 2.2**

### Property 5: Confirmation Approval Workflow

*For any* confirmation request, when a user provides approval, the system should validate the response and execute the approved remediation action.

**Validates: Requirements 2.3**

### Property 6: Confirmation Rejection Workflow

*For any* confirmation request, when a user provides rejection, the system should cancel the associated action and create an audit log entry recording the rejection decision.

**Validates: Requirements 2.4**

### Property 7: Confirmation Timeout Behavior

*For any* confirmation request with a configured default behavior (approve, reject, or escalate), when the request times out without user response, the system should apply the configured default behavior.

**Validates: Requirements 2.5**

### Property 8: Remediation Path Routing

*For any* policy violation, the system should route to automatic remediation (without confirmation) if the policy allows automatic remediation, and should generate a confirmation request if automatic remediation is not permitted.

**Validates: Requirements 3.2, 3.3, 3.4**

### Property 9: Policy Validation and Error Handling

*For any* policy configuration, the system should validate the policy syntax and configuration, and if validation fails, should log the error and generate a user notification.

**Validates: Requirements 4.3, 4.4**

### Property 10: Resource Inventory Consistency

*For any* resource discovery operation, discovered resources should be added to the inventory with their current state, and when resources are deleted, they should be removed from the inventory.

**Validates: Requirements 5.3, 5.4**

### Property 11: Resource Filtering Correctness

*For any* resource inventory and filter criteria (type, tag, region, or account), applying the filter should return only resources that match all specified filter criteria.

**Validates: Requirements 5.5**

### Property 12: Comprehensive Audit Logging

*For any* governance task execution or user response to a prompt/confirmation, the system should create an audit log entry containing the event details, timestamp, and actor identity.

**Validates: Requirements 6.1, 6.2**

### Property 13: Compliance Report Completeness

*For any* time period with audit data, generated compliance reports should include summaries of policy violations, remediation actions, compliance rates, response times, and user interaction metrics.

**Validates: Requirements 6.4, 6.5**

### Property 14: API Retry with Exponential Backoff

*For any* AWS API call that fails, the system should retry the call with exponential backoff delays, attempting up to 3 total attempts before giving up.

**Validates: Requirements 7.1**

### Property 15: Rate Limit Respect

*For any* sequence of AWS API calls, when rate limit errors are encountered, subsequent requests should be queued and executed at a rate that respects the API rate limit constraints.

**Validates: Requirements 7.2**

### Property 16: Unrecoverable Error Handling

*For any* unrecoverable error encountered during operation, the system should create an audit log entry for the error and generate a user notification.

**Validates: Requirements 7.3, 7.4**

### Property 17: Notification Channel Routing

*For any* configuration specifying notification channels, prompts and alerts should be sent through all configured channels matching the severity threshold.

**Validates: Requirements 8.2**

### Property 18: Remediation Threshold Enforcement

*For any* policy violation with a configured risk level, the system should apply automatic remediation if the risk level is below the configured threshold, and require manual confirmation if the risk level meets or exceeds the threshold.

**Validates: Requirements 8.3**

### Property 19: Configuration Validation on Startup

*For any* configuration that is invalid or missing required values, the system should fail to start and provide clear error messages describing the configuration problems.

**Validates: Requirements 8.4**

## Error Handling

### Error Categories

The system handles four categories of errors:

1. **AWS API Errors**
   - Transient failures (network issues, throttling)
   - Rate limiting
   - Permission errors
   - Resource not found errors

2. **Configuration Errors**
   - Invalid policy syntax
   - Missing required configuration
   - Invalid notification channel configuration

3. **User Interaction Errors**
   - Timeout on confirmation requests
   - Invalid user responses
   - Communication channel failures

4. **System Errors**
   - State persistence failures
   - Audit log write failures
   - Internal component failures

### Error Handling Strategies

**Retry with Exponential Backoff**:
- Applied to transient AWS API failures
- Initial delay: 1 second
- Backoff multiplier: 2x
- Maximum attempts: 3
- Maximum delay: 30 seconds

**Rate Limit Handling**:
- Queue requests when rate limits are hit
- Implement token bucket algorithm for rate limiting
- Respect Retry-After headers from AWS
- Distribute requests across time windows

**Graceful Degradation**:
- Continue operating with reduced functionality when non-critical components fail
- Log all degraded operations for later review
- Notify users of degraded state

**State Recovery**:
- Persist critical state (pending confirmations, task queue) to DynamoDB
- On restart, reload state and resume operations
- Implement idempotency for all AWS operations to handle duplicate executions

**User Notification**:
- All errors that require user attention trigger notifications
- Error messages include context, affected resources, and suggested actions
- Critical errors escalate through multiple notification channels

### Error Response Examples

```python
# AWS API Failure with Retry
try:
    response = aws_client.describe_instances()
except ClientError as e:
    if e.response['Error']['Code'] in RETRYABLE_ERRORS:
        retry_with_backoff(lambda: aws_client.describe_instances())
    else:
        log_error(e)
        notify_user(f"AWS API error: {e}")
        raise

# Configuration Validation Error
def validate_policy(policy: Policy) -> ValidationResult:
    errors = []
    if not policy.resource_types:
        errors.append("Policy must specify at least one resource type")
    if not policy.conditions:
        errors.append("Policy must specify at least one condition")
    
    if errors:
        return ValidationResult(valid=False, errors=errors)
    return ValidationResult(valid=True, errors=[])

# Confirmation Timeout Handling
def handle_confirmation_timeout(confirmation: ConfirmationRequest):
    if confirmation.default_behavior == DefaultBehavior.APPROVE:
        execute_action(confirmation.action)
        audit_log.log_execution(confirmation.action, approved_by="SYSTEM_DEFAULT")
    elif confirmation.default_behavior == DefaultBehavior.REJECT:
        cancel_action(confirmation.action)
        audit_log.log_cancellation(confirmation.action, reason="TIMEOUT")
    else:  # ESCALATE
        escalate_to_admin(confirmation)
```

## Testing Strategy

### Dual Testing Approach

The AWS Governance Agent requires both unit testing and property-based testing to ensure comprehensive correctness:

- **Unit tests**: Verify specific examples, edge cases, and error conditions
- **Property tests**: Verify universal properties across all inputs using randomized test data

Both testing approaches are complementary and necessary. Unit tests catch concrete bugs in specific scenarios, while property tests verify general correctness across a wide range of inputs.

### Property-Based Testing

**Library Selection**: Use **Hypothesis** for Python implementation (or fast-check for TypeScript, QuickCheck for other languages).

**Configuration**:
- Minimum 100 iterations per property test (due to randomization)
- Each property test must reference its design document property
- Tag format: `# Feature: aws-governance-agent, Property {number}: {property_text}`

**Property Test Implementation**:
- Each correctness property listed above must be implemented as a single property-based test
- Tests should generate random valid inputs (resources, policies, prompts, etc.)
- Tests should verify the property holds for all generated inputs
- Tests should include edge cases in the generation strategy (empty lists, maximum values, etc.)

**Example Property Test**:
```python
from hypothesis import given, strategies as st

# Feature: aws-governance-agent, Property 2: Prompt Identifier Uniqueness
@given(st.lists(st.builds(create_random_prompt_scenario), min_size=1, max_size=100))
def test_prompt_identifiers_are_unique(scenarios):
    """For any set of prompts, all IDs should be unique"""
    prompts = [prompt_manager.create_prompt(scenario) for scenario in scenarios]
    prompt_ids = [p.prompt_id for p in prompts]
    assert len(prompt_ids) == len(set(prompt_ids)), "Prompt IDs must be unique"
```

### Unit Testing

**Focus Areas**:
- Specific examples demonstrating correct behavior
- Edge cases (empty resources, missing tags, invalid formats)
- Error conditions (API failures, invalid configurations, timeouts)
- Integration points between components
- AWS SDK mock interactions

**Unit Test Balance**:
- Avoid writing too many unit tests for scenarios covered by property tests
- Focus unit tests on concrete examples that illustrate important behaviors
- Use unit tests for integration testing between components
- Property tests handle comprehensive input coverage

**Example Unit Tests**:
```python
def test_prompt_includes_resource_details():
    """Specific example: prompt for EC2 instance includes instance ID and type"""
    resource = AWSResource(
        resource_id="i-1234567890abcdef0",
        resource_type="ec2:instance",
        region="us-east-1"
    )
    prompt = prompt_manager.create_prompt(
        PromptContext(resource=resource, reason="missing_tags")
    )
    assert "i-1234567890abcdef0" in prompt.context
    assert "ec2:instance" in prompt.context

def test_confirmation_timeout_with_reject_default():
    """Edge case: confirmation times out with REJECT default behavior"""
    action = RemediationAction(action_type=ActionType.DELETE_RESOURCE)
    confirmation = prompt_manager.request_confirmation(
        action=action,
        default_behavior=DefaultBehavior.REJECT
    )
    
    # Simulate timeout
    time.sleep(confirmation.timeout + 1)
    
    result = executor.get_execution_status(action.action_id)
    assert result.status == ExecutionStatus.CANCELLED
    assert "TIMEOUT" in audit_log.get_latest_entry().metadata

def test_api_retry_on_throttling():
    """Error condition: AWS API throttling triggers retry"""
    mock_client = Mock()
    mock_client.describe_instances.side_effect = [
        ClientError({'Error': {'Code': 'Throttling'}}, 'describe_instances'),
        ClientError({'Error': {'Code': 'Throttling'}}, 'describe_instances'),
        {'Reservations': []}  # Success on third attempt
    ]
    
    discovery = ResourceDiscoveryEngine(client=mock_client)
    resources = discovery.discover_resources()
    
    assert mock_client.describe_instances.call_count == 3
    assert resources is not None
```

### Integration Testing

**Test Scenarios**:
- End-to-end workflow: discovery → evaluation → confirmation → execution → audit
- Multi-component interactions with real AWS SDK (using LocalStack or moto)
- Configuration loading from different sources
- State persistence and recovery across restarts
- Notification delivery through different channels

### Test Coverage Goals

- **Unit test coverage**: 80%+ of code lines
- **Property test coverage**: 100% of correctness properties
- **Integration test coverage**: All major workflows
- **Error path coverage**: All error handling branches

### Continuous Testing

- Run unit tests on every commit
- Run property tests (with reduced iterations) on every commit
- Run full property test suite (100+ iterations) nightly
- Run integration tests before releases
- Monitor test execution time and optimize slow tests
