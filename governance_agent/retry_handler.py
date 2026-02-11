"""Retry logic with exponential backoff for AWS API calls."""

import functools
import logging
import time
from typing import Callable, Optional, Set, TypeVar, Any

from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# Type variable for generic function return type
T = TypeVar('T')

# AWS error codes that should trigger retries
RETRYABLE_ERROR_CODES: Set[str] = {
    'Throttling',
    'ThrottlingException',
    'TooManyRequestsException',
    'RequestLimitExceeded',
    'ServiceUnavailable',
    'InternalError',
    'InternalFailure',
    'RequestTimeout',
    'RequestTimeoutException',
}


class RetryConfig:
    """Configuration for retry behavior."""
    
    def __init__(
        self,
        max_attempts: int = 3,
        initial_delay: float = 1.0,
        backoff_multiplier: float = 2.0,
        max_delay: float = 30.0,
        retryable_errors: Optional[Set[str]] = None
    ):
        """Initialize retry configuration.
        
        Args:
            max_attempts: Maximum number of attempts (including initial attempt)
            initial_delay: Initial delay in seconds before first retry
            backoff_multiplier: Multiplier for exponential backoff
            max_delay: Maximum delay in seconds between retries
            retryable_errors: Set of error codes that should trigger retries
        """
        self.max_attempts = max_attempts
        self.initial_delay = initial_delay
        self.backoff_multiplier = backoff_multiplier
        self.max_delay = max_delay
        self.retryable_errors = retryable_errors or RETRYABLE_ERROR_CODES


def is_retryable_error(error: Exception, retryable_errors: Set[str]) -> bool:
    """Check if an error should trigger a retry.
    
    Args:
        error: The exception to check
        retryable_errors: Set of error codes that should trigger retries
        
    Returns:
        True if the error should trigger a retry
    """
    if isinstance(error, ClientError):
        error_code = error.response.get('Error', {}).get('Code', '')
        return error_code in retryable_errors
    
    # Network errors and other transient failures
    if isinstance(error, (ConnectionError, TimeoutError)):
        return True
    
    return False


def calculate_delay(attempt: int, config: RetryConfig) -> float:
    """Calculate the delay before the next retry attempt.
    
    Args:
        attempt: The current attempt number (0-indexed)
        config: Retry configuration
        
    Returns:
        Delay in seconds
    """
    delay = config.initial_delay * (config.backoff_multiplier ** attempt)
    return min(delay, config.max_delay)


def retry_with_backoff(
    func: Callable[..., T],
    config: Optional[RetryConfig] = None,
    *args: Any,
    **kwargs: Any
) -> T:
    """Execute a function with retry logic and exponential backoff.
    
    Args:
        func: The function to execute
        config: Retry configuration (uses default if not provided)
        *args: Positional arguments to pass to func
        **kwargs: Keyword arguments to pass to func
        
    Returns:
        The return value of func
        
    Raises:
        The last exception encountered if all retries fail
    """
    if config is None:
        config = RetryConfig()
    
    last_exception = None
    
    for attempt in range(config.max_attempts):
        try:
            return func(*args, **kwargs)
        
        except Exception as e:
            last_exception = e
            
            # Check if we should retry
            if not is_retryable_error(e, config.retryable_errors):
                logger.warning(f"Non-retryable error encountered: {e}")
                raise
            
            # Check if we have more attempts
            if attempt + 1 >= config.max_attempts:
                logger.error(f"Max retry attempts ({config.max_attempts}) reached")
                raise
            
            # Calculate delay and wait
            delay = calculate_delay(attempt, config)
            logger.info(
                f"Attempt {attempt + 1}/{config.max_attempts} failed with {type(e).__name__}: {e}. "
                f"Retrying in {delay:.2f} seconds..."
            )
            time.sleep(delay)
    
    # This should never be reached, but just in case
    if last_exception:
        raise last_exception
    raise RuntimeError("Retry logic failed unexpectedly")


def with_retry(config: Optional[RetryConfig] = None):
    """Decorator to add retry logic with exponential backoff to a function.
    
    Args:
        config: Retry configuration (uses default if not provided)
        
    Returns:
        Decorated function with retry logic
        
    Example:
        @with_retry(RetryConfig(max_attempts=5))
        def my_aws_call():
            return ec2_client.describe_instances()
    """
    if config is None:
        config = RetryConfig()
    
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            return retry_with_backoff(func, config, *args, **kwargs)
        
        return wrapper
    
    return decorator


class RetryableClient:
    """Wrapper for boto3 clients that adds automatic retry logic.
    
    This class wraps a boto3 client and automatically retries API calls
    that fail with retryable errors.
    """
    
    def __init__(self, client: Any, config: Optional[RetryConfig] = None):
        """Initialize the retryable client wrapper.
        
        Args:
            client: The boto3 client to wrap
            config: Retry configuration (uses default if not provided)
        """
        self._client = client
        self._config = config or RetryConfig()
    
    def __getattr__(self, name: str) -> Any:
        """Intercept attribute access to wrap methods with retry logic.
        
        Args:
            name: The attribute name
            
        Returns:
            The attribute, wrapped with retry logic if it's a callable
        """
        attr = getattr(self._client, name)
        
        # If it's a method, wrap it with retry logic
        if callable(attr):
            @functools.wraps(attr)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                return retry_with_backoff(attr, self._config, *args, **kwargs)
            
            return wrapper
        
        # Otherwise, return as-is
        return attr
