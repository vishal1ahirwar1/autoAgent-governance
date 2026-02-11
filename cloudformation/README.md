# AWS Governance Agent - CloudFormation Templates

This directory contains CloudFormation templates for deploying the AWS Governance Agent infrastructure.

## Architecture

The infrastructure is organized into modular CloudFormation stacks:

- **network.yaml**: VPC, subnets, security groups, and VPC endpoints
- **storage.yaml**: DynamoDB tables and S3 buckets
- **iam.yaml**: IAM roles and policies
- **monitoring.yaml**: CloudWatch logs, SNS topics, and alarms
- **compute.yaml**: ECS cluster and Fargate service
- **main.yaml**: Master template that orchestrates all nested stacks

## Prerequisites

1. AWS CLI installed and configured
2. An S3 bucket to store CloudFormation templates
3. Docker image for the governance agent (or use default Python image initially)
4. Email addresses for alerts and prompts (optional)

## Deployment Steps

### 1. Upload Templates to S3

First, create an S3 bucket and upload the templates:

```bash
# Create S3 bucket for templates
aws s3 mb s3://my-cfn-templates-bucket

# Upload templates
aws s3 cp network.yaml s3://my-cfn-templates-bucket/cloudformation/
aws s3 cp storage.yaml s3://my-cfn-templates-bucket/cloudformation/
aws s3 cp iam.yaml s3://my-cfn-templates-bucket/cloudformation/
aws s3 cp monitoring.yaml s3://my-cfn-templates-bucket/cloudformation/
aws s3 cp compute.yaml s3://my-cfn-templates-bucket/cloudformation/
aws s3 cp main.yaml s3://my-cfn-templates-bucket/cloudformation/
```

### 2. Deploy the Master Stack

Deploy using the AWS CLI:

```bash
aws cloudformation create-stack \
  --stack-name governance-agent \
  --template-url https://my-cfn-templates-bucket.s3.amazonaws.com/cloudformation/main.yaml \
  --parameters \
    ParameterKey=EnvironmentName,ParameterValue=governance-agent \
    ParameterKey=TemplatesBucketName,ParameterValue=my-cfn-templates-bucket \
    ParameterKey=TemplatesBucketPrefix,ParameterValue=cloudformation \
    ParameterKey=AlertEmailAddress,ParameterValue=admin@example.com \
    ParameterKey=PromptEmailAddress,ParameterValue=ops@example.com \
    ParameterKey=ContainerImage,ParameterValue=your-ecr-repo/governance-agent:latest \
  --capabilities CAPABILITY_NAMED_IAM \
  --region us-east-1
```

Or deploy using a parameters file:

```bash
aws cloudformation create-stack \
  --stack-name governance-agent \
  --template-url https://my-cfn-templates-bucket.s3.amazonaws.com/cloudformation/main.yaml \
  --parameters file://parameters.json \
  --capabilities CAPABILITY_NAMED_IAM \
  --region us-east-1
```

Example `parameters.json`:

```json
[
  {
    "ParameterKey": "EnvironmentName",
    "ParameterValue": "governance-agent"
  },
  {
    "ParameterKey": "TemplatesBucketName",
    "ParameterValue": "my-cfn-templates-bucket"
  },
  {
    "ParameterKey": "TemplatesBucketPrefix",
    "ParameterValue": "cloudformation"
  },
  {
    "ParameterKey": "AlertEmailAddress",
    "ParameterValue": "admin@example.com"
  },
  {
    "ParameterKey": "PromptEmailAddress",
    "ParameterValue": "ops@example.com"
  },
  {
    "ParameterKey": "ContainerImage",
    "ParameterValue": "123456789012.dkr.ecr.us-east-1.amazonaws.com/governance-agent:latest"
  },
  {
    "ParameterKey": "TaskCPU",
    "ParameterValue": "512"
  },
  {
    "ParameterKey": "TaskMemory",
    "ParameterValue": "1024"
  },
  {
    "ParameterKey": "DesiredCount",
    "ParameterValue": "1"
  }
]
```

### 3. Monitor Deployment

Check the stack creation progress:

```bash
aws cloudformation describe-stacks \
  --stack-name governance-agent \
  --query 'Stacks[0].StackStatus'

# Watch events
aws cloudformation describe-stack-events \
  --stack-name governance-agent \
  --max-items 10
```

### 4. Confirm SNS Subscriptions

If you provided email addresses, confirm the SNS subscription emails sent to those addresses.

### 5. Upload Configuration

After deployment, upload your governance policies and configuration:

```bash
# Get the config bucket name from stack outputs
CONFIG_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name governance-agent \
  --query 'Stacks[0].Outputs[?OutputKey==`ConfigBucketName`].OutputValue' \
  --output text)

# Upload configuration
aws s3 cp config.yaml s3://${CONFIG_BUCKET}/config.yaml
aws s3 cp policies/ s3://${CONFIG_BUCKET}/policies/ --recursive
```

## Individual Stack Deployment

You can also deploy stacks individually for testing or customization:

### Network Stack

```bash
aws cloudformation create-stack \
  --stack-name governance-agent-network \
  --template-body file://network.yaml \
  --parameters \
    ParameterKey=EnvironmentName,ParameterValue=governance-agent
```

### Storage Stack

```bash
aws cloudformation create-stack \
  --stack-name governance-agent-storage \
  --template-body file://storage.yaml \
  --parameters \
    ParameterKey=EnvironmentName,ParameterValue=governance-agent
```

### IAM Stack

