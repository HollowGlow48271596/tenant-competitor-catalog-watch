"""Account lifecycle and catalog-change decisions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Any


class TenantState(StrEnum):
    ONBOARDING = "onboarding"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    CLOSED = "closed"


@dataclass
class Tenant:
    tenant_id: str
    competitor_name: str
    catalog_url: str
    expected_amount: Decimal
    state: TenantState = TenantState.ONBOARDING
    schedule_job: str | None = None


@dataclass(frozen=True)
class CheckResult:
    tenant_id: str
    competitor_name: str
    expected_amount: Decimal
    observed_amount: Decimal
    decision: str


class LifecycleConflict(ValueError):
    pass


class CatalogWatch:
    def __init__(self, backend: Any) -> None:
        self._backend = backend
        self._tenants: dict[str, Tenant] = {}

    def onboard(
        self,
        tenant_id: str,
        competitor_name: str,
        catalog_url: str,
        expected_amount: Decimal,
    ) -> Tenant:
        if tenant_id in self._tenants:
            raise LifecycleConflict("tenant already exists")
        tenant = Tenant(tenant_id, competitor_name, catalog_url, expected_amount)
        self._tenants[tenant_id] = tenant
        return tenant

    def activate(self, tenant_id: str) -> Tenant:
        tenant = self.get(tenant_id)
        if tenant.state is not TenantState.ONBOARDING:
            raise LifecycleConflict("only onboarding tenants can activate")
        tenant.state = TenantState.ACTIVE
        return tenant

    def suspend(self, tenant_id: str) -> Tenant:
        tenant = self.get(tenant_id)
        if tenant.state is not TenantState.ACTIVE:
            raise LifecycleConflict("only active tenants can suspend")
        tenant.state = TenantState.SUSPENDED
        return tenant

    def close(self, tenant_id: str) -> Tenant:
        tenant = self.get(tenant_id)
        if tenant.state is TenantState.CLOSED:
            raise LifecycleConflict("tenant is already closed")
        tenant.state = TenantState.CLOSED
        return tenant

    def get(self, tenant_id: str) -> Tenant:
        try:
            return self._tenants[tenant_id]
        except KeyError as exc:
            raise KeyError("tenant not found") from exc

    def schedule(self, tenant_id: str, cron_expr: str, public_base_url: str) -> Tenant:
        tenant = self._active(tenant_id)
        task = f"{public_base_url.rstrip('/')}/admin/tenants/{tenant_id}/checks"
        request_key = sha256(f"{tenant_id}:{cron_expr}:{task}".encode()).hexdigest()
        tenant.schedule_job = self._backend.create_schedule(cron_expr, task, request_key)
        return tenant

    def run_check(self, tenant_id: str) -> CheckResult:
        tenant = self._active(tenant_id)
        document = self._backend.scrape(tenant.catalog_url)
        observed = self._first_amount(self._document_text(document))
        decision = "stable" if observed == tenant.expected_amount else "changed"
        return CheckResult(
            tenant_id=tenant.tenant_id,
            competitor_name=tenant.competitor_name,
            expected_amount=tenant.expected_amount,
            observed_amount=observed,
            decision=decision,
        )

    def _active(self, tenant_id: str) -> Tenant:
        tenant = self.get(tenant_id)
        if tenant.state is not TenantState.ACTIVE:
            raise LifecycleConflict("operation requires an active tenant")
        return tenant

    @staticmethod
    def _document_text(document: dict[str, object]) -> str:
        for key in ("markdown", "content", "text"):
            value = document.get(key)
            if isinstance(value, str):
                return value
        return " ".join(str(value) for value in document.values())

    @staticmethod
    def _first_amount(document: str) -> Decimal:
        match = re.search(r"\$\s*([0-9]+(?:\.[0-9]{1,2})?)", document)
        if not match:
            raise ValueError("catalog page contains no dollar amount")
        return Decimal(match.group(1))
