# Implementation Plan: AWS Governance Agent

## Overview

This implementation plan breaks down the AWS Governance Agent into discrete coding tasks. The approach follows an incremental build strategy: starting with core data models and interfaces, then implementing each major component, adding property-based tests alongside implementation, and finally wiring everything together with CloudFormation infrastructure.

The implementation uses Python with boto3 for AWS SDK interactions, Hypothesis for property-based testing, and pytest for the testing framework.

## Tasks

- [x] 1. Set up project structure and core data models
  - Create Python package structure with proper module organization
  - Define core data models (AWSResource, Policy, Prompt, ConfirmationRequest, etc.)
  - Implement data model validation and serialization methods
  - Set up pytest and Hypothesis testing framework
  - Create requirements.txt with dependencies (boto3, hypothesis, pytest, pydantic)
  - _Requirements: 1.1, 2.1, 3.1, 4.1, 5.1, 6.1, 7.1, 8.1_

- [ ]* 1.1 Write property tests for data models
  - **Property 10: Resource Inventory Consistency**
  - **Validates: Requirements 5.3, 5.4**

- [ ] 2. Implement Configuration Manager
  - [ ] 2.1 Create ConfigurationManager class with multi-source loading
    - Implement loading from environment variables, S3, and Parameter Store
    - Add configuration validation logic
    - Implement configuration schema using Pydantic
    - _Requirements: 8.1, 8.4_
  
  - [ ]* 2.2 Write property test for configuration validation
    - **Property 19: Configuration Validation on Startup**
    - **Validates: Requirements 8.4**
  
  - [ ] 2.3 Implement configuration reload and watch functionality
    - Add S3 event-based configuration reloading
    - Implement callback mechanism for configuration changes
    - _Requirements: 4.2_

- [ ] 3. Implement Resource Discovery Engine
  - [ ] 3.1 Create ResourceDiscoveryEngine class
    - Implement AWS SDK integration for resource discovery
    - Add support for multiple resource types (EC2, S3, IAM, RDS, Lambda)
    - Implement multi-region and multi-account discovery
    - Create in-memory resource inventory with caching
    - _Requirements: 5.1, 5.3_
  
  - [ ]* 3.2 Write property test for resource filtering
    - **Property 11: Resource Filtering Correctness**
    - **Validates: Requirements 5.5**
  
  - [x] 3.3 Implement resource state tracking and updates
    - Add methods to update and remove resources from inventory
    - Implement change detection for resource modifications
    - _Requirements: 5.3, 5.4_

- [x] 4. Implement Policy Evaluation Engine
  - [x] 4.1 Create Policy data model and validation
    - Define Policy class with all policy types (tagging, security, cost, compliance)
    - Implement policy syntax validation
    - Add policy condition evaluation logic
    - _Requirements: 4.1, 4.3, 4.5_
  
  - [ ]* 4.2 Write property test for policy validation
    - **Property 9: Policy Validation and Error Handling**
    - **Validates: Requirements 4.3, 4.4**
  
  - [x] 4.3 Create PolicyEvaluationEngine class
    - Implement resource evaluation against policies
    - Add compliance checking logic
    - Generate EvaluationResult objects with violations and recommended actions
    - _Requirements: 3.2_
  
  - [ ]* 4.4 Write property test for remediation path routing
    - **Property 8: Remediation Path Routing**
    - **Validates: Requirements 3.2, 3.3, 3.4**

