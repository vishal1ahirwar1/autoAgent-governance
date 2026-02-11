"""Unit tests for Resource Discovery Engine."""

import pytest
from datetime import datetime, timedelta

from governance_agent.discovery import (
    ResourceDiscoveryEngine,
    ResourceInventory,
    ResourceFilters,
)
from governance_agent.models.resource import (
    AWSResource,
    ResourceType,
    ResourceState,
)


@pytest.mark.unit
class TestResourceInventory:
    """Tests for ResourceInventory class."""
    
    def test_add_and_get_resource(self):
        """Test adding and retrieving a resource."""
        inventory = ResourceInventory()
        resource = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
        )
        
        inventory.add(resource)
        retrieved = inventory.get("i-123")
        
        assert retrieved is not None
        assert retrieved.resource_id == "i-123"
        assert retrieved.state == ResourceState.RUNNING
    
    def test_remove_resource(self):
        """Test removing a resource from inventory."""
        inventory = ResourceInventory()
        resource = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        inventory.add(resource)
        assert inventory.get("i-123") is not None
        
        success = inventory.remove("i-123")
        assert success is True
        assert inventory.get("i-123") is None
    
    def test_remove_nonexistent_resource(self):
        """Test removing a resource that doesn't exist."""
        inventory = ResourceInventory()
        success = inventory.remove("i-nonexistent")
        assert success is False
    
    def test_get_all_resources(self):
        """Test retrieving all resources."""
        inventory = ResourceInventory()
        
        resources = [
            AWSResource(
                resource_id=f"i-{i}",
                resource_type=ResourceType.EC2_INSTANCE,
                region="us-east-1",
                account_id="123456789012",
            )
            for i in range(3)
        ]
        
        for resource in resources:
            inventory.add(resource)
        
        all_resources = inventory.get_all()
        assert len(all_resources) == 3
    
    def test_filter_by_resource_type(self):
        """Test filtering resources by type."""
        inventory = ResourceInventory()
        
        inventory.add(AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        ))
        inventory.add(AWSResource(
            resource_id="bucket-456",
            resource_type=ResourceType.S3_BUCKET,
            region="us-east-1",
            account_id="123456789012",
        ))
        
        filters = ResourceFilters(resource_types=[ResourceType.EC2_INSTANCE])
        filtered = inventory.filter(filters)
        
        assert len(filtered) == 1
        assert filtered[0].resource_id == "i-123"
    
    def test_filter_by_region(self):
        """Test filtering resources by region."""
        inventory = ResourceInventory()
        
        inventory.add(AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        ))
        inventory.add(AWSResource(
            resource_id="i-456",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-west-2",
            account_id="123456789012",
        ))
        
        filters = ResourceFilters(regions=["us-west-2"])
        filtered = inventory.filter(filters)
        
        assert len(filtered) == 1
        assert filtered[0].resource_id == "i-456"
    
    def test_filter_by_tags(self):
        """Test filtering resources by tags."""
        inventory = ResourceInventory()
        
        inventory.add(AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "production", "Team": "backend"},
        ))
        inventory.add(AWSResource(
            resource_id="i-456",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "development"},
        ))
        
        filters = ResourceFilters(tags={"Environment": "production"})
        filtered = inventory.filter(filters)
        
        assert len(filtered) == 1
        assert filtered[0].resource_id == "i-123"
    
    def test_filter_multiple_criteria(self):
        """Test filtering with multiple criteria."""
        inventory = ResourceInventory()
        
        inventory.add(AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "production"},
        ))
        inventory.add(AWSResource(
            resource_id="i-456",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-west-2",
            account_id="123456789012",
            tags={"Environment": "production"},
        ))
        inventory.add(AWSResource(
            resource_id="bucket-789",
            resource_type=ResourceType.S3_BUCKET,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "production"},
        ))
        
        filters = ResourceFilters(
            resource_types=[ResourceType.EC2_INSTANCE],
            regions=["us-east-1"],
            tags={"Environment": "production"},
        )
        filtered = inventory.filter(filters)
        
        assert len(filtered) == 1
        assert filtered[0].resource_id == "i-123"


