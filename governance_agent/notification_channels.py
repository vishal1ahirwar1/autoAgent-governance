"""Notification channel implementations for delivering prompts and alerts."""

import json
from abc import ABC, abstractmethod
from typing import Optional

import boto3
from botocore.exceptions import ClientError

from .models import (
    NotificationChannelConfig,
    NotificationMessage,
    NotificationSeverity,
    NotificationChannelType,
)


class NotificationChannel(ABC):
    """Abstract base class for notification channels."""
    
    def __init__(self, config: NotificationChannelConfig):
        """Initialize the notification channel.
        
        Args:
            config: Configuration for the notification channel
        """
        self.config = config
    
    @abstractmethod
    def send(self, message: NotificationMessage) -> bool:
        """Send a notification message through this channel.
        
        Args:
            message: The notification message to send
        
        Returns:
            True if the message was sent successfully, False otherwise
        """
        pass
    
    def should_send(self, message: NotificationMessage) -> bool:
        """Determine if a message should be sent through this channel.
        
        Args:
            message: The notification message
        
        Returns:
            True if the message meets the severity threshold and channel is enabled
        """
        if not self.config.enabled:
            return False
        
        return message.severity.value >= self.config.severity_threshold.value


class SNSNotificationChannel(NotificationChannel):
    """Notification channel that sends messages via AWS SNS."""
    
    def __init__(self, config: NotificationChannelConfig, sns_client=None):
        """Initialize the SNS notification channel.
        
        Args:
            config: Configuration for the notification channel
            sns_client: Optional boto3 SNS client (for testing)
        """
        super().__init__(config)
        self.sns_client = sns_client or boto3.client('sns')
    
    def send(self, message: NotificationMessage) -> bool:
        """Send a notification message via SNS.
        
        Args:
            message: The notification message to send
        
        Returns:
            True if the message was sent successfully, False otherwise
        """
        if not self.should_send(message):
            return False
        
        try:
            # Build message attributes
            message_attributes = {
                'severity': {
                    'DataType': 'String',
                    'StringValue': message.severity.name
                }
            }
            
            if message.prompt:
                message_attributes['prompt_id'] = {
                    'DataType': 'String',
                    'StringValue': message.prompt.prompt_id
                }
            
            # Send to SNS topic
            self.sns_client.publish(
                TopicArn=self.config.endpoint,
                Subject=message.subject,
                Message=message.body,
                MessageAttributes=message_attributes
            )
            
            return True
        
        except ClientError as e:
            # Log error but don't raise - notification failures shouldn't break the system
            print(f"Failed to send SNS notification: {e}")
            return False


class EmailNotificationChannel(NotificationChannel):
    """Notification channel that sends messages via AWS SES."""
    
    def __init__(self, config: NotificationChannelConfig, ses_client=None, source_email: Optional[str] = None):
        """Initialize the email notification channel.
        
        Args:
            config: Configuration for the notification channel
            ses_client: Optional boto3 SES client (for testing)
            source_email: Email address to send from (required for SES)
        """
        super().__init__(config)
        self.ses_client = ses_client or boto3.client('ses')
        self.source_email = source_email or "governance-agent@example.com"
    
    def send(self, message: NotificationMessage) -> bool:
        """Send a notification message via email (SES).
        
        Args:
            message: The notification message to send
        
        Returns:
            True if the message was sent successfully, False otherwise
        """
        if not self.should_send(message):
            return False
        
        try:
            # Build email body with severity indicator
            email_body = f"[{message.severity.name}] {message.body}"
            
            if message.prompt:
                email_body += f"\n\nPrompt ID: {message.prompt.prompt_id}"
                email_body += f"\nOptions: {', '.join(message.prompt.options)}"
            
            # Send via SES
            self.ses_client.send_email(
                Source=self.source_email,
                Destination={
                    'ToAddresses': [self.config.endpoint]
                },
                Message={
                    'Subject': {
                        'Data': message.subject,
                        'Charset': 'UTF-8'
                    },
                    'Body': {
                        'Text': {
                            'Data': email_body,
                            'Charset': 'UTF-8'
                        }
                    }
                }
            )
            
            return True
        
        except ClientError as e:
            # Log error but don't raise - notification failures shouldn't break the system
            print(f"Failed to send email notification: {e}")
            return False


class SlackNotificationChannel(NotificationChannel):
    """Notification channel that sends messages to Slack via webhook."""
    
    def __init__(self, config: NotificationChannelConfig, http_client=None):
        """Initialize the Slack notification channel.
        
        Args:
            config: Configuration for the notification channel
            http_client: Optional HTTP client for testing (should have a 'post' method)
        """
        super().__init__(config)
        self.http_client = http_client
    
    def send(self, message: NotificationMessage) -> bool:
        """Send a notification message to Slack.
        
        Args:
            message: The notification message to send
        
        Returns:
            True if the message was sent successfully, False otherwise
        """
        if not self.should_send(message):
            return False
        
        try:
            # Build Slack message payload
            payload = {
                'text': f"*{message.subject}*",
                'blocks': [
                    {
                        'type': 'header',
                        'text': {
                            'type': 'plain_text',
                            'text': message.subject
                        }
                    },
                    {
                        'type': 'section',
                        'text': {
                            'type': 'mrkdwn',
                            'text': message.body
                        }
                    },
                    {
                        'type': 'context',
                        'elements': [
                            {
                                'type': 'mrkdwn',
                                'text': f"*Severity:* {message.severity.name}"
                            }
                        ]
                    }
                ]
            }
            
            if message.prompt:
                payload['blocks'].append({
                    'type': 'section',
                    'text': {
                        'type': 'mrkdwn',
                        'text': f"*Prompt ID:* `{message.prompt.prompt_id}`\n*Options:* {', '.join(message.prompt.options)}"
                    }
                })
            
            # Send to Slack webhook
            if self.http_client:
                # Use provided HTTP client (for testing)
                response = self.http_client.post(
                    self.config.endpoint,
                    json=payload
                )
                return response.status_code == 200
            else:
                # Use requests library in production
                import requests
                response = requests.post(
                    self.config.endpoint,
                    json=payload,
                    timeout=10
                )
                return response.status_code == 200
        
        except Exception as e:
            # Log error but don't raise - notification failures shouldn't break the system
            print(f"Failed to send Slack notification: {e}")
            return False


class NotificationChannelFactory:
    """Factory for creating notification channels."""
    
    @staticmethod
    def create_channel(config: NotificationChannelConfig, **kwargs) -> NotificationChannel:
        """Create a notification channel based on configuration.
        
        Args:
            config: Configuration for the notification channel
            **kwargs: Additional arguments to pass to the channel constructor
        
        Returns:
            A NotificationChannel instance
        
        Raises:
            ValueError: If the channel type is not supported
        """
        if config.channel_type == NotificationChannelType.SNS:
            return SNSNotificationChannel(config, **kwargs)
        elif config.channel_type == NotificationChannelType.EMAIL:
            return EmailNotificationChannel(config, **kwargs)
        elif config.channel_type == NotificationChannelType.SLACK:
            return SlackNotificationChannel(config, **kwargs)
        else:
            raise ValueError(f"Unsupported channel type: {config.channel_type}")
