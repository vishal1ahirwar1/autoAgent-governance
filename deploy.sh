#!/bin/bash

# ============================================================================
# AWS Governance Agent - Deployment Script
# ============================================================================
# This script deploys the AWS Governance Agent infrastructure using
# CloudFormation templates. It handles template upload, stack creation,
# validation, and configuration upload.
#
# Requirements: Infrastructure
# Task: 16.1 Create deployment script
# ============================================================================

set -e  # Exit on error
set -u  # Exit on undefined variable

# ============================================================================
# Configuration
# ============================================================================

# Script version
VERSION="1.0.0"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Default values
STACK_NAME="${STACK_NAME:-governance-agent}"
REGION="${AWS_REGION:-us-east-1}"
TEMPLATES_BUCKET=""
ENVIRONMENT_NAME="${ENVIRONMENT_NAME:-governance-agent}"
CONFIG_FILE="${CONFIG_FILE:-config.yaml}"
POLICIES_DIR="${POLICIES_DIR:-policies}"
DRY_RUN="${DRY_RUN:-false}"
SKIP_UPLOAD="${SKIP_UPLOAD:-false}"
PARAMETERS_FILE=""

# ============================================================================
# Helper Functions
# ============================================================================

# Print colored output
print_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Print usage information
usage() {
    cat << EOF
AWS Governance Agent Deployment Script v${VERSION}

Usage: $0 [OPTIONS]

Required Options:
  -b, --bucket BUCKET          S3 bucket name for CloudFormation templates

Optional Options:
  -s, --stack-name NAME        CloudFormation stack name (default: governance-agent)
  -r, --region REGION          AWS region (default: us-east-1)
  -e, --environment NAME       Environment name prefix (default: governance-agent)
  -c, --config FILE            Configuration file path (default: config.yaml)
  -p, --policies DIR           Policies directory path (default: policies)
  -f, --parameters FILE        CloudFormation parameters file (JSON)
  --dry-run                    Validate templates without deploying
  --skip-upload                Skip template upload (use existing templates)
  -h, --help                   Show this help message

Environment Variables:
  STACK_NAME                   Override stack name
  AWS_REGION                   Override AWS region
  ENVIRONMENT_NAME             Override environment name
  CONFIG_FILE                  Override config file path
  POLICIES_DIR                 Override policies directory path
  DRY_RUN                      Set to 'true' for dry run
  SKIP_UPLOAD                  Set to 'true' to skip template upload

Examples:
  # Basic deployment
  $0 --bucket my-cfn-templates

  # Deployment with custom parameters
  $0 --bucket my-cfn-templates --stack-name prod-governance --region us-west-2

  # Dry run to validate templates
  $0 --bucket my-cfn-templates --dry-run

  # Deploy with parameters file
  $0 --bucket my-cfn-templates --parameters parameters.json

EOF
    exit 1
}

