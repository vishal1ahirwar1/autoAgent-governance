# AWS Governance Agent - Policy Examples

This directory contains example policy configurations for the AWS Governance Agent.

## Policy Structure

Each policy is defined in YAML format with the following structure:

```yaml
policy_id: "unique-policy-identifier"
name: "Human-readable policy name"
description: "Description of what the policy enforces"
policy_type: "tagging|security|cost|compliance"
resource_types:
  - "resource:type"
conditions:
  - field: "field.path"
    operator: "eq|ne|lt|le|gt|ge|contains|not_contains|exists|not_exists|in|not_in"
    value: "expected_value"
remediation:
  auto_remediate: true|false
  action_type: "add_tag|remove_tag|stop_resource|delete_resource|modify_configuration|enable_encryption|apply_security_group"
  parameters:
    key: value
requires_confirmation: true|false
severity: "LOW|MEDIUM|HIGH|CRITICAL"
```

## Policy Types

- **tagging**: Enforce tagging standards across resources
- **security**: Enforce security best practices (encryption, access controls, etc.)
- **cost**: Optimize costs by identifying and remediating wasteful resources
- **compliance**: Ensure resources meet regulatory and organizational compliance requirements

## Severity Levels

- **LOW**: Minor issues, can be auto-remediated without confirmation
- **MEDIUM**: Moderate issues, may require confirmation depending on configuration
- **HIGH**: Significant issues, typically require confirmation
- **CRITICAL**: Critical security or compliance issues, always require immediate attention

## Condition Operators

- **eq**: Equal to
- **ne**: Not equal to
- **lt**: Less than
- **le**: Less than or equal to
- **gt**: Greater than
- **ge**: Greater than or equal to
- **contains**: String/list contains value
- **not_contains**: String/list does not contain value
- **exists**: Field exists and is not null
- **not_exists**: Field does not exist or is null
- **in**: Value is in list
- **not_in**: Value is not in list

## Field Paths

Fields can be accessed using dot notation:
- `tags.Environment` - Access the Environment tag
- `state` - Access the resource state
- `region` - Access the resource region
- `account_id` - Access the account ID

## Remediation Actions

- **add_tag**: Add or update tags on a resource
- **remove_tag**: Remove tags from a resource
- **stop_resource**: Stop a running resource (EC2, RDS, etc.)
- **delete_resource**: Delete a resource
- **modify_configuration**: Modify resource configuration
- **enable_encryption**: Enable encryption on a resource
- **apply_security_group**: Apply security group to a resource

## Example Policies

This directory includes the following example policies:

1. **tagging-required.yaml** - Enforce required tags on all resources
2. **ec2-untagged-instances.yaml** - Identify and tag untagged EC2 instances
3. **s3-encryption.yaml** - Ensure S3 buckets have encryption enabled
4. **ec2-unused-volumes.yaml** - Identify and delete unused EBS volumes
5. **iam-unused-roles.yaml** - Identify unused IAM roles
6. **rds-public-access.yaml** - Prevent RDS instances from being publicly accessible
7. **security-group-open-ssh.yaml** - Identify security groups with open SSH access
8. **cost-optimization-stopped-instances.yaml** - Clean up stopped EC2 instances

## Usage

1. Copy the example policies to your policy source location (S3, local directory, or Parameter Store)
2. Customize the policies to match your organization's requirements
3. Update the `policy_source` in your agent configuration to point to your policies
4. The agent will automatically load and apply the policies

## Testing Policies

Before enabling auto-remediation, test your policies in dry-run mode:

1. Set `dry_run: true` in your agent configuration
2. Run the agent and review the audit logs
3. Verify that the policies detect violations correctly
4. Once confident, disable dry-run mode and enable auto-remediation as needed

## Best Practices

- Start with low-severity policies and gradually increase enforcement
- Use `requires_confirmation: true` for destructive actions
- Test policies in a non-production environment first
- Monitor audit logs regularly to ensure policies are working as expected
- Keep policies version-controlled and document changes
- Use descriptive policy names and descriptions
- Group related policies by type (tagging, security, cost, compliance)
