# Docker Deployment Guide

This guide covers building and running the AWS Governance Agent as a Docker container.

## Building the Image

### Basic Build

```bash
docker build -t aws-governance-agent:latest .
```

### Build with Specific Tag

```bash
docker build -t aws-governance-agent:v1.0.0 .
```

### Multi-Architecture Build (for ARM and x86)

```bash
docker buildx build --platform linux/amd64,linux/arm64 -t aws-governance-agent:latest .
```

## Running the Container

### Using Environment Variables

```bash
docker run -d \
  --name governance-agent \
  -e AWS_REGIONS=us-east-1,us-west-2 \
  -e AWS_ACCOUNTS=123456789012 \
  -e POLICY_SOURCE=s3://my-bucket/policies/ \
  -e AUDIT_DYNAMODB_TABLE=governance-agent-audit \
  -e AUDIT_S3_BUCKET=governance-agent-audit-archive \
  -e LOG_LEVEL=INFO \
  aws-governance-agent:latest
```

### Using Configuration File

```bash
docker run -d \
  --name governance-agent \
  -v $(pwd)/config.yaml:/app/config/config.yaml:ro \
  -e CONFIG_FILE=/app/config/config.yaml \
  aws-governance-agent:latest
```

### With AWS Credentials (Local Testing Only)

```bash
docker run -d \
  --name governance-agent \
  -e AWS_ACCESS_KEY_ID=your_access_key \
  -e AWS_SECRET_ACCESS_KEY=your_secret_key \
  -e AWS_REGIONS=us-east-1 \
  -e AWS_ACCOUNTS=123456789012 \
  -e POLICY_SOURCE=s3://my-bucket/policies/ \
  -e AUDIT_DYNAMODB_TABLE=governance-agent-audit \
  -e AUDIT_S3_BUCKET=governance-agent-audit-archive \
  aws-governance-agent:latest
```

**Note:** In production, use IAM roles instead of credentials.

## Using Docker Compose

### Start the Agent

```bash
# Create .env file with your configuration
cp .env.example .env
# Edit .env with your values

# Start the agent
docker-compose up -d
```

### View Logs

```bash
docker-compose logs -f governance-agent
```

### Stop the Agent

```bash
docker-compose down
```

### Local Testing with LocalStack

```bash
# Start with LocalStack for local AWS simulation
docker-compose --profile local-testing up -d

# The agent will connect to LocalStack at http://localstack:4566
```

## CloudWatch Logging

The container is configured to output logs in a CloudWatch-compatible format:

- **PYTHONUNBUFFERED=1**: Ensures logs are not buffered
- **JSON logging**: Structured logs for better parsing
- **Log levels**: Configurable via LOG_LEVEL environment variable

### Log Levels

- `DEBUG`: Detailed debugging information
- `INFO`: General informational messages (default)
- `WARNING`: Warning messages
- `ERROR`: Error messages
- `CRITICAL`: Critical errors

Set the log level:

```bash
docker run -e LOG_LEVEL=DEBUG aws-governance-agent:latest
```

## ECS Deployment

### Task Definition Example

```json
{
  "family": "governance-agent",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "512",
  "memory": "1024",
  "executionRoleArn": "arn:aws:iam::123456789012:role/ecsTaskExecutionRole",
  "taskRoleArn": "arn:aws:iam::123456789012:role/GovernanceAgentTaskRole",
  "containerDefinitions": [
    {
      "name": "governance-agent",
      "image": "123456789012.dkr.ecr.us-east-1.amazonaws.com/governance-agent:latest",
      "essential": true,
      "environment": [
        {
          "name": "AWS_REGIONS",
          "value": "us-east-1,us-west-2"
        },
        {
          "name": "AWS_ACCOUNTS",
          "value": "123456789012"
        },
        {
          "name": "POLICY_SOURCE",
          "value": "s3://governance-agent-config/policies/"
        },
        {
          "name": "AUDIT_DYNAMODB_TABLE",
          "value": "governance-agent-audit"
        },
        {
          "name": "AUDIT_S3_BUCKET",
          "value": "governance-agent-audit-archive"
        },
        {
          "name": "LOG_LEVEL",
          "value": "INFO"
        }
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/governance-agent",
          "awslogs-region": "us-east-1",
          "awslogs-stream-prefix": "ecs"
        }
      },
      "healthCheck": {
        "command": ["CMD-SHELL", "python -c 'import sys; sys.exit(0)'"],
        "interval": 30,
        "timeout": 10,
        "retries": 3,
        "startPeriod": 40
      }
    }
  ]
}
```

