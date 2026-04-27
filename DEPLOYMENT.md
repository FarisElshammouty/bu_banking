# ChaseGuard — 6-Month Cloud Deployment Plan

**Audience:** JPMorgan Chase engineering leadership & the ChaseGuard team.
**Scope:** Getting ChaseGuard from the post-demo (May 2026) codebase into
a regulated, production-hardened, multi-region deployment by the end of
Q4 2026.
**Guiding principle:** *Ship incrementally*. Every milestone delivers a
working system; no "big bang" cutover.

---

## 1. Target Architecture (End-state)

```
                                  ┌─────────────────────────┐
                                  │  Route 53 / CloudFront  │
                                  │  (global edge, WAF)     │
                                  └────────────┬────────────┘
                                               │
                     ┌─────────────────────────┼─────────────────────────┐
                     │                         │                         │
             ┌───────▼────────┐       ┌────────▼────────┐       ┌────────▼────────┐
             │ eu-west-2 (LON)│       │ eu-west-1 (DUB) │       │ us-east-1 (NVA) │
             │   PRIMARY      │       │   STANDBY       │       │   DR / analytics│
             └───────┬────────┘       └────────┬────────┘       └─────────────────┘
                     │
        ┌────────────┴───────────────┐
        │ ALB → EKS (3 AZ)           │
        │  ├ api-deployment (Django) │
        │  ├ celery-worker-deployment│
        │  ├ celery-beat-deployment  │
        │  └ frontend-deployment     │
        └────────────┬───────────────┘
                     │
        ┌────────────┴───────────────┐
        │ Data tier                  │
        │  ├ RDS PostgreSQL 16       │ (Multi-AZ, cross-region replica)
        │  ├ ElastiCache Redis 7    │ (cluster mode, 3 shards)
        │  └ S3 (statements, audit) │ (Glacier for >90-day audit logs)
        └────────────────────────────┘

 Observability: CloudWatch + OpenTelemetry → Grafana/Tempo/Loki
 Secrets: AWS Secrets Manager + IAM Roles for Service Accounts (IRSA)
 SBOM + container scan: Snyk / Trivy gated in CI
 Identity: Okta SSO for admin console; Cognito for customer sign-in
```

Rationale for AWS over GCP/Azure: JPMorgan's existing private-cloud
integration (Gaia), FedRAMP/PCI inheritance, and the UK-sovereign
`eu-west-2` region to satisfy UK-GDPR data residency.

---

## 2. Milestone Timeline

### Month 1 — Foundation & IaC (May → Jun)

**Goal:** codify the infra; no production traffic yet.

- Create three AWS accounts via AWS Organizations: `chaseguard-dev`,
  `chaseguard-staging`, `chaseguard-prod`. SCPs block public S3 + root
  user console login.
- Terraform modules (`modules/vpc`, `modules/eks`, `modules/rds`,
  `modules/redis`, `modules/alb`) — checked into
  `infrastructure/` with per-env `.tfvars`.
- GitHub Actions runners on self-hosted EKS node group (avoids exposing
  JPMC internal packages to public runners).
- Container images published to ECR with immutable tags (git SHA + SLSA
  provenance attestations).
- Bootstrap: dev cluster running the existing `docker-compose.yml`
  services as Helm charts (chart per service).

**Exit criteria:** `terraform apply` in dev recreates the whole stack
in under 40 minutes; a placeholder `/api/health/` responds from the ALB.

### Month 2 — Staging + Data Pipeline (Jun → Jul)

**Goal:** a JPMC-usable staging env with production-shaped data.

- Stand up staging in `eu-west-2`. RDS with `db.r6g.large`, storage
  encryption + automated backups (35-day PITR).
- Migrate seed data → anonymised production-shape data generator
  (500k users, 10M transactions) so perf testing is realistic.
- Django `settings_staging.py` reads every secret from Secrets Manager
  via `django-environ`. No secrets in env vars.
- Celery workers split by queue (`default`, `fraud`, `statements`,
  `notifications`) with per-queue autoscaling (KEDA on queue depth).
- Celery Beat singleton via `django-celery-beat` + DB-backed scheduler
  (prevents duplicate beats on restart).
- React frontend served from S3 + CloudFront with SRI hashes.

