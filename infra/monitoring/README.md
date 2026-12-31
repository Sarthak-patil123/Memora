# Operator dashboard

Apply Alembic 0014 before starting updated services. Project owners open **Projects → Background jobs → Operations**. Use Trace job to compare the request ID with the publication and worker attempt. For an ordinary job, compare the API submission X-Request-ID against the trace. A closed delivery can also mean cancellation. Verify terminal state and worker attempts before assuming success.

## Collection

- The API process endpoint /internal/metrics requires a separate MEMORA_METRICS_TOKEN of at least 32 characters. Load a randomly generated value through the deployment secret manager. It defaults off. A missing or rejected credential returns 404. Keep the endpoint private behind TLS. No project or user session token belongs here.
- Project readings use GET /api/v1/orgs/{org}/projects/{project}/jobs/metrics with a current authorized operator access token. This token is distinct from the process secret. Use an approved, rotating credentials file. Do not store refresh cookies, real tokens or tenant identifiers in the repository.
- Copy prometheus.example.yml to a private deployment location. Replace the TLS target and project route placeholders. Supply the two credential files, validate with promtool, and provision alerts.yml. The example targets one authorized project. Keep separate project collection and dashboard access isolated. Never attach tenant IDs or raw URLs as metric labels.
- Import dashboard.json into a restricted Grafana instance with Prometheus datasource UID memora. Stage histograms cover the scraped API process only. Worker execution usage comes from durable project records. Counters reset with the process and ledger balances follow database accounting periods.
- Configure an approved notification receiver in staging and test both firing and resolved notifications. No external receiver is configured by this repository. The templates do not deploy a monitoring stack.

## Response and recovery

Run `python3 infra/monitoring/check_delivery.py` with promtool, prometheus and prometheus-alertmanager on PATH and the packaged Alertmanager templates available. The drill validates a temporary copy of the example with dummy authorization files. Only the synthetic loopback target is scraped. A queue age of 301 seconds must produce a firing webhook, followed by a resolved webhook when age returns to zero. Each delivery has a 45 second deadline.

Run `promtool test rules alerts.test.yml` from infra/monitoring for the queue threshold and unknown usage transitions. MemoraUnknownUsage corresponds to the dashboard check_meter alert. Confirm the affected operation and held reservation before retrying. A resolved notification alone does not establish successful provider reconciliation.

1. On a scrape failure check the target, certificate and authorization before interpreting absent data as recovery.
2. If an unsent publication is over five minutes late, check dispatcher connectivity, broker availability, failed publishes and current leases. A queued job older than five minutes also warrants checking worker capacity. Queued age is measured from initial job creation and includes retries.
3. Inspect the attempt timeline and scheduled repair task. Restore connectivity and let normal fenced delivery resume. Do not modify production timestamps or blindly replay a provider call.
4. For a paused job with unknown usage preserve the reservation. Reconcile with the authorized provider record before any resubmission. Check the current monthly budget separately for simulation and paid work.
5. Confirm a successful terminal state, one logical effect, cleared backlog and resolved alert. Record timings without prompts or personal data. Escalate persistent delays and failed notification delivery.

For local regression run the backend tests for operations, extraction, telemetry, broker loss, browser session and ten readers. Only the disposable database fixtures simulate overdue events. Chrome exercises dashboard presentation and cancellation. The separate API drill drains an overdue event through normal dispatch and worker completion.