# Check if required commands are available
check_prerequisites() {
    print_info "Checking prerequisites..."
    
    local missing_commands=()
    
    if ! command -v aws &> /dev/null; then
        missing_commands+=("aws")
    fi
    
    if ! command -v jq &> /dev/null; then
        print_warning "jq not found - JSON parsing will be limited"
    fi
    
    if [ ${#missing_commands[@]} -gt 0 ]; then
        print_error "Missing required commands: ${missing_commands[*]}"
        print_error "Please install missing commands and try again"
        exit 1
    fi
    
    # Check AWS credentials
    if ! aws sts get-caller-identity --region "$REGION" &> /dev/null; then
        print_error "AWS credentials not configured or invalid"
        print_error "Please configure AWS CLI credentials and try again"
        exit 1
    fi
    
    print_success "Prerequisites check passed"
}

# Validate CloudFormation templates
validate_templates() {
    print_info "Validating CloudFormation templates..."
    
    local templates=(
        "cloudformation/network.yaml"
        "cloudformation/storage.yaml"
        "cloudformation/iam.yaml"
        "cloudformation/monitoring.yaml"
        "cloudformation/compute.yaml"
        "cloudformation/main.yaml"
    )
    
    local validation_failed=false
    
    for template in "${templates[@]}"; do
        if [ ! -f "$template" ]; then
            print_error "Template not found: $template"
            validation_failed=true
            continue
        fi
        
        print_info "Validating $template..."
        if aws cloudformation validate-template \
            --template-body "file://$template" \
            --region "$REGION" &> /dev/null; then
            print_success "✓ $template is valid"
        else
            print_error "✗ $template validation failed"
            validation_failed=true
        fi
    done
    
    if [ "$validation_failed" = true ]; then
        print_error "Template validation failed"
        exit 1
    fi
    
    print_success "All templates validated successfully"
}

# Upload templates to S3
upload_templates() {
    if [ "$SKIP_UPLOAD" = "true" ]; then
        print_info "Skipping template upload (--skip-upload specified)"
        return 0
    fi
    
    print_info "Uploading CloudFormation templates to S3..."
    
    # Check if bucket exists
    if ! aws s3 ls "s3://${TEMPLATES_BUCKET}" --region "$REGION" &> /dev/null; then
        print_warning "S3 bucket ${TEMPLATES_BUCKET} not found"
        print_info "Creating S3 bucket..."
        
        if [ "$REGION" = "us-east-1" ]; then
            aws s3 mb "s3://${TEMPLATES_BUCKET}" --region "$REGION"
        else
            aws s3 mb "s3://${TEMPLATES_BUCKET}" \
                --region "$REGION" \
                --create-bucket-configuration LocationConstraint="$REGION"
        fi
        
        print_success "S3 bucket created"
    fi
    
    # Upload templates
    local templates=(
        "cloudformation/network.yaml"
        "cloudformation/storage.yaml"
        "cloudformation/iam.yaml"
        "cloudformation/monitoring.yaml"
        "cloudformation/compute.yaml"
        "cloudformation/main.yaml"
    )
    
    for template in "${templates[@]}"; do
        local filename=$(basename "$template")
        print_info "Uploading $filename..."
        
        aws s3 cp "$template" \
            "s3://${TEMPLATES_BUCKET}/cloudformation/$filename" \
            --region "$REGION"
        
        print_success "✓ Uploaded $filename"
    done
    
    print_success "All templates uploaded successfully"
}

# Build CloudFormation parameters
build_parameters() {
    local params=""
    
    if [ -n "$PARAMETERS_FILE" ]; then
        # Use parameters file if provided
        if [ ! -f "$PARAMETERS_FILE" ]; then
            print_error "Parameters file not found: $PARAMETERS_FILE"
            exit 1
        fi
        params="file://$PARAMETERS_FILE"
    else
        # Build parameters from command line arguments
        params="ParameterKey=EnvironmentName,ParameterValue=${ENVIRONMENT_NAME}"
        params="${params} ParameterKey=TemplatesBucketName,ParameterValue=${TEMPLATES_BUCKET}"
        params="${params} ParameterKey=TemplatesBucketPrefix,ParameterValue=cloudformation"
    fi
    
    echo "$params"
}

# Check if stack exists
stack_exists() {
    aws cloudformation describe-stacks \
        --stack-name "$STACK_NAME" \
        --region "$REGION" &> /dev/null
}

# Wait for stack operation to complete
wait_for_stack() {
    local operation=$1
    local wait_command=""
    
    case $operation in
        create)
            wait_command="stack-create-complete"
            ;;
        update)
            wait_command="stack-update-complete"
            ;;
        delete)
            wait_command="stack-delete-complete"
            ;;
        *)
            print_error "Unknown operation: $operation"
            return 1
            ;;
    esac
    
    print_info "Waiting for stack $operation to complete..."
    print_info "This may take several minutes..."
    
    if aws cloudformation wait "$wait_command" \
        --stack-name "$STACK_NAME" \
        --region "$REGION"; then
        print_success "Stack $operation completed successfully"
        return 0
    else
        print_error "Stack $operation failed"
        print_error "Check CloudFormation console for details"
        return 1
    fi
}

