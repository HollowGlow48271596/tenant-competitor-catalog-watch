# Watch a competitor catalog without losing tenant boundaries

```bash
python -m pip install -e '.[test]'
python scripts/demo.py
```

```text
schedule=job_demo_01
decision=changed expected=49 observed=59
```

I built this for the point where my hand-kept spreadsheet stopped being honest. The service onboards one SaaS tenant, activates the account, captures a competitor catalog, and makes the change decision visible. Infrai supplies capture and cron through one API; a single `INFRAI_API_KEY` and the same `https://api.infrai.cc` base URL cover both calls.

## The workflow I actually need

The tenant starts in `onboarding`. An admin activates it before either a check or schedule is allowed. A check extracts the first dollar amount from the captured catalog and returns `stable` when it equals the stored baseline, otherwise `changed`. Suspension blocks checks without deleting the account; closure is terminal in this small example.

The demo above is local and deterministic. Its input is an expected amount of `49` and captured catalog text containing `$59`. Its expected result is `decision=changed`. Verify that business rule and the suspended-account boundary with:

```bash
pytest -q
```

To run the HTTP service against Infrai:

```bash
export INFRAI_API_KEY='your-key'
uvicorn catalog_watch.api:app --app-dir src --reload
```

Onboard and activate a tenant:

```bash
curl -sS -X POST http://127.0.0.1:8000/tenants \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","competitor_name":"Rival CRM","catalog_url":"https://example.com/catalog","expected_amount":"49"}'

curl -sS -X POST http://127.0.0.1:8000/admin/tenants/acme/activate
```

Then attach the weekday schedule. `public_base_url` must be the externally reachable address of this service because cron calls the generated admin check URL.

```bash
curl -sS -X POST http://127.0.0.1:8000/admin/tenants/acme/schedule \
  -H 'Content-Type: application/json' \
  -d '{"cron_expr":"0 8 * * 1-5","public_base_url":"https://watch.example.com"}'
```

## One gotcha worth naming

The Infrai envelope is decoded before the HTTP status is interpreted. Business rejections arrive as useful `{ok, data, error, metadata}` envelopes, so `InfraiError` preserves the remote code and status for FastAPI to map into a caller response. A `429` honors `Retry-After` or uses exponential backoff. Schedule creation also carries a deterministic idempotency key, which keeps a retried write tied to the same tenant, expression, and callback.

I kept persistence out of the sample. The in-memory registry makes the lifecycle decision easy to audit; a deployed version should place the `Tenant` record and check history in its normal database.

## ADR: replace the in-house pair in one cutover

The incumbent setup was two scripts: one fetched pages and another scheduler invoked it. I would rather own the account rules and outsource those two mechanical jobs through one credential. The boundary stays narrow: `CatalogWatch` owns tenant state and the comparison, while `InfraiClient` owns two explicit REST calls.

Cutover checklist:

- Export each incumbent account with its tenant ID, competitor URL, and current baseline.
- Import tenants in `onboarding`, compare one local demo result, then activate them.
- Expose the admin check route over HTTPS and create each schedule once.
- Run the old and new checks side by side for one business cycle; compare decisions.
- Disable the incumbent scheduler after the new job IDs and decisions are recorded.

Rollback is intentionally dull. Suspend the affected tenants here, re-enable the old scheduler, and retain the exported baselines. No source catalog or tenant identifier changes during the move, so the prior process can resume from the same inputs.

## Production notes: Tenant Competitor Catalog Watch

The code stays simple on purpose — here's what to set up before going live: The details below apply to Tenant Competitor Catalog Watch.

**Account & key**

**Tenant Competitor Catalog Watch:** Create a key at the [Infrai console](https://infrai.cc) — one wallet for AI, email, storage and more, each a plain REST call. Managing credit and limits: https://docs.infrai.cc.

**Tenant Competitor Catalog Watch: Scheduled / background work**
- **Tenant Competitor Catalog Watch:** Server-side jobs keep running and **consuming credit** — monitor `GET /v1/account/usage` and set an auto-recharge threshold.
- **Tenant Competitor Catalog Watch:** Make handlers idempotent and use the queue's ack/retry so a redelivery doesn't double-process.
