# AWS Governance Agent - Configuration Guide

This guide provides detailed information about configuring the AWS Governance Agent.

## Table of Contents

1. [Configuration Sources](#configuration-sources)
2. [Configuration File Structure](#configuration-file-structure)
3. [Agent Identity](#agent-identity)
4. [Resource Discovery](#resource-discovery)
5. [Policy Management](#policy-management)
6. [Audit and Compliance](#audit-and-compliance)
7. [Notifications](#notifications)
8. [Remediation](#remediation)
9. [Error Handling](#error-handling)
10. [Performance Tuning](#performance-tuning)
11. [Multi-Account Setup](#multi-account-setup)
12. [Environment Variables](#environment-variables)

## Configuration Sources

The agent loads configuration from multiple sources in the following priority order (highest to lowest):

1. **Environment Variables** - Runtime overrides
2. **S3 Configuration File** - Primary configuration source for production
3. **AWS Systems Manager Parameter Store** - For sensitive values
4. **Local Configuration File** - For development and testing
5. **Default Values** - Built-in fallback values

### Loading from S3

```yaml
# Set the S3 location in your environment or config
CONFIG_SOURCE: "s3://my-bucket/config/agent-config.yaml"
```

The agent will automatically download and parse the configuration from S3 on startup and when changes are detected.

### Loading from Parameter Store

```yaml
# Individual parameters can be loaded from Parameter Store
# Use the parameter-store:// prefix
policy_source: "parameter-store:///governance-agent/policies"
```

## Configuration File Structure

The configuration file uses YAML format. See `config.example.yaml` for a complete example with all available options.

### Minimal Configuration

```yaml
aws_regions:
  - us-east-1
aws_accounts:
  - "123456789012"
policy_source: "file:///path/to/policies/"
audit_storage:
  dynamodb_table: "governance-agent-audit"
  s3_bucket: "governance-agent-audit-archive"
```

## Agent Identity

```yaml
agent_name: "governance-agent-prod"
```

- **agent_name**: Unique identifier for this agent instance
- Useful when running multiple agents in different environments
- Appears in audit logs and notifications

## Resource Discovery

### Basic Discovery Configuration

```yaml
discovery_interval: 300  # seconds
resource_types:
  - "ec2:instance"
  - "s3:bucket"
  - "rds:instance"
```

### Event-Driven Discovery

Enable immediate response to resource changes:

```yaml
event_driven_discovery: true
eventbridge_rule_arn: "arn:aws:events:us-east-1:123456789012:rule/governance-agent-events"
```

**Requirements:**
- EventBridge rule must be configured to send events to the agent
- Rule should filter for resource creation/modification events
- Agent must have permissions to receive EventBridge events

### Supported Resource Types

| Resource Type | Description |
|--------------|-------------|
| `ec2:instance` | EC2 instances |
| `ec2:volume` | EBS volumes |
| `ec2:snapshot` | EBS snapshots |
| `ec2:security-group` | Security groups |
| `s3:bucket` | S3 buckets |
| `iam:role` | IAM roles |
| `iam:user` | IAM users |
| `iam:policy` | IAM policies |
| `rds:instance` | RDS database instances |
| `rds:cluster` | RDS clusters |
| `lambda:function` | Lambda functions |
| `dynamodb:table` | DynamoDB tables |
| `ecs:cluster` | ECS clusters |
| `ecs:service` | ECS services |

## Policy Management

### Policy Source Configuration

```yaml
policy_source: "s3://governance-agent-config/policies/"
policy_reload_interval: 60  # seconds
```

**Supported formats:**
- `s3://bucket/path/` - Load from S3 (recommended)
- `file:///absolute/path/` - Load from local filesystem
- `parameter-store:///path` - Load from Parameter Store

### Policy File Organization

Organize policies by type:

```
policies/
├── tagging/
│   ├── required-tags.yaml
│   └── environment-validation.yaml
├── security/
│   ├── s3-encryption.yaml
│   └── rds-public-access.yaml
├── cost/
│   ├── unused-volumes.yaml
│   └── stopped-instances.yaml
└── compliance/
    └── lambda-runtimes.yaml
```

## Audit and Compliance

### Audit Storage

```yaml
audit_storage:
  dynamodb_table: "governance-agent-audit"
  s3_bucket: "governance-agent-audit-archive"
  archive_after_days: 90
  batch_writes: true
  batch_size: 25
```

- **dynamodb_table**: Fast querying of recent audit entries
- **s3_bucket**: Long-term cost-effective storage
- **archive_after_days**: When to move entries from DynamoDB to S3
- **batch_writes**: Enable batch writing for better performance
- **batch_size**: Number of entries to write in each batch (max 25)

### Compliance Reports

```yaml
compliance_reports:
  enabled: true
  schedule: "0 2 * * *"  # Daily at 2 AM UTC
  s3_bucket: "governance-agent-audit-archive"
  s3_prefix: "compliance-reports/"
```

**Schedule format**: Cron expression (minute hour day month weekday)

Examples:
- `0 2 * * *` - Daily at 2 AM
- `0 2 * * 1` - Weekly on Monday at 2 AM
- `0 2 1 * *` - Monthly on the 1st at 2 AM

## Notifications

### Channel Configuration

```yaml
notification_channels:
  - channel_type: "sns"
    endpoint: "arn:aws:sns:us-east-1:123456789012:topic"
    severity_threshold: "HIGH"
  
  - channel_type: "email"
    endpoint: "admin@example.com"
    severity_threshold: "MEDIUM"
  
  - channel_type: "slack"
    endpoint: "https://hooks.slack.com/services/YOUR/WEBHOOK/URL"
    severity_threshold: "LOW"
    format:
      username: "AWS Governance Agent"
      icon_emoji: ":shield:"
```

### Severity Thresholds

Notifications are sent when the event severity meets or exceeds the threshold:

| Threshold | Receives |
|-----------|----------|
| LOW | LOW, MEDIUM, HIGH, CRITICAL |
| MEDIUM | MEDIUM, HIGH, CRITICAL |
| HIGH | HIGH, CRITICAL |
| CRITICAL | CRITICAL only |

### Channel Types

#### SNS
```yaml
- channel_type: "sns"
  endpoint: "arn:aws:sns:region:account:topic-name"
  severity_threshold: "HIGH"
```

#### Email
```yaml
- channel_type: "email"
  endpoint: "user@example.com"
  severity_threshold: "MEDIUM"
```

#### Slack
```yaml
- channel_type: "slack"
  endpoint: "https://hooks.slack.com/services/T00/B00/XXX"
  severity_threshold: "LOW"
  format:
    username: "Governance Agent"
    icon_emoji: ":shield:"
    channel: "#aws-alerts"  # Optional: override default channel
```

## Remediation

### Auto-Remediation Threshold

```yaml
auto_remediation_threshold: "LOW"
```

Controls which policies can be auto-remediated without user confirmation:

- **LOW**: Only LOW severity policies auto-remediate
- **MEDIUM**: LOW and MEDIUM severity policies auto-remediate
- **HIGH**: LOW, MEDIUM, and HIGH severity policies auto-remediate
- **CRITICAL**: All policies auto-remediate (not recommended)

**Best Practice**: Start with LOW and gradually increase as confidence grows.

### Confirmation Timeout

```yaml
confirmation_timeout_behavior: "REJECT"
timeout_defaults:
  confirmation_default: 3600  # 1 hour
```

When a confirmation request times out:
- **REJECT**: Cancel the action (safest)
- **APPROVE**: Proceed with the action
- **ESCALATE**: Send to a higher-priority notification channel

### Dry-Run Mode

```yaml
dry_run: true
```

When enabled:
- Agent detects violations and generates prompts
- No actual remediation actions are executed
- Useful for testing policies before enabling auto-remediation

## Error Handling

### Retry Policy

```yaml
retry_policy:
  max_attempts: 3
  initial_delay: 1.0
  backoff_multiplier: 2.0
  max_delay: 30.0
  jitter: true
```

- **max_attempts**: Maximum number of retry attempts
- **initial_delay**: Delay before first retry (seconds)
- **backoff_multiplier**: Multiplier for exponential backoff
- **max_delay**: Maximum delay between retries (seconds)
- **jitter**: Add randomness to prevent thundering herd

**Retry delays**: 1s, 2s, 4s (with jitter)

### Rate Limiting

```yaml
rate_limiting:
  enabled: true
  requests_per_second: 10
  burst_capacity: 20
  respect_retry_after: true
```

- **requests_per_second**: Sustained request rate
- **burst_capacity**: Maximum burst size
- **respect_retry_after**: Honor AWS Retry-After headers

### State Persistence

```yaml
state_persistence:
  dynamodb_table: "governance-agent-state"
  persist_interval: 60
  enable_recovery: true
```

Ensures the agent can recover from restarts:
- Pending confirmations are preserved
- Task queue is maintained
- Execution state is recovered

## Performance Tuning

### Scheduler Configuration

```yaml
scheduler:
  max_concurrent_tasks: 10
  queue_size: 100
  enable_prioritization: true
```

### Caching

```yaml
performance:
  cache_inventory: true
  cache_ttl: 300
  max_parallel_resources: 50
```

- **cache_inventory**: Cache resource inventory in memory
- **cache_ttl**: Cache time-to-live (seconds)
- **max_parallel_resources**: Maximum resources to process concurrently

## Multi-Account Setup

### Configuration

```yaml
multi_account:
  enabled: true
  assume_role_name: "GovernanceAgentRole"
  external_id: "unique-external-id-12345"
  session_duration: 3600
```

### IAM Role Setup

In each target account, create a role with:

**Trust Policy:**
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::CENTRAL_ACCOUNT_ID:role/GovernanceAgentTaskRole"
      },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": {
          "sts:ExternalId": "unique-external-id-12345"
        }
      }
    }
  ]
}
```

**Permissions Policy:**
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ec2:Describe*",
        "s3:List*",
        "s3:GetBucketEncryption",
        "iam:List*",
        "iam:Get*",
        "rds:Describe*",
        "lambda:List*",
        "lambda:Get*"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ec2:CreateTags",
        "ec2:DeleteTags",
        "s3:PutEncryptionConfiguration",
        "rds:ModifyDBInstance"
      ],
      "Resource": "*"
    }
  ]
}
```

## Environment Variables

Override configuration values using environment variables:

| Variable | Description | Example |
|----------|-------------|---------|
| `AGENT_NAME` | Agent instance name | `governance-agent-prod` |
| `AWS_REGIONS` | Comma-separated regions | `us-east-1,us-west-2` |
| `AWS_ACCOUNTS` | Comma-separated account IDs | `123456789012,234567890123` |
| `POLICY_SOURCE` | Policy source location | `s3://bucket/policies/` |
| `DISCOVERY_INTERVAL` | Discovery interval (seconds) | `300` |
| `AUTO_REMEDIATION_THRESHOLD` | Auto-remediation threshold | `LOW` |
| `DRY_RUN` | Enable dry-run mode | `true` |
| `LOG_LEVEL` | Logging level | `INFO` |

Example:
```bash
export AGENT_NAME="governance-agent-prod"
export AWS_REGIONS="us-east-1,us-west-2"
export DRY_RUN="true"
python main.py
```

## Validation

Validate your configuration before deployment:

```bash
python main.py --validate-config --config config.yaml
```

This will:
- Check for required fields
- Validate policy syntax
- Test AWS connectivity
- Verify IAM permissions
- Check notification channel configuration

## Best Practices

1. **Start Small**: Begin with a few low-severity policies in dry-run mode
2. **Test Thoroughly**: Use a non-production environment for initial testing
3. **Monitor Closely**: Review audit logs regularly during initial deployment
4. **Gradual Rollout**: Increase auto-remediation threshold gradually
5. **Version Control**: Keep configuration and policies in version control
6. **Document Changes**: Maintain a changelog for policy updates
7. **Regular Reviews**: Periodically review and update policies
8. **Security**: Use Parameter Store or Secrets Manager for sensitive values
9. **Backup**: Keep backups of configuration and policies
10. **Alerting**: Configure appropriate notification channels for your team

## Troubleshooting

### Agent Won't Start

Check:
- Configuration file syntax (YAML format)
- Required fields are present
- AWS credentials are valid
- IAM permissions are sufficient

### Policies Not Loading

Check:
- Policy source location is accessible
- IAM permissions to read from S3/Parameter Store
- Policy files have valid YAML syntax
- Policy validation passes

### Notifications Not Sending

Check:
- Notification channel configuration
- SNS topic permissions
- Email address is verified (for SES)
- Slack webhook URL is valid

### Remediation Not Working

Check:
- IAM permissions for remediation actions
- Auto-remediation threshold configuration
- Policy `requires_confirmation` setting
- Dry-run mode is disabled

## Support

For additional help:
- Review the [README.md](../README.md)
- Check the [CloudFormation deployment guide](../cloudformation/README.md)
- Review example policies in the [policies/](../policies/) directory