@pytest.mark.unit
class TestResourceDiscoveryEngine:
    """Tests for ResourceDiscoveryEngine class."""
    
    def test_update_resource_state(self):
        """Test updating resource state."""
        engine = ResourceDiscoveryEngine()
        resource = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
        )
        
        # Add resource to inventory
        engine.add_or_update_resource(resource)
        
        # Update state
        engine.update_resource_state("i-123", ResourceState.STOPPED)
        
        # Verify state was updated
        updated = engine.get_resource_inventory().get("i-123")
        assert updated.state == ResourceState.STOPPED
    
    def test_update_nonexistent_resource_state(self):
        """Test updating state of a resource that doesn't exist."""
        engine = ResourceDiscoveryEngine()
        
        with pytest.raises(ValueError, match="not found in inventory"):
            engine.update_resource_state("i-nonexistent", ResourceState.STOPPED)
    
    def test_remove_resource(self):
        """Test removing a resource."""
        engine = ResourceDiscoveryEngine()
        resource = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        # Add resource
        engine.add_or_update_resource(resource)
        assert engine.get_resource_inventory().get("i-123") is not None
        
        # Remove resource
        engine.remove_resource("i-123")
        assert engine.get_resource_inventory().get("i-123") is None
    
    def test_remove_nonexistent_resource(self):
        """Test removing a resource that doesn't exist."""
        engine = ResourceDiscoveryEngine()
        
        with pytest.raises(ValueError, match="not found in inventory"):
            engine.remove_resource("i-nonexistent")
    
    def test_add_new_resource(self):
        """Test adding a new resource."""
        engine = ResourceDiscoveryEngine()
        resource = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        )
        
        is_update = engine.add_or_update_resource(resource)
        
        assert is_update is False  # New resource
        assert engine.get_resource_inventory().get("i-123") is not None
    
    def test_update_existing_resource(self):
        """Test updating an existing resource."""
        engine = ResourceDiscoveryEngine()
        
        # Add initial resource
        resource1 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
            tags={"Environment": "dev"},
        )
        engine.add_or_update_resource(resource1)
        
        # Update with new state
        resource2 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.STOPPED,
            tags={"Environment": "dev"},
        )
        is_update = engine.add_or_update_resource(resource2)
        
        assert is_update is True  # Existing resource
        updated = engine.get_resource_inventory().get("i-123")
        assert updated.state == ResourceState.STOPPED
    
    def test_detect_state_change(self):
        """Test that state changes are detected."""
        engine = ResourceDiscoveryEngine()
        
        # Add resource with initial state
        resource1 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
        )
        engine.add_or_update_resource(resource1)
        original_last_checked = resource1.last_checked
        
        # Update with different state
        resource2 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.STOPPED,
        )
        engine.add_or_update_resource(resource2)
        
        # Verify change was detected and last_checked was updated
        updated = engine.get_resource_inventory().get("i-123")
        assert updated.state == ResourceState.STOPPED
        assert updated.last_checked >= original_last_checked
    
    def test_detect_tag_change(self):
        """Test that tag changes are detected."""
        engine = ResourceDiscoveryEngine()
        
        # Add resource with initial tags
        resource1 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "dev"},
        )
        engine.add_or_update_resource(resource1)
        
        # Update with different tags
        resource2 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            tags={"Environment": "prod"},
        )
        engine.add_or_update_resource(resource2)
        
        # Verify change was detected
        updated = engine.get_resource_inventory().get("i-123")
        assert updated.tags["Environment"] == "prod"
    
    def test_no_change_detection(self):
        """Test that no changes are detected when resource is identical."""
        engine = ResourceDiscoveryEngine()
        
        # Add resource
        resource1 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
            tags={"Environment": "dev"},
        )
        engine.add_or_update_resource(resource1)
        original_last_checked = resource1.last_checked
        
        # Update with identical resource
        resource2 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
            tags={"Environment": "dev"},
        )
        engine.add_or_update_resource(resource2)
        
        # Verify last_checked was not updated (no changes)
        updated = engine.get_resource_inventory().get("i-123")
        assert updated.last_checked == original_last_checked
    
    def test_preserve_discovered_at_on_update(self):
        """Test that discovered_at timestamp is preserved on updates."""
        engine = ResourceDiscoveryEngine()
        
        # Add resource with specific discovered_at time
        past_time = datetime.utcnow() - timedelta(hours=1)
        resource1 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.RUNNING,
            discovered_at=past_time,
        )
        engine.add_or_update_resource(resource1)
        
        # Update resource
        resource2 = AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
            state=ResourceState.STOPPED,
        )
        engine.add_or_update_resource(resource2)
        
        # Verify discovered_at was preserved
        updated = engine.get_resource_inventory().get("i-123")
        assert updated.discovered_at == past_time
    
    def test_get_resource_inventory(self):
        """Test getting the resource inventory."""
        engine = ResourceDiscoveryEngine()
        inventory = engine.get_resource_inventory()
        
        assert isinstance(inventory, ResourceInventory)
        assert len(inventory.get_all()) == 0
    
    def test_discover_resources_with_filters(self):
        """Test discovering resources with filters."""
        engine = ResourceDiscoveryEngine()
        
        # Add some resources
        engine.add_or_update_resource(AWSResource(
            resource_id="i-123",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            account_id="123456789012",
        ))
        engine.add_or_update_resource(AWSResource(
            resource_id="bucket-456",
            resource_type=ResourceType.S3_BUCKET,
            region="us-east-1",
            account_id="123456789012",
        ))
        
        # Discover with filters
        filters = ResourceFilters(resource_types=[ResourceType.EC2_INSTANCE])
        discovered = engine.discover_resources(filters)
        
        assert len(discovered) == 1
        assert discovered[0].resource_id == "i-123"
