from decimal import Decimal

import pytest

from catalog_watch.tenant_service import CatalogWatch, LifecycleConflict


class RecordedBackend:
    def __init__(self, document: str = "Business plan: $79 monthly") -> None:
        self.document = document
        self.schedule_call: tuple[str, str, str] | None = None

    def scrape(self, url: str) -> dict[str, object]:
        return {"markdown": self.document, "url": url}

    def create_schedule(self, cron_expr: str, task: str, request_key: str) -> str:
        self.schedule_call = (cron_expr, task, request_key)
        return "job_42"


def test_active_tenant_detects_catalog_change_and_gets_a_schedule() -> None:
    backend = RecordedBackend()
    watch = CatalogWatch(backend)
    watch.onboard("northwind", "Rival Desk", "https://rival.test/plans", Decimal("69"))
    watch.activate("northwind")

    tenant = watch.schedule("northwind", "0 6 * * 1-5", "https://watch.test/")
    result = watch.run_check("northwind")

    assert tenant.schedule_job == "job_42"
    assert backend.schedule_call is not None
    assert backend.schedule_call[1] == "https://watch.test/admin/tenants/northwind/checks"
    assert len(backend.schedule_call[2]) == 64
    assert result.observed_amount == Decimal("79")
    assert result.decision == "changed"


def test_suspended_tenant_cannot_run_a_check() -> None:
    watch = CatalogWatch(RecordedBackend())
    watch.onboard("northwind", "Rival Desk", "https://rival.test/plans", Decimal("69"))
    watch.activate("northwind")
    watch.suspend("northwind")

    with pytest.raises(LifecycleConflict, match="active tenant"):
        watch.run_check("northwind")
