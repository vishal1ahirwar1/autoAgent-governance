"""Rate limiting for AWS API calls using token bucket algorithm."""

import logging
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from typing import Callable, Optional, TypeVar, Any

logger = logging.getLogger(__name__)

T = TypeVar('T')


class TokenBucket:
    """Token bucket algorithm for rate limiting.
    
    The token bucket algorithm allows bursts of requests up to the bucket capacity,
    while maintaining an average rate over time.
    """
    
    def __init__(self, capacity: int, refill_rate: float):
        """Initialize the token bucket.
        
        Args:
            capacity: Maximum number of tokens in the bucket
            refill_rate: Number of tokens added per second
        """
        self.capacity = capacity
        self.refill_rate = refill_rate
        self.tokens = float(capacity)
        self.last_refill = time.time()
        self.lock = threading.Lock()
    
    def _refill(self) -> None:
        """Refill tokens based on elapsed time."""
        now = time.time()
        elapsed = now - self.last_refill
        
        # Add tokens based on elapsed time
        tokens_to_add = elapsed * self.refill_rate
        self.tokens = min(self.capacity, self.tokens + tokens_to_add)
        self.last_refill = now
    
    def consume(self, tokens: int = 1, blocking: bool = True) -> bool:
        """Consume tokens from the bucket.
        
        Args:
            tokens: Number of tokens to consume
            blocking: If True, wait until tokens are available
            
        Returns:
            True if tokens were consumed, False if not available (non-blocking only)
        """
        with self.lock:
            self._refill()
            
            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            
            if not blocking:
                return False
            
            # Calculate wait time
            tokens_needed = tokens - self.tokens
            wait_time = tokens_needed / self.refill_rate
            
            logger.debug(f"Rate limit reached, waiting {wait_time:.2f} seconds")
        
        # Wait outside the lock to allow other threads to proceed
        time.sleep(wait_time)
        
        # Try again after waiting
        with self.lock:
            self._refill()
            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            
            # Should not happen, but handle gracefully
            logger.warning("Token bucket inconsistency detected")
            return False
    
    def get_available_tokens(self) -> float:
        """Get the current number of available tokens.
        
        Returns:
            Number of available tokens
        """
        with self.lock:
            self._refill()
            return self.tokens


class RateLimiter:
    """Rate limiter with support for multiple rate limits and Retry-After headers."""
    
    def __init__(
        self,
        requests_per_second: float = 10.0,
        burst_capacity: Optional[int] = None
    ):
        """Initialize the rate limiter.
        
        Args:
            requests_per_second: Maximum requests per second
            burst_capacity: Maximum burst size (defaults to 2x requests_per_second)
        """
        self.requests_per_second = requests_per_second
        self.burst_capacity = burst_capacity or int(requests_per_second * 2)
        
        # Token bucket for rate limiting
        self.bucket = TokenBucket(
            capacity=self.burst_capacity,
            refill_rate=requests_per_second
        )
        
        # Track Retry-After delays
        self.retry_after_until: Optional[datetime] = None
        self.retry_after_lock = threading.Lock()
    
    def set_retry_after(self, seconds: int) -> None:
        """Set a Retry-After delay from an AWS response.
        
        Args:
            seconds: Number of seconds to wait before retrying
        """
        with self.retry_after_lock:
            retry_until = datetime.utcnow() + timedelta(seconds=seconds)
            
            # Only update if this is later than current retry_after
            if self.retry_after_until is None or retry_until > self.retry_after_until:
                self.retry_after_until = retry_until
                logger.info(f"Rate limit Retry-After set to {seconds} seconds")
    
    def _check_retry_after(self) -> Optional[float]:
        """Check if we need to wait due to Retry-After.
        
        Returns:
            Number of seconds to wait, or None if no wait needed
        """
        with self.retry_after_lock:
            if self.retry_after_until is None:
                return None
            
            now = datetime.utcnow()
            if now < self.retry_after_until:
                wait_time = (self.retry_after_until - now).total_seconds()
                return wait_time
            
            # Retry-After period has passed
            self.retry_after_until = None
            return None
    
    def acquire(self, blocking: bool = True) -> bool:
        """Acquire permission to make a request.
        
        Args:
            blocking: If True, wait until permission is granted
            
        Returns:
            True if permission granted, False if not available (non-blocking only)
        """
        # Check Retry-After first
        retry_wait = self._check_retry_after()
        if retry_wait is not None:
            if not blocking:
                return False
            
            logger.debug(f"Waiting {retry_wait:.2f} seconds due to Retry-After")
            time.sleep(retry_wait)
        
        # Consume token from bucket
        return self.bucket.consume(tokens=1, blocking=blocking)
    
    def __enter__(self):
        """Context manager entry."""
        self.acquire(blocking=True)
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        # Check if exception contains Retry-After header
        if exc_val is not None and hasattr(exc_val, 'response'):
            response = getattr(exc_val, 'response', {})
            headers = response.get('ResponseMetadata', {}).get('HTTPHeaders', {})
            retry_after = headers.get('Retry-After') or headers.get('retry-after')
            
            if retry_after:
                try:
                    self.set_retry_after(int(retry_after))
                except (ValueError, TypeError):
                    logger.warning(f"Invalid Retry-After value: {retry_after}")
        
        return False