- [x] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement Prompt and Confirmation Manager
  - [x] 6.1 Create Prompt and ConfirmationRequest data models
    - Define Prompt class with all required fields
    - Define ConfirmationRequest class extending Prompt
    - Implement unique ID generation for prompts
    - _Requirements: 1.3, 2.1_
  
  - [ ]* 6.2 Write property test for prompt identifier uniqueness
    - **Property 2: Prompt Identifier Uniqueness**
    - **Validates: Requirements 1.3**
  
  - [x] 6.3 Create PromptManager class
    - Implement prompt creation with context and options
    - Add confirmation request generation
    - Implement prompt prioritization logic
    - Add timeout handling with configurable default behaviors
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 2.2, 2.5_
  
  - [ ]* 6.4 Write property tests for prompt and confirmation structure
    - **Property 1: Prompt Structure Completeness**
    - **Property 4: Confirmation Request Structure**
    - **Validates: Requirements 1.1, 1.2, 1.5, 2.1, 2.2**
  
  - [ ]* 6.5 Write property test for prompt prioritization
    - **Property 3: Prompt Prioritization Order**
    - **Validates: Requirements 1.4**
  
  - [x] 6.6 Implement user response handling
    - Add response validation logic
    - Implement approval and rejection workflows
    - Add timeout behavior with default actions
    - _Requirements: 2.3, 2.4, 2.5_
  
  - [ ]* 6.7 Write property tests for confirmation workflows
    - **Property 5: Confirmation Approval Workflow**
    - **Property 6: Confirmation Rejection Workflow**
    - **Property 7: Confirmation Timeout Behavior**
    - **Validates: Requirements 2.3, 2.4, 2.5**

- [x] 7. Implement notification delivery system
  - [x] 7.1 Create NotificationChannel abstraction
    - Define NotificationChannel interface
    - Implement SNS notification channel
    - Implement email notification channel (via SES)
    - Add Slack notification channel (optional)
    - _Requirements: 8.2_
  
  - [ ]* 7.2 Write property test for notification routing
    - **Property 17: Notification Channel Routing**
    - **Validates: Requirements 8.2**
  
  - [x] 7.3 Integrate notifications with PromptManager
    - Wire notification channels to prompt and confirmation generation
    - Implement severity-based channel filtering
    - _Requirements: 8.2_

- [x] 8. Implement Action Executor
  - [x] 8.1 Create RemediationAction data model
    - Define RemediationAction class with all action types
    - Add action validation logic
    - _Requirements: 3.3, 3.4_
  
  - [x] 8.2 Create ActionExecutor class
    - Implement AWS SDK integration for remediation actions
    - Add support for all action types (tag, delete, modify, stop, encrypt)
    - Implement action validation before execution
    - Add idempotency checks to prevent duplicate executions
    - _Requirements: 3.3_
  
  - [x] 8.3 Implement retry logic with exponential backoff
    - Add retry decorator for AWS API calls
    - Implement exponential backoff algorithm
    - Add maximum retry limit (3 attempts)
    - _Requirements: 7.1_
  
  - [ ]* 8.4 Write property test for API retry behavior
    - **Property 14: API Retry with Exponential Backoff**
    - **Validates: Requirements 7.1**
  
  - [x] 8.5 Implement rate limit handling
    - Add request queuing for rate-limited APIs
    - Implement token bucket algorithm
    - Respect Retry-After headers from AWS
    - _Requirements: 7.2_
  
  - [ ]* 8.6 Write property test for rate limit respect
    - **Property 15: Rate Limit Respect**
    - **Validates: Requirements 7.2**
  
  - [x] 8.7 Implement error handling and user notification
    - Add error logging for all failure scenarios
    - Implement user notification for unrecoverable errors
    - Add credential refresh logic
    - _Requirements: 7.3, 7.4_
  
  - [ ]* 8.8 Write property test for error handling
    - **Property 16: Unrecoverable Error Handling**
    - **Validates: Requirements 7.3, 7.4**

- [ ] 9. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. Implement Audit Logger
  - [x] 10.1 Create AuditEntry data model
    - Define AuditEntry class with all required fields
    - Add serialization for DynamoDB and S3
    - _Requirements: 6.1, 6.2_
  
  - [x] 10.2 Create AuditLogger class
    - Implement logging methods for all event types
    - Add DynamoDB persistence for recent audit entries
    - Add S3 archival for long-term storage
    - Implement batch writing for performance
    - _Requirements: 6.1, 6.2, 6.3_
  
  - [ ]* 10.3 Write property test for comprehensive audit logging
    - **Property 12: Comprehensive Audit Logging**
    - **Validates: Requirements 6.1, 6.2**
  
  - [x] 10.4 Implement compliance report generation
    - Create ComplianceReport data model
    - Add report generation logic with metrics calculation
    - Implement report formatting and export
    - _Requirements: 6.4, 6.5_
  
  - [ ]* 10.5 Write property test for compliance report completeness
    - **Property 13: Compliance Report Completeness**
    - **Validates: Requirements 6.4, 6.5**

