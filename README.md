# AWS Governance Agent

An autonomous system that manages cloud governance tasks in AWS environments.

## Project Structure

```
governance_agent/
├── __init__.py
└── models/
    ├── __init__.py
    ├── resource.py      # AWS resource data models
    ├── policy.py        # Policy and evaluation models
    ├── prompt.py        # Prompt and confirmation models
    ├── action.py        # Remediation action models
    ├── audit.py         # Audit logging models
    └── config.py        # Configuration models

tests/
├── __init__.py
└── test_models.py       # Unit tests for data models

requirements.txt         # Python dependencies
pytest.ini              # Pytest configuration
```

## Installation

```bash
pip install -r requirements.txt
```

## Running Tests

```bash
# Run all tests
pytest

# Run only unit tests
pytest -m unit

# Run with verbose output
pytest -v
```

## Core Data Models

- **AWSResource**: Represents discovered AWS resources
- **Policy**: Defines governance rules and compliance requirements
- **Prompt**: User interaction requests
- **ConfirmationRequest**: Approval requests for remediation actions
- **RemediationAction**: Actions to enforce compliance
- **AuditEntry**: Audit log records
- **Configuration**: Agent configuration settings
