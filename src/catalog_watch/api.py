"""FastAPI boundary for tenant and administrator operations."""

from __future__ import annotations

import os
from decimal import Decimal
from collections.abc import Callable
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import AnyHttpUrl, BaseModel, Field

from .infrai_client import InfraiClient, InfraiError
from .tenant_service import CatalogWatch, LifecycleConflict, Tenant, TenantState


class OnboardTenant(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=64)
    competitor_name: str = Field(min_length=1, max_length=120)
    catalog_url: AnyHttpUrl
    expected_amount: Decimal = Field(gt=0)


class ScheduleChecks(BaseModel):
    cron_expr: str = Field(min_length=5, max_length=80)
    public_base_url: AnyHttpUrl


class TenantView(BaseModel):
    tenant_id: str
    competitor_name: str
    catalog_url: str
    expected_amount: Decimal
    state: TenantState
    schedule_job: str | None


class CheckView(BaseModel):
    tenant_id: str
    competitor_name: str
    expected_amount: Decimal
    observed_amount: Decimal
    decision: Literal["stable", "changed"]


def _view(tenant: Tenant) -> TenantView:
    return TenantView(
        tenant_id=tenant.tenant_id,
        competitor_name=tenant.competitor_name,
        catalog_url=tenant.catalog_url,
        expected_amount=tenant.expected_amount,
        state=tenant.state,
        schedule_job=tenant.schedule_job,
    )


def create_app(service: CatalogWatch | None = None) -> FastAPI:
    watch = service or CatalogWatch(InfraiClient())
    app = FastAPI(title="Competitor Catalog Watch")

    @app.post("/tenants", response_model=TenantView, status_code=201)
    def onboard(body: OnboardTenant) -> TenantView:
        try:
            return _view(
                watch.onboard(
                    body.tenant_id,
                    body.competitor_name,
                    str(body.catalog_url),
                    body.expected_amount,
                )
            )
        except LifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/admin/tenants/{tenant_id}/activate", response_model=TenantView)
    def activate(tenant_id: str) -> TenantView:
        return _run_lifecycle(lambda: watch.activate(tenant_id))

    @app.post("/admin/tenants/{tenant_id}/suspend", response_model=TenantView)
    def suspend(tenant_id: str) -> TenantView:
        return _run_lifecycle(lambda: watch.suspend(tenant_id))

    @app.delete("/admin/tenants/{tenant_id}", response_model=TenantView)
    def close(tenant_id: str) -> TenantView:
        return _run_lifecycle(lambda: watch.close(tenant_id))

    @app.post("/admin/tenants/{tenant_id}/schedule", response_model=TenantView)
    def schedule(tenant_id: str, body: ScheduleChecks) -> TenantView:
        return _run_lifecycle(
            lambda: watch.schedule(tenant_id, body.cron_expr, str(body.public_base_url))
        )

    @app.post("/admin/tenants/{tenant_id}/checks", response_model=CheckView)
    def run_check(tenant_id: str) -> CheckView:
        try:
            return CheckView.model_validate(watch.run_check(tenant_id), from_attributes=True)
        except (LifecycleConflict, KeyError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except InfraiError as exc:
            status = exc.status_code if 400 <= exc.status_code < 500 else 502
            raise HTTPException(status_code=status, detail={"code": exc.code}) from exc

    def _run_lifecycle(operation: Callable[[], Tenant]) -> TenantView:
        try:
            return _view(operation())
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except LifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except InfraiError as exc:
            status = exc.status_code if 400 <= exc.status_code < 500 else 502
            raise HTTPException(status_code=status, detail={"code": exc.code}) from exc

    return app


app = create_app() if os.getenv("INFRAI_API_KEY") else FastAPI(title="Competitor Catalog Watch")
