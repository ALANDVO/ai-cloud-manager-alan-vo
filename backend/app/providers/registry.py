import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone

from app.providers.aws import AWSProvider
from app.providers.gcp import GCPProvider
from app.providers.azure import AzureProvider
from app.config import settings

logger = logging.getLogger(__name__)


class ProviderRegistry:

    def __init__(self):
        self.providers = {}
        self._init_providers()

    def _init_providers(self):
        aws_configured = bool(settings.aws_access_key_id and settings.aws_secret_access_key)
        gcp_configured = bool(settings.gcp_project_id and settings.gcp_service_account_email)
        azure_configured = bool(settings.azure_client_id and settings.azure_client_secret and settings.azure_tenant_id)

        aws_creds = {
            "aws_access_key_id": settings.aws_access_key_id,
            "aws_secret_access_key": settings.aws_secret_access_key,
            "aws_default_region": settings.aws_default_region,
            "configured": aws_configured,
        }
        gcp_creds = {
            "gcp_project_id": settings.gcp_project_id,
            "gcp_service_account_email": settings.gcp_service_account_email,
            "configured": gcp_configured,
        }
        azure_creds = {
            "azure_client_id": settings.azure_client_id,
            "azure_client_secret": settings.azure_client_secret,
            "azure_tenant_id": settings.azure_tenant_id,
            "azure_subscription_id": settings.azure_subscription_id,
            "configured": azure_configured,
        }

        self.providers["aws"] = AWSProvider(aws_creds)
        self.providers["gcp"] = GCPProvider(gcp_creds)
        self.providers["azure"] = AzureProvider(azure_creds)
        logger.info("Registered %d cloud providers (aws=%s, gcp=%s, azure=%s)",
                    len(self.providers), aws_configured, gcp_configured, azure_configured)

    def get_provider(self, name: str):
        return self.providers.get(name)

    def get_all_resources(self, provider: Optional[str] = None,
                          resource_type: Optional[str] = None,
                          limit: int = 200) -> List[Dict[str, Any]]:
        resources = []
        providers = [self.providers[p] for p in (provider,) if p in self.providers] if provider else self.providers.values()
        for p in providers:
            resources.extend(p.list_resources(resource_type))
        return resources[:limit]

    def get_all_costs(self, days: int = 30) -> List[Dict[str, Any]]:
        costs = []
        for p in self.providers.values():
            costs.extend(p.get_cost_data(days))
        return costs

    def get_all_security(self) -> List[Dict[str, Any]]:
        configs = []
        for p in self.providers.values():
            configs.append(p.get_security_config())
        return configs

    def get_utilization(self) -> Dict[str, Any]:
        total_resources = 0
        total_cpu = 0.0
        total_memory = 0.0
        total_storage = 0.0
        provider_count = 0
        by_provider = {}
        for p in self.providers.values():
            u = p.get_utilization()
            provider_name = u.get("provider", "unknown")
            total_cpu += u.get("cpu", 0)
            total_memory += u.get("memory", 0)
            total_storage += u.get("storage", 0)
            total_resources += u.get("resources", 0)
            provider_count += 1
            by_provider[provider_name] = {
                "cpu": round(u.get("cpu", 0), 2),
                "memory": round(u.get("memory", 0), 2),
                "storage": round(u.get("storage", 0), 2),
                "resources": u.get("resources", 0),
            }
        return {
            "avg_cpu": round(total_cpu / max(provider_count, 1), 2),
            "avg_memory": round(total_memory / max(provider_count, 1), 2),
            "avg_storage": round(total_storage / max(provider_count, 1), 2),
            "total_resources": total_resources,
            "by_provider": by_provider,
        }

    def get_tenants(self) -> List[Dict[str, Any]]:
        return self._tenants

    def create_tenant(self, tenant) -> Dict[str, Any]:
        import uuid
        tid = f"tenant-{uuid.uuid4().hex[:8]}"
        record = {
            "id": tid,
            "name": tenant.name,
            "email": tenant.email,
            "providers": tenant.providers,
            "cost_budget_monthly": tenant.cost_budget_monthly,
            "status": "active",
            "created_at": datetime.now(timezone.utc),
        }
        self._tenants.append(record)
        return record

    def get_tenant(self, tenant_id: str) -> Optional[Dict]:
        for t in self._tenants:
            if t["id"] == tenant_id:
                return t
        return None

    def update_tenant(self, tenant_id: str, update) -> Optional[Dict]:
        t = self.get_tenant(tenant_id)
        if not t:
            return None
        for k, v in update.model_dump(exclude_unset=True).items():
            t[k] = v
        return t

    _tenants = [
        {
            "id": "tenant-default",
            "name": "Default Tenant",
            "email": "admin@example.com",
            "providers": ["aws", "gcp", "azure"],
            "cost_budget_monthly": 5000.0,
            "status": "active",
            "created_at": datetime.now(timezone.utc),
        }
    ]

    def get_tenant_connections(
        self, tenant_id: str, provider: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        # Get tenant cloud provider connections
        # tenant_id: The tenant identifier
        # provider: Optional filter to get connections for a specific provider.
        #   If specified, only connections matching this provider name are returned.
        # Returns empty list if the provider filter does not match any of the
        # tenant's configured providers.
        tenant = self.get_tenant(tenant_id)
        if not tenant:
            return []
        connections = []
        for provider_name in tenant.get("providers", []):
            # Filter by specific provider if requested
            if provider is not None and provider_name != provider:
                continue
            provider_obj = self.get_provider(provider_name)
            configured = provider_obj.is_configured() if provider_obj else False
            connections.append({
                "provider": provider_name,
                "status": "connected" if configured else "pending",
                "account": f"{provider_name}-{tenant_id}",
                "last_sync": datetime.now(timezone.utc).isoformat()
            })
        # Sort connections by provider name for consistent ordering
        connections.sort(key=lambda c: c["provider"])
        return connections
provider_registry = ProviderRegistry()
