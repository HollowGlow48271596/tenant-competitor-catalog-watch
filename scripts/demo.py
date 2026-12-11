"""Run the business workflow without starting an HTTP server."""

from decimal import Decimal

from catalog_watch.tenant_service import CatalogWatch


class DemoBackend:
    def scrape(self, url: str) -> dict[str, object]:
        return {"markdown": "Team plan catalog amount: $59", "source": url}

    def create_schedule(self, cron_expr: str, task: str, request_key: str) -> str:
        return "job_demo_01"


watch = CatalogWatch(DemoBackend())
watch.onboard("acme", "Rival CRM", "https://example.com/catalog", Decimal("49"))
watch.activate("acme")
tenant = watch.schedule("acme", "0 8 * * *", "https://watch.example.com")
result = watch.run_check("acme")

print(f"schedule={tenant.schedule_job}")
print(f"decision={result.decision} expected={result.expected_amount} observed={result.observed_amount}")
