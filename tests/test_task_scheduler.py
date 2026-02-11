"""Unit tests for TaskScheduler."""

import time
from datetime import datetime, timedelta
from unittest.mock import Mock, MagicMock

import pytest

from governance_agent.task_scheduler import TaskScheduler
from governance_agent.models.task import (
    GovernanceTask,
    TaskType,
    TaskPriority,
    TaskStatus,
    ScheduleType,
    EventPattern,
)


class TestTaskScheduler:
    """Test suite for TaskScheduler."""
    
    def test_schedule_periodic_task(self):
        """Test scheduling a periodic task."""
        scheduler = TaskScheduler()
        
        schedule_id = scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
            priority=TaskPriority.HIGH,
        )
        
        assert schedule_id.startswith("periodic_")
        assert TaskType.RESOURCE_DISCOVERY in schedule_id
        
        # Check that a task was created
        pending_tasks = scheduler.get_pending_tasks()
        assert len(pending_tasks) == 1
        assert pending_tasks[0].task_type == TaskType.RESOURCE_DISCOVERY
        assert pending_tasks[0].priority == TaskPriority.HIGH
    
    def test_schedule_event_driven_task(self):
        """Test scheduling an event-driven task."""
        scheduler = TaskScheduler()
        
        event_pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
        )
        
        schedule_id = scheduler.schedule_event_driven_task(
            event_pattern=event_pattern,
            task_type=TaskType.POLICY_EVALUATION,
            priority=TaskPriority.CRITICAL,
        )
        
        assert schedule_id.startswith("event_")
        assert TaskType.POLICY_EVALUATION in schedule_id
        
        # No tasks should be created yet (waiting for events)
        pending_tasks = scheduler.get_pending_tasks()
        assert len(pending_tasks) == 0
    
    def test_trigger_event_creates_task(self):
        """Test that triggering an event creates matching tasks."""
        scheduler = TaskScheduler()
        
        event_pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
        )
        
        scheduler.schedule_event_driven_task(
            event_pattern=event_pattern,
            task_type=TaskType.POLICY_EVALUATION,
        )
        
        # Trigger a matching event
        event = {
            "source": "aws.ec2",
            "detail-type": "EC2 Instance State-change Notification",
            "resources": ["arn:aws:ec2:us-east-1:123456789012:instance/i-1234567890abcdef0"],
        }
        
        task_ids = scheduler.trigger_event(event)
        
        assert len(task_ids) == 1
        
        pending_tasks = scheduler.get_pending_tasks()
        assert len(pending_tasks) == 1
        assert pending_tasks[0].task_type == TaskType.POLICY_EVALUATION
        assert "event" in pending_tasks[0].parameters
    
    def test_trigger_event_no_match(self):
        """Test that non-matching events don't create tasks."""
        scheduler = TaskScheduler()
        
        event_pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
        )
        
        scheduler.schedule_event_driven_task(
            event_pattern=event_pattern,
            task_type=TaskType.POLICY_EVALUATION,
        )
        
        # Trigger a non-matching event
        event = {
            "source": "aws.s3",
            "detail-type": "Object Created",
        }
        
        task_ids = scheduler.trigger_event(event)
        
        assert len(task_ids) == 0
        assert len(scheduler.get_pending_tasks()) == 0
    
    def test_cancel_task(self):
        """Test cancelling a pending task."""
        scheduler = TaskScheduler()
        
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
        )
        
        pending_tasks = scheduler.get_pending_tasks()
        assert len(pending_tasks) == 1
        
        task_id = pending_tasks[0].task_id
        result = scheduler.cancel_task(task_id)
        
        assert result is True
        
        task = scheduler.get_task(task_id)
        assert task.status == TaskStatus.CANCELLED
        assert task.completed_at is not None
    
    def test_cancel_nonexistent_task(self):
        """Test cancelling a task that doesn't exist."""
        scheduler = TaskScheduler()
        
        result = scheduler.cancel_task("nonexistent-task-id")
        
        assert result is False
    
    def test_cancel_completed_task(self):
        """Test that completed tasks cannot be cancelled."""
        scheduler = TaskScheduler()
        
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
        )
        
        pending_tasks = scheduler.get_pending_tasks()
        task = pending_tasks[0]
        
        # Manually mark as completed
        task.status = TaskStatus.COMPLETED
        task.completed_at = datetime.utcnow()
        
        result = scheduler.cancel_task(task.task_id)
        
        assert result is False
    
    def test_cancel_schedule(self):
        """Test cancelling a periodic schedule."""
        scheduler = TaskScheduler()
        
        schedule_id = scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
        )
        
        result = scheduler.cancel_schedule(schedule_id)
        
        assert result is True
    
    def test_cancel_event_schedule(self):
        """Test cancelling an event-driven schedule."""
        scheduler = TaskScheduler()
        
        event_pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
        )
        
        schedule_id = scheduler.schedule_event_driven_task(
            event_pattern=event_pattern,
            task_type=TaskType.POLICY_EVALUATION,
        )
        
        result = scheduler.cancel_schedule(schedule_id)
        
        assert result is True
    
    def test_get_pending_tasks(self):
        """Test retrieving pending tasks."""
        scheduler = TaskScheduler()
        
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
        )
        scheduler.schedule_periodic_task(
            task_type=TaskType.POLICY_EVALUATION,
            interval_seconds=120,
        )
        
        pending_tasks = scheduler.get_pending_tasks()
        
        assert len(pending_tasks) == 2
        assert all(task.status == TaskStatus.PENDING for task in pending_tasks)
    
    def test_get_task(self):
        """Test retrieving a specific task."""
        scheduler = TaskScheduler()
        
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
        )
        
        pending_tasks = scheduler.get_pending_tasks()
        task_id = pending_tasks[0].task_id
        
        task = scheduler.get_task(task_id)
        
        assert task is not None
        assert task.task_id == task_id
        assert task.task_type == TaskType.RESOURCE_DISCOVERY
    
    def test_register_task_handler(self):
        """Test registering a task handler."""
        scheduler = TaskScheduler()
        
        handler = Mock(return_value={"status": "success"})
        
        scheduler.register_task_handler(TaskType.RESOURCE_DISCOVERY, handler)
        
        # Handler should be registered
        assert TaskType.RESOURCE_DISCOVERY in scheduler._task_handlers
    
    def test_task_execution_with_handler(self):
        """Test that tasks are executed with registered handlers."""
        scheduler = TaskScheduler()
        
        handler = Mock(return_value={"status": "success"})
        scheduler.register_task_handler(TaskType.RESOURCE_DISCOVERY, handler)
        
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
            parameters={"region": "us-east-1"},
        )
        
        scheduler.start()
        
        # Wait for task to be executed
        time.sleep(2)
        
        scheduler.stop()
        
        # Handler should have been called
        handler.assert_called_once()
        call_args = handler.call_args[0][0]
        assert call_args["region"] == "us-east-1"
        
        # Task should be completed
        tasks = scheduler.get_all_tasks()
        assert len(tasks) == 1
        assert tasks[0].status == TaskStatus.COMPLETED
        assert tasks[0].result == {"status": "success"}
    
    def test_task_execution_failure(self):
        """Test task execution when handler raises an exception."""
        scheduler = TaskScheduler()
        
        handler = Mock(side_effect=ValueError("Test error"))
        scheduler.register_task_handler(TaskType.RESOURCE_DISCOVERY, handler)
        
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
        )
        
        scheduler.start()
        
        # Wait for task to be executed
        time.sleep(2)
        
        scheduler.stop()
        
        # Task should be marked as failed
        tasks = scheduler.get_all_tasks()
        assert len(tasks) == 1
        assert tasks[0].status == TaskStatus.FAILED
        assert "Test error" in tasks[0].error_message
    
    def test_task_execution_without_handler(self):
        """Test task execution when no handler is registered."""
        scheduler = TaskScheduler()
        
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
        )
        
        scheduler.start()
        
        # Wait for task to be executed
        time.sleep(2)
        
        scheduler.stop()
        
        # Task should be marked as failed
        tasks = scheduler.get_all_tasks()
        assert len(tasks) == 1
        assert tasks[0].status == TaskStatus.FAILED
        assert "No handler registered" in tasks[0].error_message
    
    def test_periodic_task_creation(self):
        """Test that periodic tasks are created at intervals."""
        scheduler = TaskScheduler()
        
        handler = Mock(return_value={"status": "success"})
        scheduler.register_task_handler(TaskType.RESOURCE_DISCOVERY, handler)
        
        # Schedule with 2-second interval
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=2,
        )
        
        scheduler.start()
        
        # Wait for multiple intervals
        time.sleep(5)
        
        scheduler.stop()
        
        # Multiple tasks should have been created and executed
        tasks = scheduler.get_all_tasks()
        assert len(tasks) >= 2  # At least 2 tasks in 5 seconds with 2s interval
    
    def test_task_priority_ordering(self):
        """Test that higher priority tasks are executed first."""
        scheduler = TaskScheduler()
        
        execution_order = []
        
        def low_priority_handler(params):
            execution_order.append("low")
            return {"status": "success"}
        
        def high_priority_handler(params):
            execution_order.append("high")
            return {"status": "success"}
        
        scheduler.register_task_handler(TaskType.RESOURCE_DISCOVERY, low_priority_handler)
        scheduler.register_task_handler(TaskType.POLICY_EVALUATION, high_priority_handler)
        
        # Schedule low priority first, then high priority
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
            priority=TaskPriority.LOW,
        )
        scheduler.schedule_periodic_task(
            task_type=TaskType.POLICY_EVALUATION,
            interval_seconds=60,
            priority=TaskPriority.HIGH,
        )
        
        scheduler.start()
        
        # Wait for tasks to be executed
        time.sleep(2)
        
        scheduler.stop()
        
        # High priority should execute first
        assert len(execution_order) == 2
        assert execution_order[0] == "high"
        assert execution_order[1] == "low"
    
    def test_state_persistence_save_task(self):
        """Test that tasks are saved to state persistence."""
        mock_persistence = Mock()
        scheduler = TaskScheduler(state_persistence=mock_persistence)
        
        scheduler.schedule_periodic_task(
            task_type=TaskType.RESOURCE_DISCOVERY,
            interval_seconds=60,
        )
        
        # save_task should have been called
        mock_persistence.save_task.assert_called()
    
    def test_state_persistence_restore(self):
        """Test that state is restored from persistence on start."""
        mock_persistence = Mock()
        
        # Create a pending task
        pending_task = GovernanceTask(
            task_type=TaskType.RESOURCE_DISCOVERY,
            priority=TaskPriority.MEDIUM,
            schedule_type=ScheduleType.PERIODIC,
            status=TaskStatus.PENDING,
        )
        
        mock_persistence.restore_state.return_value = {
            "pending_tasks": [pending_task],
            "pending_confirmations": [],
        }
        
        scheduler = TaskScheduler(state_persistence=mock_persistence)
        scheduler.start()
        
        # Wait a moment for startup
        time.sleep(0.5)
        
        scheduler.stop()
        
        # restore_state should have been called
        mock_persistence.restore_state.assert_called_once()
        
        # Task should be in the scheduler
        task = scheduler.get_task(pending_task.task_id)
        assert task is not None
        assert task.task_id == pending_task.task_id