class RequestQueue:
    """Queue for managing rate-limited requests.
    
    This class provides a queue for requests that need to be rate-limited,
    allowing requests to be queued and executed when rate limits allow.
    """
    
    def __init__(self, rate_limiter: RateLimiter):
        """Initialize the request queue.
        
        Args:
            rate_limiter: The rate limiter to use
        """
        self.rate_limiter = rate_limiter
        self.queue: deque = deque()
        self.lock = threading.Lock()
        self.worker_thread: Optional[threading.Thread] = None
        self.running = False
    
    def enqueue(self, func: Callable[..., T], *args: Any, **kwargs: Any) -> None:
        """Add a request to the queue.
        
        Args:
            func: The function to execute
            *args: Positional arguments for func
            **kwargs: Keyword arguments for func
        """
        with self.lock:
            self.queue.append((func, args, kwargs))
    
    def start_worker(self) -> None:
        """Start the worker thread to process queued requests."""
        if self.worker_thread is not None and self.worker_thread.is_alive():
            logger.warning("Worker thread already running")
            return
        
        self.running = True
        self.worker_thread = threading.Thread(target=self._process_queue, daemon=True)
        self.worker_thread.start()
        logger.info("Request queue worker started")
    
    def stop_worker(self) -> None:
        """Stop the worker thread."""
        self.running = False
        if self.worker_thread is not None:
            self.worker_thread.join(timeout=5.0)
            logger.info("Request queue worker stopped")
    
    def _process_queue(self) -> None:
        """Process queued requests with rate limiting."""
        while self.running:
            # Get next request
            with self.lock:
                if not self.queue:
                    time.sleep(0.1)  # Brief sleep to avoid busy waiting
                    continue
                
                func, args, kwargs = self.queue.popleft()
            
            # Acquire rate limit permission
            self.rate_limiter.acquire(blocking=True)
            
            # Execute request
            try:
                func(*args, **kwargs)
            except Exception as e:
                logger.error(f"Error executing queued request: {e}")
    
    def get_queue_size(self) -> int:
        """Get the current queue size.
        
        Returns:
            Number of requests in the queue
        """
        with self.lock:
            return len(self.queue)


def with_rate_limit(rate_limiter: RateLimiter):
    """Decorator to add rate limiting to a function.
    
    Args:
        rate_limiter: The rate limiter to use
        
    Returns:
        Decorated function with rate limiting
        
    Example:
        limiter = RateLimiter(requests_per_second=5.0)
        
        @with_rate_limit(limiter)
        def my_aws_call():
            return ec2_client.describe_instances()
    """
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        def wrapper(*args: Any, **kwargs: Any) -> T:
            with rate_limiter:
                return func(*args, **kwargs)
        
        return wrapper
    
    return decorator