```bash
aws cloudformation create-stack \
  --stack-name governance-agent-iam \
  --template-body file://iam.yaml \
  --parameters \
    ParameterKey=EnvironmentName,ParameterValue=governance-agent \
    ParameterKey=StateTableArn,ParameterValue=<state-table-arn> \
    ParameterKey=AuditTableArn,ParameterValue=<audit-table-arn> \
    ParameterKey=ConfigBucketArn,ParameterValue=<config-bucket-arn> \
    ParameterKey=AuditArchiveBucketArn,ParameterValue=<audit-archive-bucket-arn> \
  --capabilities CAPABILITY_NAMED_IAM
```

## Multi-Account Setup

For multi-account governance, create cross-account roles in target accounts:

### 1. Create Role in Target Account

```yaml
# target-account-role.yaml
AWSTemplateFormatVersion: '2010-09-09'
Description: 'Cross-account role for AWS Governance Agent'

Parameters:
  CentralAccountId:
    Type: String
    Description: AWS account ID where governance agent runs

Resources:
  GovernanceRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: GovernanceAgentRole
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              AWS: !Sub arn:aws:iam::${CentralAccountId}:root
            Action: sts:AssumeRole
      ManagedPolicyArns:
        - arn:aws:iam::aws:policy/ReadOnlyAccess
      Policies:
        - PolicyName: GovernanceActions
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action:
                  - ec2:CreateTags
                  - ec2:DeleteTags
                  - ec2:StopInstances
                  - s3:PutBucketTagging
                  - s3:PutBucketEncryption
                  - iam:TagUser
                  - iam:TagRole
                Resource: '*'

Outputs:
  RoleArn:
    Value: !GetAtt GovernanceRole.Arn
```

Deploy in each target account:

```bash
aws cloudformation create-stack \
  --stack-name governance-agent-cross-account-role \
  --template-body file://target-account-role.yaml \
  --parameters ParameterKey=CentralAccountId,ParameterValue=123456789012 \
  --capabilities CAPABILITY_NAMED_IAM \
  --profile target-account
```

### 2. Update Main Stack with Cross-Account Roles

```bash
aws cloudformation update-stack \
  --stack-name governance-agent \
  --use-previous-template \
  --parameters \
    ParameterKey=CrossAccountRoleArns,ParameterValue="arn:aws:iam::111111111111:role/GovernanceAgentRole,arn:aws:iam::222222222222:role/GovernanceAgentRole" \
  --capabilities CAPABILITY_NAMED_IAM
```

## Updating the Stack

To update the stack with new parameters or template changes:

```bash
# Update templates in S3
aws s3 cp compute.yaml s3://my-cfn-templates-bucket/cloudformation/

# Update stack
aws cloudformation update-stack \
  --stack-name governance-agent \
  --template-url https://my-cfn-templates-bucket.s3.amazonaws.com/cloudformation/main.yaml \
  --parameters file://parameters.json \
  --capabilities CAPABILITY_NAMED_IAM
```

## Deleting the Stack

To delete all resources:

```bash
# Empty S3 buckets first (CloudFormation can't delete non-empty buckets)
CONFIG_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name governance-agent \
  --query 'Stacks[0].Outputs[?OutputKey==`ConfigBucketName`].OutputValue' \
  --output text)

AUDIT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name governance-agent \
  --query 'Stacks[0].Outputs[?OutputKey==`AuditArchiveBucketName`].OutputValue' \
  --output text)

aws s3 rm s3://${CONFIG_BUCKET} --recursive
aws s3 rm s3://${AUDIT_BUCKET} --recursive

# Delete stack
aws cloudformation delete-stack --stack-name governance-agent

# Wait for deletion
aws cloudformation wait stack-delete-complete --stack-name governance-agent
```

## Troubleshooting

### Stack Creation Failed

Check the stack events for error messages:

```bash
aws cloudformation describe-stack-events \
  --stack-name governance-agent \
  --query 'StackEvents[?ResourceStatus==`CREATE_FAILED`]'
```

### ECS Tasks Not Starting

Check ECS service events:

```bash
aws ecs describe-services \
  --cluster governance-agent-cluster \
  --services governance-agent-service \
  --query 'services[0].events[0:5]'
```

Check CloudWatch logs:

```bash
aws logs tail /aws/governance-agent/governance-agent/application --follow
```

### Permission Errors

Verify IAM roles have correct permissions:

```bash
aws iam get-role --role-name governance-agent-ecs-task-role
aws iam list-attached-role-policies --role-name governance-agent-ecs-task-role
```

## Cost Estimation

Approximate monthly costs (us-east-1 region):

- **ECS Fargate** (1 task, 0.5 vCPU, 1GB RAM): ~$15/month
- **DynamoDB** (on-demand, light usage): ~$5/month
- **S3** (config + audit storage): ~$5/month
- **CloudWatch Logs** (30-day retention): ~$5/month
- **NAT Gateways** (2 AZs): ~$65/month
- **VPC Endpoints** (interface endpoints): ~$15/month

**Total estimated cost**: ~$110/month

To reduce costs:
- Use a single NAT Gateway instead of two (reduces HA)
- Reduce log retention periods
- Use fewer VPC endpoints (rely on NAT Gateway for some services)
- Scale down ECS task size if workload permits

## Additional Resources

- [AWS CloudFormation Documentation](https://docs.aws.amazon.com/cloudformation/)
- [ECS Fargate Documentation](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/AWS_Fargate.html)
- [VPC Endpoints Documentation](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints.html)