**Exit criteria:** a JPMC employee can sign into staging over SSO, run
a transfer, and observe the event in Grafana within <3 s.

### Month 3 — Security & Compliance Hardening (Jul → Aug)

**Goal:** everything a PCI-DSS / SOC 2 auditor will ask for.

- AWS WAF managed rule set + custom rules (SQLi, XSS, bot)
  attached to the ALB. Rate limit: 1000 req/5 min per IP.
- Shield Advanced subscription for DDoS protection.
- mTLS between the frontend and the API via AWS PrivateCA + pod
  certificates (cert-manager).
- TLS 1.3-only with strong cipher suite allowlist. HSTS preload
  submission.
- Field-level encryption at rest for PII columns using
  `django-encrypted-fields` + AWS KMS CMK per tenant. Keys rotated
  annually via automatic KMS rotation.
- VPC endpoints for S3, Secrets Manager, KMS, STS — no egress to
  those services traverses the public internet.
- Daily Trivy scan + Dependabot auto-PRs; critical CVEs block
  deploys.
- Annual penetration test contract signed; one test run this month
  against staging.
- Audit log export to S3 Object Lock (governance mode, 7-year
  retention) — matches FCA SYSC 9.1 evidence requirements.

**Exit criteria:** OWASP ZAP scan of staging finds zero high-severity
findings; pen-test report has been remediated and re-tested.

### Month 4 — Observability & SRE Readiness (Aug → Sep)

**Goal:** on-call engineers can diagnose production in minutes.

- OpenTelemetry SDK instrumentation added to every Django view
  (auto via `opentelemetry-django`) + manual spans around
  `select_for_update` transfer paths.
- Grafana dashboards: Golden Signals per service + a *Fraud Ops*
  board with false-positive rate, alert SLA, queue depth.
- SLOs defined:
  - Transfer latency p99 < 800 ms
  - Login availability 99.95 %
  - Fraud-scoring queue age p95 < 30 s
- Error budgets wired into deploy gates (Flagger).
- PagerDuty integration. Runbooks for 12 top alerts committed to
  `runbooks/` (login outage, DB failover, Redis eviction, webhook
  backlog, …).
- Chaos engineering: weekly GameDay in staging using `chaos-mesh` —
  kill pods, inject DB latency, blackhole Redis.

**Exit criteria:** a simulated "RDS primary down" chaos event is
detected, paged, failed-over, and resolved in < 10 min without code
changes.

### Month 5 — Performance, Multi-Region, and UAT (Sep → Oct)

**Goal:** production-grade performance + a viable DR plan.

- Load test campaign with k6: 5000 concurrent users sustained, 200
  TPS transfer peak. Identify and fix the top 3 bottlenecks
  (currently expected: transaction-history pagination, analytics
  aggregations, fraud rule evaluation).
- Read-replica for analytics + admin dashboard queries (cuts write
  load ~40 %).
- CloudFront in front of the static bundle with origin-shield in
  `eu-west-2`.
- Set up `eu-west-1` warm-standby region: RDS cross-region replica,
  S3 cross-region replication, ECR image replication. RTO target
  1 h, RPO 5 min.
- DR runbook + quarterly failover drill.
- UAT with ~50 JPMC employees using real(-ish) accounts. Track
  defects in Jira; burn down before production cutover.

**Exit criteria:** k6 run passes SLOs; a full cross-region failover
drill hits RTO/RPO targets.

### Month 6 — Production Cutover & Hypercare (Oct → Nov)

**Goal:** real customers, real money — safely.

- Week 1: Shadow traffic via AWS VPC Traffic Mirroring — the legacy
  sandbox still serves users, but every request is replayed
  async to ChaseGuard. Diff responses; fix mismatches.
- Week 2: Canary to 1 % of real customers (feature-flagged via
  LaunchDarkly). Monitor error budgets for 72 h.
- Week 3: 10 % → 50 % → 100 % rollout with one-hour gates and an
  automated rollback trigger (error-budget burn > 10× for 5 min).
- Week 4: Hypercare — dev team on call in addition to SRE.
  Post-mortem review of any incidents; update runbooks.

**Exit criteria:** zero P0 incidents during hypercare, customer
NPS ≥ baseline, and SLOs met for 2 consecutive weeks.