# Deploy CloudFormation stack
deploy_stack() {
    print_info "Deploying CloudFormation stack: $STACK_NAME"
    
    local template_url="https://${TEMPLATES_BUCKET}.s3.${REGION}.amazonaws.com/cloudformation/main.yaml"
    local parameters=$(build_parameters)
    
    if stack_exists; then
        print_info "Stack exists - performing update"
        
        if [ "$DRY_RUN" = "true" ]; then
            print_info "[DRY RUN] Would update stack with:"
            print_info "  Template: $template_url"
            print_info "  Parameters: $parameters"
            return 0
        fi
        
        # Create change set for update
        local changeset_name="${STACK_NAME}-update-$(date +%s)"
        
        print_info "Creating change set: $changeset_name"
        
        if [ -n "$PARAMETERS_FILE" ]; then
            aws cloudformation create-change-set \
                --stack-name "$STACK_NAME" \
                --change-set-name "$changeset_name" \
                --template-url "$template_url" \
                --parameters "file://$PARAMETERS_FILE" \
                --capabilities CAPABILITY_NAMED_IAM \
                --region "$REGION"
        else
            aws cloudformation create-change-set \
                --stack-name "$STACK_NAME" \
                --change-set-name "$changeset_name" \
                --template-url "$template_url" \
                --parameters $parameters \
                --capabilities CAPABILITY_NAMED_IAM \
                --region "$REGION"
        fi
        
        # Wait for change set creation
        print_info "Waiting for change set creation..."
        aws cloudformation wait change-set-create-complete \
            --stack-name "$STACK_NAME" \
            --change-set-name "$changeset_name" \
            --region "$REGION" || true
        
        # Describe changes
        print_info "Change set details:"
        aws cloudformation describe-change-set \
            --stack-name "$STACK_NAME" \
            --change-set-name "$changeset_name" \
            --region "$REGION" \
            --query 'Changes[].{Action:ResourceChange.Action,Resource:ResourceChange.LogicalResourceId,Type:ResourceChange.ResourceType}' \
            --output table
        
        # Execute change set
        print_info "Executing change set..."
        aws cloudformation execute-change-set \
            --stack-name "$STACK_NAME" \
            --change-set-name "$changeset_name" \
            --region "$REGION"
        
        wait_for_stack "update"
    else
        print_info "Stack does not exist - performing create"
        
        if [ "$DRY_RUN" = "true" ]; then
            print_info "[DRY RUN] Would create stack with:"
            print_info "  Template: $template_url"
            print_info "  Parameters: $parameters"
            return 0
        fi
        
        if [ -n "$PARAMETERS_FILE" ]; then
            aws cloudformation create-stack \
                --stack-name "$STACK_NAME" \
                --template-url "$template_url" \
                --parameters "file://$PARAMETERS_FILE" \
                --capabilities CAPABILITY_NAMED_IAM \
                --region "$REGION" \
                --tags Key=ManagedBy,Value=governance-agent-deploy-script
        else
            aws cloudformation create-stack \
                --stack-name "$STACK_NAME" \
                --template-url "$template_url" \
                --parameters $parameters \
                --capabilities CAPABILITY_NAMED_IAM \
                --region "$REGION" \
                --tags Key=ManagedBy,Value=governance-agent-deploy-script
        fi
        
        wait_for_stack "create"
    fi
}

# Upload configuration and policies
upload_configuration() {
    if [ "$DRY_RUN" = "true" ]; then
        print_info "[DRY RUN] Would upload configuration and policies"
        return 0
    fi
    
    print_info "Uploading configuration and policies..."
    
    # Get config bucket name from stack outputs
    local config_bucket
    config_bucket=$(aws cloudformation describe-stacks \
        --stack-name "$STACK_NAME" \
        --region "$REGION" \
        --query 'Stacks[0].Outputs[?OutputKey==`ConfigBucketName`].OutputValue' \
        --output text)
    
    if [ -z "$config_bucket" ]; then
        print_error "Could not retrieve config bucket name from stack outputs"
        return 1
    fi
    
    print_info "Config bucket: $config_bucket"
    
    # Upload configuration file
    if [ -f "$CONFIG_FILE" ]; then
        print_info "Uploading configuration file: $CONFIG_FILE"
        aws s3 cp "$CONFIG_FILE" \
            "s3://${config_bucket}/config.yaml" \
            --region "$REGION"
        print_success "✓ Configuration uploaded"
    else
        print_warning "Configuration file not found: $CONFIG_FILE"
        print_warning "Skipping configuration upload"
    fi
    
    # Upload policies
    if [ -d "$POLICIES_DIR" ]; then
        print_info "Uploading policies from: $POLICIES_DIR"
        aws s3 cp "$POLICIES_DIR" \
            "s3://${config_bucket}/policies/" \
            --recursive \
            --region "$REGION" \
            --exclude "*.md"
        print_success "✓ Policies uploaded"
    else
        print_warning "Policies directory not found: $POLICIES_DIR"
        print_warning "Skipping policies upload"
    fi
    
    print_success "Configuration and policies uploaded successfully"
}

