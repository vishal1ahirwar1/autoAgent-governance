"""Task scheduler for governance operations."""

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional
from queue import PriorityQueue

from governance_agent.models.task import (
    GovernanceTask,
    TaskType,
    TaskPriority,
    TaskStatus,
    ScheduleType,
    PeriodicSchedule,
    EventPattern,
    EventDrivenSchedule,
)

logger = logging.getLogger(__name__)


class TaskScheduler:
    """
    Manages scheduling and execution of governance tasks.
    
    Supports:
    - Periodic task scheduling with configurable intervals
    - Event-driven task scheduling based on AWS events
    - Priority-based task queue management
    - Task cancellation
    """
    
    def __init__(self, state_persistence: Optional[Any] = None):
        """
        Initialize the task scheduler.
        
        Args:
            state_persistence: Optional state persistence handler for saving/loading state
        """
        self._task_queue: PriorityQueue = PriorityQueue()
        self._tasks: Dict[str, GovernanceTask] = {}
        self._periodic_schedules: Dict[str, PeriodicSchedule] = {}
        self._event_schedules: Dict[str, EventDrivenSchedule] = {}
        self._task_handlers: Dict[TaskType, Callable] = {}
        self._running = False
        self._worker_thread: Optional[threading.Thread] = None
        self._scheduler_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._state_persistence = state_persistence
        
        logger.info("TaskScheduler initialized")
    
    def register_task_handler(self, task_type: TaskType, handler: Callable) -> None:
        """
        Register a handler function for a specific task type.
        
        Args:
            task_type: Type of task
            handler: Callable that executes the task
        """
        self._task_handlers[task_type] = handler
        logger.info(f"Registered handler for task type: {task_type}")
    
    def schedule_periodic_task(
        self,
        task_type: TaskType,
        interval_seconds: int,
        parameters: Optional[Dict[str, Any]] = None,
        priority: TaskPriority = TaskPriority.MEDIUM,
    ) -> str:
        """
        Schedule a task to run periodically at a fixed interval.
        
        Args:
            task_type: Type of governance task
            interval_seconds: Interval between executions in seconds
            parameters: Optional task-specific parameters
            priority: Task priority level
            
        Returns:
            Schedule ID for the periodic task
        """
        schedule = PeriodicSchedule(
            interval_seconds=interval_seconds,
            task_type=task_type,
            parameters=parameters or {},
            priority=priority,
        )
        
        schedule_id = f"periodic_{task_type}_{len(self._periodic_schedules)}"
        
        with self._lock:
            self._periodic_schedules[schedule_id] = schedule
        
        logger.info(
            f"Scheduled periodic task: {task_type} every {interval_seconds}s "
            f"with priority {priority} (schedule_id: {schedule_id})"
        )
        
        # Create the first task instance immediately
        self._create_task_from_schedule(schedule)
        
        return schedule_id
    
    def schedule_event_driven_task(
        self,
        event_pattern: EventPattern,
        task_type: TaskType,
        parameters: Optional[Dict[str, Any]] = None,
        priority: TaskPriority = TaskPriority.HIGH,
    ) -> str:
        """
        Schedule a task to run when specific AWS events occur.
        
        Args:
            event_pattern: Pattern to match AWS events
            task_type: Type of governance task
            parameters: Optional task-specific parameters
            priority: Task priority level
            
        Returns:
            Schedule ID for the event-driven task
        """
        schedule = EventDrivenSchedule(
            event_pattern=event_pattern,
            task_type=task_type,
            parameters=parameters or {},
            priority=priority,
        )
        
        schedule_id = f"event_{task_type}_{len(self._event_schedules)}"
        
        with self._lock:
            self._event_schedules[schedule_id] = schedule
        
        logger.info(
            f"Scheduled event-driven task: {task_type} for events matching "
            f"{event_pattern.source}/{event_pattern.detail_type} "
            f"with priority {priority} (schedule_id: {schedule_id})"
        )
        
        return schedule_id
    
    def trigger_event(self, event: Dict[str, Any]) -> List[str]:
        """
        Process an AWS event and trigger matching event-driven tasks.
        
        Args:
            event: AWS event data
            
        Returns:
            List of task IDs that were created
        """
        triggered_tasks = []
        
        with self._lock:
            for schedule_id, schedule in self._event_schedules.items():
                if not schedule.enabled:
                    continue
                
                if schedule.event_pattern.matches(event):
                    # Merge event data into task parameters
                    parameters = {**schedule.parameters, "event": event}
                    
                    task = GovernanceTask(
                        task_type=schedule.task_type,
                        priority=schedule.priority,
                        schedule_type=ScheduleType.EVENT_DRIVEN,
                        parameters=parameters,
                    )
                    
                    self._enqueue_task(task)
                    triggered_tasks.append(task.task_id)
                    
                    logger.info(
                        f"Event triggered task {task.task_id} from schedule {schedule_id}"
                    )
        
        return triggered_tasks
    
    def cancel_task(self, task_id: str) -> bool:
        """
        Cancel a pending or running task.
        
        Args:
            task_id: ID of the task to cancel
            
        Returns:
            True if task was cancelled, False if not found or already completed
        """
        with self._lock:
            task = self._tasks.get(task_id)
            
            if not task:
                logger.warning(f"Task {task_id} not found for cancellation")
                return False
            
            if task.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED):
                logger.warning(f"Task {task_id} already in terminal state: {task.status}")
                return False
            
            task.status = TaskStatus.CANCELLED
            task.completed_at = datetime.utcnow()
            
            logger.info(f"Cancelled task {task_id}")
            
            if self._state_persistence:
                self._state_persistence.save_task(task)
            
            return True
    
    def cancel_schedule(self, schedule_id: str) -> bool:
        """
        Cancel a periodic or event-driven schedule.
        
        Args:
            schedule_id: ID of the schedule to cancel
            
        Returns:
            True if schedule was cancelled, False if not found
        """
        with self._lock:
            if schedule_id in self._periodic_schedules:
                del self._periodic_schedules[schedule_id]
                logger.info(f"Cancelled periodic schedule {schedule_id}")
                return True
            
            if schedule_id in self._event_schedules:
                del self._event_schedules[schedule_id]
                logger.info(f"Cancelled event-driven schedule {schedule_id}")
                return True
            
            logger.warning(f"Schedule {schedule_id} not found for cancellation")
            return False
    
    def get_pending_tasks(self) -> List[GovernanceTask]:
        """
        Get all pending tasks.
        
        Returns:
            List of tasks with PENDING status
        """
        with self._lock:
            return [
                task for task in self._tasks.values()
                if task.status == TaskStatus.PENDING
            ]
    
    def get_task(self, task_id: str) -> Optional[GovernanceTask]:
        """
        Get a task by ID.
        
        Args:
            task_id: Task identifier
            
        Returns:
            Task if found, None otherwise
        """
        with self._lock:
            return self._tasks.get(task_id)
    
    def get_all_tasks(self) -> List[GovernanceTask]:
        """
        Get all tasks.
        
        Returns:
            List of all tasks
        """
        with self._lock:
            return list(self._tasks.values())
    
    def start(self) -> None:
        """Start the task scheduler."""
        if self._running:
            logger.warning("TaskScheduler already running")
            return
        
        # Restore state from persistence if available
        if self._state_persistence:
            self._restore_state()
        
        self._running = True
        
        # Start worker thread for executing tasks
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()
        
        # Start scheduler thread for periodic tasks
        self._scheduler_thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self._scheduler_thread.start()
        
        logger.info("TaskScheduler started")
    
    def stop(self) -> None:
        """Stop the task scheduler."""
        if not self._running:
            logger.warning("TaskScheduler not running")
            return
        
        self._running = False
        
        # Wait for threads to finish
        if self._worker_thread:
            self._worker_thread.join(timeout=5)
        if self._scheduler_thread:
            self._scheduler_thread.join(timeout=5)
        
        logger.info("TaskScheduler stopped")
    
    def _create_task_from_schedule(self, schedule: PeriodicSchedule) -> GovernanceTask:
        """Create a task instance from a periodic schedule."""
        task = GovernanceTask(
            task_type=schedule.task_type,
            priority=schedule.priority,
            schedule_type=ScheduleType.PERIODIC,
            parameters=schedule.parameters,
        )
        
        self._enqueue_task(task)
        return task
    
    def _enqueue_task(self, task: GovernanceTask) -> None:
        """Add a task to the priority queue."""
        with self._lock:
            self._tasks[task.task_id] = task
            # Priority queue uses lower numbers for higher priority, so negate
            self._task_queue.put((-task.priority.value, task.task_id))
            
            if self._state_persistence:
                self._state_persistence.save_task(task)
    
    def _worker_loop(self) -> None:
        """Worker thread that executes tasks from the queue."""
        logger.info("Worker thread started")
        
        while self._running:
            try:
                # Get next task with timeout to allow checking _running flag
                try:
                    _, task_id = self._task_queue.get(timeout=1)
                except:
                    continue
                
                with self._lock:
                    task = self._tasks.get(task_id)
                
                if not task:
                    logger.warning(f"Task {task_id} not found in task registry")
                    continue
                
                if task.status == TaskStatus.CANCELLED:
                    logger.info(f"Skipping cancelled task {task_id}")
                    continue
                
                # Execute the task
                self._execute_task(task)
                
            except Exception as e:
                logger.error(f"Error in worker loop: {e}", exc_info=True)
        
        logger.info("Worker thread stopped")
    
    def _scheduler_loop(self) -> None:
        """Scheduler thread that creates periodic tasks."""
        logger.info("Scheduler thread started")
        
        last_run: Dict[str, datetime] = {}
        
        while self._running:
            try:
                current_time = datetime.utcnow()
                
                with self._lock:
                    schedules = list(self._periodic_schedules.items())
                
                for schedule_id, schedule in schedules:
                    if not schedule.enabled:
                        continue
                    
                    last_time = last_run.get(schedule_id)
                    
                    # Check if it's time to create a new task
                    if last_time is None or \
                       (current_time - last_time).total_seconds() >= schedule.interval_seconds:
                        self._create_task_from_schedule(schedule)
                        last_run[schedule_id] = current_time
                
                # Sleep for a short interval before checking again
                time.sleep(1)
                
            except Exception as e:
                logger.error(f"Error in scheduler loop: {e}", exc_info=True)
        
        logger.info("Scheduler thread stopped")
    
    def _execute_task(self, task: GovernanceTask) -> None:
        """Execute a single task."""
        logger.info(f"Executing task {task.task_id} of type {task.task_type}")
        
        # Update task status
        with self._lock:
            task.status = TaskStatus.RUNNING
            task.started_at = datetime.utcnow()
            
            if self._state_persistence:
                self._state_persistence.save_task(task)
        
        try:
            # Get the handler for this task type
            handler = self._task_handlers.get(task.task_type)
            
            if not handler:
                raise ValueError(f"No handler registered for task type {task.task_type}")
            
            # Execute the handler
            result = handler(task.parameters)
            
            # Update task with success
            with self._lock:
                task.status = TaskStatus.COMPLETED
                task.completed_at = datetime.utcnow()
                task.result = result
                
                if self._state_persistence:
                    self._state_persistence.save_task(task)
            
            logger.info(f"Task {task.task_id} completed successfully")
            
        except Exception as e:
            # Update task with failure
            with self._lock:
                task.status = TaskStatus.FAILED
                task.completed_at = datetime.utcnow()
                task.error_message = str(e)
                
                if self._state_persistence:
                    self._state_persistence.save_task(task)
            
            logger.error(f"Task {task.task_id} failed: {e}", exc_info=True)
    
    def _restore_state(self) -> None:
        """Restore scheduler state from persistence."""
        try:
            logger.info("Restoring scheduler state from persistence")
            
            state = self._state_persistence.restore_state()
            
            # Restore pending tasks
            pending_tasks = state.get("pending_tasks", [])
            for task in pending_tasks:
                with self._lock:
                    self._tasks[task.task_id] = task
                    # Re-enqueue pending tasks
                    self._task_queue.put((-task.priority.value, task.task_id))
            
            logger.info(f"Restored {len(pending_tasks)} pending tasks")
            
            # Note: Pending confirmations would be restored by the PromptManager
            # This is just for task queue state
            
        except Exception as e:
            logger.error(f"Failed to restore scheduler state: {e}", exc_info=True)
            # Continue startup even if state restoration fails