class TestEventPattern:
    """Test suite for EventPattern matching."""
    
    def test_event_pattern_matches_source_and_type(self):
        """Test basic event pattern matching."""
        pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
        )
        
        event = {
            "source": "aws.ec2",
            "detail-type": "EC2 Instance State-change Notification",
        }
        
        assert pattern.matches(event) is True
    
    def test_event_pattern_no_match_source(self):
        """Test event pattern doesn't match wrong source."""
        pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
        )
        
        event = {
            "source": "aws.s3",
            "detail-type": "EC2 Instance State-change Notification",
        }
        
        assert pattern.matches(event) is False
    
    def test_event_pattern_no_match_detail_type(self):
        """Test event pattern doesn't match wrong detail type."""
        pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
        )
        
        event = {
            "source": "aws.ec2",
            "detail-type": "EC2 Instance Launch",
        }
        
        assert pattern.matches(event) is False
    
    def test_event_pattern_with_resource_types(self):
        """Test event pattern matching with resource type filters."""
        pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
            resource_types=["instance"],
        )
        
        event = {
            "source": "aws.ec2",
            "detail-type": "EC2 Instance State-change Notification",
            "resources": ["arn:aws:ec2:us-east-1:123456789012:instance/i-1234567890abcdef0"],
        }
        
        assert pattern.matches(event) is True
    
    def test_event_pattern_resource_type_no_match(self):
        """Test event pattern doesn't match wrong resource type."""
        pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
            resource_types=["volume"],
        )
        
        event = {
            "source": "aws.ec2",
            "detail-type": "EC2 Instance State-change Notification",
            "resources": ["arn:aws:ec2:us-east-1:123456789012:instance/i-1234567890abcdef0"],
        }
        
        assert pattern.matches(event) is False
    
    def test_event_pattern_with_filters(self):
        """Test event pattern matching with additional filters."""
        pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
            filters={"region": "us-east-1"},
        )
        
        event = {
            "source": "aws.ec2",
            "detail-type": "EC2 Instance State-change Notification",
            "region": "us-east-1",
        }
        
        assert pattern.matches(event) is True
    
    def test_event_pattern_filter_no_match(self):
        """Test event pattern doesn't match wrong filter value."""
        pattern = EventPattern(
            source="aws.ec2",
            detail_type="EC2 Instance State-change Notification",
            filters={"region": "us-east-1"},
        )
        
        event = {
            "source": "aws.ec2",
            "detail-type": "EC2 Instance State-change Notification",
            "region": "us-west-2",
        }
        
        assert pattern.matches(event) is False
