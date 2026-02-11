"""Main entry point for the AWS Governance Agent."""

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import Optional

import yaml

from governance_agent.governance_agent import GovernanceAgent
from governance_agent.models import Configuration


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
    ]
)

logger = logging.getLogger(__name__)


def load_configuration(config_path: Optional[str] = None) -> Configuration:
    """
    Load configuration from file or environment variables.
    
    Args:
        config_path: Optional path to configuration file
        
    Returns:
        Configuration object
        
    Raises:
        ValueError: If configuration is invalid or missing required values
    """
    config_data = {}
    
    # Load from file if provided
    if config_path:
        logger.info(f"Loading configuration from {config_path}")
        
        if not os.path.exists(config_path):
            raise ValueError(f"Configuration file not found: {config_path}")
        
        with open(config_path, 'r') as f:
            config_data = yaml.safe_load(f)
    
    # Override with environment variables
    if os.getenv('AWS_REGIONS'):
        config_data['aws_regions'] = os.getenv('AWS_REGIONS').split(',')
    
    if os.getenv('AWS_ACCOUNTS'):
        config_data['aws_accounts'] = os.getenv('AWS_ACCOUNTS').split(',')
    
    if os.getenv('DISCOVERY_INTERVAL'):
        config_data['discovery_interval'] = int(os.getenv('DISCOVERY_INTERVAL'))
    
    if os.getenv('POLICY_SOURCE'):
        config_data['policy_source'] = os.getenv('POLICY_SOURCE')
    
    if os.getenv('AUDIT_DYNAMODB_TABLE'):
        if 'audit_storage' not in config_data:
            config_data['audit_storage'] = {}
        config_data['audit_storage']['dynamodb_table'] = os.getenv('AUDIT_DYNAMODB_TABLE')
    
    if os.getenv('AUDIT_S3_BUCKET'):
        if 'audit_storage' not in config_data:
            config_data['audit_storage'] = {}
        config_data['audit_storage']['s3_bucket'] = os.getenv('AUDIT_S3_BUCKET')
    
    # Validate required fields
    required_fields = ['aws_regions', 'aws_accounts', 'policy_source', 'audit_storage']
    missing_fields = [field for field in required_fields if field not in config_data]
    
    if missing_fields:
        raise ValueError(
            f"Configuration is missing required fields: {', '.join(missing_fields)}\n"
            f"Please provide them in the configuration file or environment variables."
        )
    
    # Validate audit_storage has required fields
    if 'audit_storage' in config_data:
        audit_required = ['dynamodb_table', 's3_bucket']
        audit_missing = [
            field for field in audit_required
            if field not in config_data['audit_storage']
        ]
        if audit_missing:
            raise ValueError(
                f"audit_storage is missing required fields: {', '.join(audit_missing)}"
            )
    
    try:
        config = Configuration(**config_data)
        logger.info("Configuration loaded and validated successfully")
        return config
    except Exception as e:
        raise ValueError(f"Configuration validation failed: {e}")


def validate_startup(config: Configuration) -> None:
    """
    Perform startup validation and health checks.
    
    Args:
        config: Configuration object
        
    Raises:
        RuntimeError: If validation fails
    """
    logger.info("Performing startup validation")
    
    # Validate AWS regions
    if not config.aws_regions:
        raise RuntimeError("No AWS regions configured")
    
    # Validate AWS accounts
    if not config.aws_accounts:
        raise RuntimeError("No AWS accounts configured")
    
    # Validate policy source
    if not config.policy_source:
        raise RuntimeError("No policy source configured")
    
    # Check if policy source is accessible (basic check)
    if config.policy_source.startswith('file://'):
        policy_path = config.policy_source.replace('file://', '')
        if not os.path.exists(policy_path):
            logger.warning(f"Policy source path does not exist: {policy_path}")
    
    # Validate notification channels
    if config.notification_channels:
        logger.info(f"Configured {len(config.notification_channels)} notification channels")
    else:
        logger.warning("No notification channels configured")
    
    logger.info("Startup validation completed successfully")


def main():
    """Main entry point for the AWS Governance Agent."""
    parser = argparse.ArgumentParser(
        description='AWS Governance Agent - Autonomous cloud governance and compliance',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run with configuration file
  python main.py --config config.yaml
  
  # Run with environment variables
  export AWS_REGIONS=us-east-1,us-west-2
  export AWS_ACCOUNTS=123456789012
  export POLICY_SOURCE=s3://my-bucket/policies/
  export AUDIT_DYNAMODB_TABLE=governance-agent-audit
  export AUDIT_S3_BUCKET=governance-agent-audit-archive
  python main.py
  
  # Run with verbose logging
  python main.py --config config.yaml --verbose
        """
    )
    
    parser.add_argument(
        '--config',
        '-c',
        type=str,
        help='Path to configuration file (YAML format)',
    )
    
    parser.add_argument(
        '--verbose',
        '-v',
        action='store_true',
        help='Enable verbose (DEBUG) logging',
    )
    
    parser.add_argument(
        '--validate-only',
        action='store_true',
        help='Validate configuration and exit without starting the agent',
    )
    
    args = parser.parse_args()
    
    # Set log level
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
        logger.debug("Verbose logging enabled")
    
    try:
        # Load configuration
        logger.info("AWS Governance Agent starting up")
        config = load_configuration(args.config)
        
        # Perform startup validation
        validate_startup(config)
        
        if args.validate_only:
            logger.info("Configuration validation successful. Exiting.")
            sys.exit(0)
        
        # Create and start the governance agent
        agent = GovernanceAgent(config)
        
        # Run the agent (blocks until shutdown)
        agent.run()
        
        logger.info("AWS Governance Agent exited normally")
        sys.exit(0)
        
    except KeyboardInterrupt:
        logger.info("Received keyboard interrupt, shutting down")
        sys.exit(0)
        
    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        sys.exit(1)
        
    except RuntimeError as e:
        logger.error(f"Startup validation failed: {e}")
        sys.exit(1)
        
    except Exception as e:
        logger.error(f"Unexpected error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