### Push to ECR

```bash
# Authenticate to ECR
aws ecr get-login-password --region us-east-1 | \
  docker login --username AWS --password-stdin 123456789012.dkr.ecr.us-east-1.amazonaws.com

# Tag the image
docker tag aws-governance-agent:latest \
  123456789012.dkr.ecr.us-east-1.amazonaws.com/governance-agent:latest

# Push to ECR
docker push 123456789012.dkr.ecr.us-east-1.amazonaws.com/governance-agent:latest
```

## Image Optimization

The Dockerfile uses multi-stage builds to minimize image size:

1. **Builder stage**: Installs build dependencies and compiles packages
2. **Runtime stage**: Only includes runtime dependencies and application code

### Image Size

- Base Python image: ~150 MB
- With dependencies: ~200-250 MB
- Final optimized image: ~200 MB

### Security Features

- **Non-root user**: Container runs as user `governance` (UID 1000)
- **Minimal base image**: Uses `python:3.11-slim` for smaller attack surface
- **No unnecessary packages**: Only runtime dependencies included
- **Read-only config**: Configuration files mounted as read-only

## Troubleshooting

### Container Won't Start

Check logs:
```bash
docker logs governance-agent
```

Common issues:
- Missing required environment variables
- Invalid configuration file
- AWS credentials not available

### Health Check Failing

The health check is basic and just verifies Python is working. If it fails:

```bash
# Check container status
docker inspect governance-agent

# Run health check manually
docker exec governance-agent python -c "import sys; sys.exit(0)"
```

### AWS Credentials Issues

In ECS/EKS, the container should use IAM roles:
- **ECS**: Task role automatically provides credentials
- **EKS**: Service account with IAM role

For local testing, you can mount AWS credentials:
```bash
docker run -v ~/.aws:/home/governance/.aws:ro aws-governance-agent:latest
```

### Memory Issues

If the container is killed due to OOM:

```bash
# Increase memory limit
docker run -m 1g aws-governance-agent:latest

# Or in docker-compose.yml, adjust:
deploy:
  resources:
    limits:
      memory: 1G
```

## Environment Variables Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `CONFIG_FILE` | No | - | Path to YAML configuration file |
| `AWS_REGIONS` | Yes* | - | Comma-separated list of AWS regions |
| `AWS_ACCOUNTS` | Yes* | - | Comma-separated list of AWS account IDs |
| `POLICY_SOURCE` | Yes* | - | S3 path or file path to policies |
| `AUDIT_DYNAMODB_TABLE` | Yes* | - | DynamoDB table for audit logs |
| `AUDIT_S3_BUCKET` | Yes* | - | S3 bucket for audit archive |
| `DISCOVERY_INTERVAL` | No | 300 | Resource discovery interval (seconds) |
| `LOG_LEVEL` | No | INFO | Logging level (DEBUG, INFO, WARNING, ERROR) |
| `AWS_REGION` | No | - | AWS region for SDK |
| `AWS_DEFAULT_REGION` | No | - | Default AWS region |

\* Required if `CONFIG_FILE` is not provided

## Best Practices

1. **Use IAM Roles**: Never hardcode AWS credentials in production
2. **Mount configs as read-only**: Use `:ro` flag when mounting configuration files
3. **Set resource limits**: Always define CPU and memory limits
4. **Use specific tags**: Avoid using `latest` tag in production
5. **Monitor logs**: Configure CloudWatch Logs for centralized logging
6. **Health checks**: Implement proper health checks for your deployment platform
7. **Secrets management**: Use AWS Secrets Manager or Parameter Store for sensitive data
8. **Network isolation**: Run in private subnets with VPC endpoints
9. **Regular updates**: Keep base image and dependencies updated
10. **Scan for vulnerabilities**: Use tools like `docker scan` or AWS ECR scanning
