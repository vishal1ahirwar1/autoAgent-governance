#!/bin/bash
set -e

# Docker entrypoint script for AWS Governance Agent
# This script handles initialization and logging configuration

echo "AWS Governance Agent - Container Starting"
echo "=========================================="

# Display environment information
echo "Python Version: $(python --version)"
echo "Working Directory: $(pwd)"
echo "User: $(whoami)"

# Configure CloudWatch logging format
# CloudWatch expects JSON logs for better parsing
export PYTHONUNBUFFERED=1

# Set default log level if not provided
if [ -z "$LOG_LEVEL" ]; then
    export LOG_LEVEL="INFO"
fi

echo "Log Level: $LOG_LEVEL"

# Validate required environment variables
REQUIRED_VARS=()

# Check if using environment variables for configuration
if [ -z "$CONFIG_FILE" ]; then
    echo "No CONFIG_FILE specified, checking for environment variable configuration..."
    
    # These are required if no config file is provided
    if [ -z "$AWS_REGIONS" ]; then
        REQUIRED_VARS+=("AWS_REGIONS")
    fi
    
    if [ -z "$AWS_ACCOUNTS" ]; then
        REQUIRED_VARS+=("AWS_ACCOUNTS")
    fi
    
    if [ -z "$POLICY_SOURCE" ]; then
        REQUIRED_VARS+=("POLICY_SOURCE")
    fi
    
    if [ -z "$AUDIT_DYNAMODB_TABLE" ]; then
        REQUIRED_VARS+=("AUDIT_DYNAMODB_TABLE")
    fi
    
    if [ -z "$AUDIT_S3_BUCKET" ]; then
        REQUIRED_VARS+=("AUDIT_S3_BUCKET")
    fi
    
    if [ ${#REQUIRED_VARS[@]} -gt 0 ]; then
        echo "ERROR: Missing required environment variables:"
        for var in "${REQUIRED_VARS[@]}"; do
            echo "  - $var"
        done
        echo ""
        echo "Either provide CONFIG_FILE or set all required environment variables."
        exit 1
    fi
    
    echo "Environment variable configuration detected:"
    echo "  AWS_REGIONS: $AWS_REGIONS"
    echo "  AWS_ACCOUNTS: $AWS_ACCOUNTS"
    echo "  POLICY_SOURCE: $POLICY_SOURCE"
    echo "  AUDIT_DYNAMODB_TABLE: $AUDIT_DYNAMODB_TABLE"
    echo "  AUDIT_S3_BUCKET: $AUDIT_S3_BUCKET"
else
    echo "Using configuration file: $CONFIG_FILE"
    
    # Verify config file exists
    if [ ! -f "$CONFIG_FILE" ]; then
        echo "ERROR: Configuration file not found: $CONFIG_FILE"
        exit 1
    fi
fi

# Display AWS configuration (if available)
if [ -n "$AWS_REGION" ]; then
    echo "AWS Region: $AWS_REGION"
fi

if [ -n "$AWS_DEFAULT_REGION" ]; then
    echo "AWS Default Region: $AWS_DEFAULT_REGION"
fi

# Check AWS credentials availability
if [ -n "$AWS_ACCESS_KEY_ID" ]; then
    echo "AWS credentials: Using access key"
elif [ -n "$AWS_CONTAINER_CREDENTIALS_RELATIVE_URI" ]; then
    echo "AWS credentials: Using ECS task role"
elif [ -n "$AWS_WEB_IDENTITY_TOKEN_FILE" ]; then
    echo "AWS credentials: Using web identity token (EKS)"
else
    echo "WARNING: No AWS credentials detected. Ensure IAM role is attached."
fi

echo "=========================================="
echo "Starting AWS Governance Agent..."
echo ""

# Execute the main command
# If CONFIG_FILE is set, pass it to the application
if [ -n "$CONFIG_FILE" ]; then
    exec "$@" --config "$CONFIG_FILE"
else
    exec "$@"
fi