- [x] 11. Implement Task Scheduler
  - [x] 11.1 Create TaskScheduler class
    - Implement periodic task scheduling
    - Add event-driven task scheduling (EventBridge integration)
    - Create task queue with priority management
    - Add task cancellation functionality
    - _Requirements: 3.5_
  
  - [x] 11.2 Implement state persistence for scheduler
    - Add DynamoDB persistence for task queue
    - Implement state recovery on restart
    - Add pending confirmation persistence
    - _Requirements: 7.5_

- [x] 12. Wire components together and implement main orchestration
  - [x] 12.1 Create main GovernanceAgent orchestrator class
    - Initialize all components with configuration
    - Implement main execution loop
    - Wire discovery → evaluation → prompt/execution → audit flow
    - Add graceful shutdown handling
    - _Requirements: 3.1, 3.2, 3.3, 3.4_
  
  - [x] 12.2 Implement remediation threshold enforcement
    - Add risk level evaluation logic
    - Route to auto-remediation or manual confirmation based on thresholds
    - _Requirements: 8.3_
  
  - [ ]* 12.3 Write property test for remediation threshold enforcement
    - **Property 18: Remediation Threshold Enforcement**
    - **Validates: Requirements 8.3**
  
  - [x] 12.4 Add application entry point and CLI
    - Create main.py with argument parsing
    - Add startup validation and health checks
    - Implement signal handling for graceful shutdown
    - _Requirements: 8.1, 8.4_

- [ ] 13. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 14. Create CloudFormation templates for AWS infrastructure
  - [x] 14.1 Create network.yaml template
    - Define VPC with public and private subnets
    - Add security groups for ECS tasks
    - Create VPC endpoints for AWS services
    - _Requirements: Infrastructure_

  - [x] 14.2 Create storage.yaml template
    - Define DynamoDB tables (state and audit)
    - Create S3 buckets (config and audit archive)
    - Add bucket policies and lifecycle rules
    - _Requirements: Infrastructure_

  - [x] 14.3 Create iam.yaml template
    - Define ECS execution role
    - Define ECS task role with AWS service permissions
    - Add cross-account assume role policies (for multi-account)
    - _Requirements: Infrastructure_

  - [x] 14.4 Create monitoring.yaml template
    - Define CloudWatch log groups
    - Create SNS topics for alerts and prompts
    - Add CloudWatch alarms for errors and resource usage
    - Create EventBridge rules (optional)
    - _Requirements: Infrastructure_

  - [x] 14.5 Create compute.yaml template
    - Define ECS cluster and Fargate service
    - Create ECS task definition with container configuration
    - Add service auto-scaling configuration
    - Configure health checks
    - _Requirements: Infrastructure_

  - [x] 14.6 Create main.yaml master template
    - Orchestrate all nested stacks
    - Define stack parameters and outputs
    - Add stack dependencies
    - _Requirements: Infrastructure_

- [x] 15. Create Dockerfile and container configuration
  - Create Dockerfile for Python application
  - Add container entrypoint script
  - Configure logging to CloudWatch
  - Optimize image size with multi-stage build
  - _Requirements: Infrastructure_

- [ ] 16. Create deployment scripts and documentation
  - [x] 16.1 Create deployment script
    - Write bash script to deploy CloudFormation stacks in order
    - Add validation and error checking
    - Include configuration upload to S3
    - _Requirements: Infrastructure_

  - [x] 16.2 Create example configuration files
    - Create example config.yaml with all options
    - Add example policy configurations
    - Document configuration options
    - _Requirements: 8.1, 8.5_

  - [ ] 16.3 Write deployment documentation
    - Document prerequisites and setup steps
    - Add deployment instructions
    - Include troubleshooting guide
    - Document multi-account setup process
    - _Requirements: Infrastructure_

- [ ] 17. Final checkpoint - Integration testing
  - Run full integration tests with LocalStack or AWS sandbox
  - Verify end-to-end workflows
  - Test multi-account discovery and remediation
  - Validate notification delivery
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Property tests validate universal correctness properties with 100+ iterations
- Unit tests validate specific examples and edge cases
- CloudFormation templates enable infrastructure-as-code deployment
- The implementation follows a bottom-up approach: data models → components → orchestration → infrastructure
