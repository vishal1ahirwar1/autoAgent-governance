"""Resource Discovery Engine for AWS Governance Agent."""

from datetime import datetime
from typing import Dict, List, Optional, Set
from collections import defaultdict

from governance_agent.models.resource import AWSResource, ResourceState, ResourceType


class ResourceFilters:
    """Filters for resource discovery queries."""
    
    def __init__(
        self,
        resource_types: Optional[List[ResourceType]] = None,
        regions: Optional[List[str]] = None,
        account_ids: Optional[List[str]] = None,
        tags: Optional[Dict[str, str]] = None,
    ):
        self.resource_types = resource_types or []
        self.regions = regions or []
        self.account_ids = account_ids or []
        self.tags = tags or {}


class ResourceInventory:
    """In-memory inventory of discovered AWS resources."""
    
    def __init__(self):
        self._resources: Dict[str, AWSResource] = {}
        self._resources_by_type: Dict[ResourceType, Set[str]] = defaultdict(set)
        self._resources_by_region: Dict[str, Set[str]] = defaultdict(set)
        self._resources_by_account: Dict[str, Set[str]] = defaultdict(set)
    
    def add(self, resource: AWSResource) -> None:
        """Add a resource to the inventory."""
        self._resources[resource.resource_id] = resource
        self._resources_by_type[resource.resource_type].add(resource.resource_id)
        self._resources_by_region[resource.region].add(resource.resource_id)
        self._resources_by_account[resource.account_id].add(resource.resource_id)
    
    def get(self, resource_id: str) -> Optional[AWSResource]:
        """Get a resource by ID."""
        return self._resources.get(resource_id)
    
    def remove(self, resource_id: str) -> bool:
        """Remove a resource from the inventory."""
        resource = self._resources.get(resource_id)
        if not resource:
            return False
        
        # Remove from main storage
        del self._resources[resource_id]
        
        # Remove from indexes
        self._resources_by_type[resource.resource_type].discard(resource_id)
        self._resources_by_region[resource.region].discard(resource_id)
        self._resources_by_account[resource.account_id].discard(resource_id)
        
        return True
    
    def get_all(self) -> List[AWSResource]:
        """Get all resources in the inventory."""
        return list(self._resources.values())
    
    def filter(self, filters: ResourceFilters) -> List[AWSResource]:
        """Filter resources based on criteria."""
        # Start with all resource IDs
        matching_ids = set(self._resources.keys())
        
        # Apply resource type filter
        if filters.resource_types:
            type_matches = set()
            for resource_type in filters.resource_types:
                type_matches.update(self._resources_by_type.get(resource_type, set()))
            matching_ids &= type_matches
        
        # Apply region filter
        if filters.regions:
            region_matches = set()
            for region in filters.regions:
                region_matches.update(self._resources_by_region.get(region, set()))
            matching_ids &= region_matches
        
        # Apply account filter
        if filters.account_ids:
            account_matches = set()
            for account_id in filters.account_ids:
                account_matches.update(self._resources_by_account.get(account_id, set()))
            matching_ids &= account_matches
        
        # Apply tag filter
        if filters.tags:
            tag_matches = set()
            for resource_id in matching_ids:
                resource = self._resources[resource_id]
                if all(resource.tags.get(k) == v for k, v in filters.tags.items()):
                    tag_matches.add(resource_id)
            matching_ids &= tag_matches
        
        return [self._resources[rid] for rid in matching_ids]


class ResourceDiscoveryEngine:
    """Engine for discovering and tracking AWS resources."""
    
    def __init__(self):
        self._inventory = ResourceInventory()
    
    def discover_resources(self, filters: ResourceFilters) -> List[AWSResource]:
        """
        Discover AWS resources based on filters.
        
        Note: This is a placeholder implementation. In production, this would
        use boto3 to query AWS APIs for actual resources.
        """
        # This would integrate with AWS SDK (boto3) in production
        # For now, return filtered resources from inventory
        return self._inventory.filter(filters)
    
    def get_resource_inventory(self) -> ResourceInventory:
        """Get the current resource inventory."""
        return self._inventory
    
    def update_resource_state(self, resource_id: str, state: ResourceState) -> None:
        """
        Update the state of a resource in the inventory.
        
        Args:
            resource_id: The ID of the resource to update
            state: The new state for the resource
        
        Raises:
            ValueError: If the resource is not found in the inventory
        """
        resource = self._inventory.get(resource_id)
        if not resource:
            raise ValueError(f"Resource {resource_id} not found in inventory")
        
        # Detect if state has changed
        old_state = resource.state
        if old_state != state:
            # Update the resource state
            resource.state = state
            resource.last_checked = datetime.utcnow()
            
            # Re-add to inventory to update indexes if needed
            self._inventory.add(resource)
    
    def remove_resource(self, resource_id: str) -> None:
        """
        Remove a resource from the inventory.
        
        Args:
            resource_id: The ID of the resource to remove
        
        Raises:
            ValueError: If the resource is not found in the inventory
        """
        success = self._inventory.remove(resource_id)
        if not success:
            raise ValueError(f"Resource {resource_id} not found in inventory")
    
    def add_or_update_resource(self, resource: AWSResource) -> bool:
        """
        Add a new resource or update an existing one in the inventory.
        
        Args:
            resource: The resource to add or update
        
        Returns:
            True if the resource was updated (already existed), False if it was newly added
        """
        existing = self._inventory.get(resource.resource_id)
        
        if existing:
            # Resource exists - check for changes
            has_changes = self._detect_changes(existing, resource)
            
            if has_changes:
                # Update last_checked timestamp
                resource.last_checked = datetime.utcnow()
                # Keep original discovered_at timestamp
                resource.discovered_at = existing.discovered_at
                # Update in inventory
                self._inventory.add(resource)
            
            return True
        else:
            # New resource - add to inventory
            self._inventory.add(resource)
            return False
    
    def _detect_changes(self, old_resource: AWSResource, new_resource: AWSResource) -> bool:
        """
        Detect if a resource has changed.
        
        Args:
            old_resource: The existing resource
            new_resource: The new resource data
        
        Returns:
            True if changes were detected, False otherwise
        """
        # Check for state changes
        if old_resource.state != new_resource.state:
            return True
        
        # Check for tag changes
        if old_resource.tags != new_resource.tags:
            return True
        
        # Check for region changes (shouldn't happen, but check anyway)
        if old_resource.region != new_resource.region:
            return True
        
        # Check for account changes (shouldn't happen, but check anyway)
        if old_resource.account_id != new_resource.account_id:
            return True
        
        return False