# Display stack outputs
display_outputs() {
    if [ "$DRY_RUN" = "true" ]; then
        return 0
    fi
    
    print_info "Stack outputs:"
    
    aws cloudformation describe-stacks \
        --stack-name "$STACK_NAME" \
        --region "$REGION" \
        --query 'Stacks[0].Outputs[].[OutputKey,OutputValue,Description]' \
        --output table
}

# Display next steps
display_next_steps() {
    if [ "$DRY_RUN" = "true" ]; then
        print_success "Dry run completed successfully"
        print_info "Run without --dry-run to deploy the stack"
        return 0
    fi
    
    print_success "Deployment completed successfully!"
    echo ""
    print_info "Next steps:"
    echo "  1. Confirm SNS subscription emails (if email addresses were provided)"
    echo "  2. Verify ECS tasks are running:"
    echo "     aws ecs list-tasks --cluster ${ENVIRONMENT_NAME}-cluster --region ${REGION}"
    echo "  3. Check CloudWatch logs:"
    echo "     aws logs tail /aws/governance-agent/${ENVIRONMENT_NAME}/application --follow --region ${REGION}"
    echo "  4. Review CloudWatch dashboard (URL in stack outputs above)"
    echo ""
    print_info "To update the stack, run this script again with the same parameters"
    print_info "To delete the stack, run: aws cloudformation delete-stack --stack-name ${STACK_NAME} --region ${REGION}"
}

# ============================================================================
# Main Script
# ============================================================================

main() {
    # Parse command line arguments
    while [[ $# -gt 0 ]]; do
        case $1 in
            -b|--bucket)
                TEMPLATES_BUCKET="$2"
                shift 2
                ;;
            -s|--stack-name)
                STACK_NAME="$2"
                shift 2
                ;;
            -r|--region)
                REGION="$2"
                shift 2
                ;;
            -e|--environment)
                ENVIRONMENT_NAME="$2"
                shift 2
                ;;
            -c|--config)
                CONFIG_FILE="$2"
                shift 2
                ;;
            -p|--policies)
                POLICIES_DIR="$2"
                shift 2
                ;;
            -f|--parameters)
                PARAMETERS_FILE="$2"
                shift 2
                ;;
            --dry-run)
                DRY_RUN="true"
                shift
                ;;
            --skip-upload)
                SKIP_UPLOAD="true"
                shift
                ;;
            -h|--help)
                usage
                ;;
            *)
                print_error "Unknown option: $1"
                usage
                ;;
        esac
    done
    
    # Validate required parameters
    if [ -z "$TEMPLATES_BUCKET" ]; then
        print_error "S3 bucket name is required"
        usage
    fi
    
    # Print deployment information
    echo ""
    print_info "AWS Governance Agent Deployment Script v${VERSION}"
    print_info "=============================================="
    print_info "Stack Name:       $STACK_NAME"
    print_info "Region:           $REGION"
    print_info "Environment:      $ENVIRONMENT_NAME"
    print_info "Templates Bucket: $TEMPLATES_BUCKET"
    print_info "Config File:      $CONFIG_FILE"
    print_info "Policies Dir:     $POLICIES_DIR"
    print_info "Dry Run:          $DRY_RUN"
    echo ""
    
    # Execute deployment steps
    check_prerequisites
    validate_templates
    upload_templates
    deploy_stack
    
    if [ "$DRY_RUN" = "false" ]; then
        upload_configuration
        display_outputs
    fi
    
    display_next_steps
}

# Run main function
main "$@"