---

## 3. Environments & Data Policy

| Env       | Region    | Data                              | Access                  |
|-----------|-----------|-----------------------------------|-------------------------|
| dev       | eu-west-2 | Synthetic, seed_data              | All engineers           |
| staging   | eu-west-2 | Anonymised prod-shape             | Engineers + UAT         |
| prod      | eu-west-2 (active), eu-west-1 (warm-standby) | Real customer data     | On-call + auditors only |

PII never leaves `eu-west-2` except to the `eu-west-1` replica. No
US-region reads of customer data (GDPR Art. 45).

---

## 4. CI/CD Pipeline

```
 push → GitHub Actions:
   1. lint (ruff, eslint)
   2. unit tests (pytest + jest)           [parallel]
   3. mutation tests (mutmut, stryker)     [weekly, not blocking]
   4. container build (buildx, multi-arch)
   5. Trivy scan                           [blocking if CRITICAL]
   6. Push ECR image (immutable tag = git SHA)
   7. Terraform plan (infra PRs only)
   8. Deploy to dev → staging via ArgoCD (GitOps)
   9. Manual approval → prod canary via Flagger
```

Every deploy emits a CloudEvent to EventBridge with the SHA, author,
and JIRA ticket — feeds the audit trail.

---

## 5. Cost Estimate (monthly, steady state)

| Line                                 | Est. USD |
|--------------------------------------|----------|
| EKS control plane × 3 envs           |   216    |
| Node groups (m6g.large × 6, prod)    |   450    |
| RDS Multi-AZ (db.r6g.large, prod)    |   520    |
| RDS cross-region replica             |   260    |
| ElastiCache Redis cluster            |   180    |
| ALB + Shield Adv.                    |  3,075   |
| CloudFront + Route 53                |    90    |
| S3 + audit log Object Lock            |    65    |
| Secrets Manager + KMS                |    30    |
| CloudWatch + Tempo/Loki ingest        |   320    |
| Data transfer                        |   180    |
| **Prod total**                       | **~5,400** |
| Dev + staging                        |   ~900   |
| **Grand total**                      | **~6,300** |

Shield Advanced ($3k) dominates — cheaper tiers available if the
business accepts the trade-off.

---

## 6. Key Risks & Mitigations

| Risk                                        | Likelihood | Impact | Mitigation                                                        |
|---------------------------------------------|------------|--------|-------------------------------------------------------------------|
| PostgreSQL `SELECT FOR UPDATE` deadlock under load | Medium  | High   | Consistent lock ordering by account ID; add monitoring + autoscale workers |
| Celery Beat misfire after DB failover       | Medium     | Medium | DB-backed beat scheduler + idempotent tasks with unique-constraint guards |
| PII leaking via CSV export                  | Low        | High   | Server-side filter by user+role, export audit event, field-level encryption for stored PII |
| Model drift in ML fraud scorer              | Medium     | Medium | Shadow-score real transactions for 2 weeks before any rule change; weekly precision/recall dashboards |
| Redis eviction dropping rate-limit counters | Low        | Medium | Sized for 3× peak; critical limits fall back to DB-backed counters |
| Third-party dependency CVE (e.g. Django)    | High       | High   | Dependabot + pinned minor versions; 24-h SLA on critical CVEs    |
| Regulator audit request                     | Medium     | High   | Quarterly mock audit; S3 Object Lock already matches FCA retention |

---

## 7. Open Questions for Leadership

1. Do we need to join the **BACS Faster Payments** scheme directly, or
   call it via JPMC's existing rail? Answer changes the integration
   surface dramatically.
2. Is Shield Advanced mandatory or can we negotiate umbrella coverage
   under JPMC's master agreement?
3. Customer authentication: reuse **Chase Online OIDC** or stand up
   Cognito? Reuse simplifies UX but couples us to Chase release
   cycles.
4. Retention for audit logs: 7 years (UK FCA default) or 10 (bank
   policy)?
5. Target customer volume in year 1? That drives the RDS instance
   size + read-replica decisions.

---

*Document owner:* ChaseGuard team lead
*Last updated:* 23 April 2026
*Next review:* Monthly, first Monday, until go-live
