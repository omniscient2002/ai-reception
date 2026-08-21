# 35. Deployment · 36. CI/CD · 43. Cost Architecture · 44. Scaling Strategy

---

## 35. Production Deployment (AWS `ap-south-1`, Terraform-managed)

### 35.1 Topology (all sizes share this shape; only sizes/counts change)

```mermaid
flowchart TB
    DNS[Route53] --> CF[CloudFront — dashboard static + API TLS]
    CF --> ALB[ALB + WAF managed rules]
    ALB --> API[ECS Fargate svc: api<br/>webhooks + REST]
    subgraph VPC
      API --> PGB[PgBouncer] --> RDS[(RDS Postgres 16<br/>Multi-AZ)]
      API --> REDIS[(ElastiCache Redis<br/>Multi-AZ)]
      WRK[ECS Fargate svc: worker<br/>dispatcher + consumers] --> PGB & REDIS
      API --> S3[(S3 + KMS)] 
      WRK --> S3
      API --> SM[Secrets Manager] 
      WRK --> SM
    end
    API & WRK --> OTLP[OTel → Grafana Cloud / Sentry]
    GH[GitHub Actions] --> ECR[(ECR)] --> API & WRK
```

Two ECS services only: `api` (webhooks+REST, stateless, min 2 tasks across AZs) and
`worker` (dispatcher+consumers, min 2). Dashboard SPA on S3+CloudFront. No Kubernetes —
Fargate gives rolling deploys, health checks, autoscaling, draining without cluster ops.
**Exit to EKS later is mechanical** (containers are already the unit).

### 35.2 Environment sizes (monthly infra ballparks — verify current pricing; these are
order-of-magnitude planning numbers, not quotes)

| Tier | Spec | Infra ≈/mo | Handles |
|---|---|---|---|
| **Smallest viable prod** | api 2×(0.5 vCPU/1 GB), worker 2×(0.25 vCPU), RDS db.t4g.micro single-AZ + manual Multi-AZ switch documented, Redis t4g.micro, S3/CloudFront, Grafana Cloud free tier | ₹8–15k | MVP pilots, ~5 clinics, low concurrency |
| **~10 clinics** | same + RDS db.t4g.small **Multi-AZ**, PITR on, WAF managed rules, Sentry | ₹20–35k | dozens of concurrent calls |
| **~100 clinics** | api 4–8 tasks autoscaling, worker 4 tasks, RDS r6g.large Multi-AZ + read replica, Redis r6g.small, OTel paid tier | ₹80k–1.5L | ~100 concurrent calls with headroom |
| **~1,000 clinics** | api/worker autoscaling to ~30 tasks on latency/queue-depth, RDS r6g.xl + 2 replicas, partitioned event tables, SQS if arq saturates, dedicated voice infra evaluation (LiveKit self-host likely cheaper than Vapi here), CloudFront WAF, multi-region DR warm standby planned | ₹4–8L + provider costs | ~1,000+ concurrent calls; revisit per-tier with real telemetry |

**High-scale changes only when metrics demand:** DB → vertical first, then read
replicas, then partition hot tables, then (last resort) shard by tenant. Voice →
self-host LiveKit on EC2/G4 when Vapi's per-minute economics lose to eng+infra cost.
LLM → vLLM on reserved GPUs when ledger proves it. Never before.

---

## 36. CI/CD (GitHub Actions)

```mermaid
flowchart LR
    PR[PR opened] --> G1[lint · mypy --strict · import-linter]
    G1 --> G2[unit + property tests]
    G2 --> G3[integration tests<br/>testcontainers PG/Redis]
    G3 --> G4[security: gitleaks · pip-audit · semgrep]
    G4 --> G5[build image · Trivy scan · SBOM]
    G5 --> MERGE{merge to main}
    MERGE --> D1[deploy staging<br/>+ migrate staging DB]
    D1 --> D2[smoke suite + contract tests<br/>+ AI eval regression gate]
    D2 --> D3[deploy prod api/worker<br/>rolling, blue task sets]
    D3 --> D4[post-deploy smoke +<br/>synthetic call test]
    D4 --> D5[auto-rollback on<br/>error-rate/latency alarms]
```

Rules:
- **Migrations:** Alembic in CI against prod-snapshot (anonymized) — catches lock-heavy
  migrations before prod; expand-only enforced by a migration-lint script (no `DROP`,
  no `ALTER … SET NOT NULL` on existing columns without backfill step); prod migration
  runs as its own gated step, advisory-locked, before new code tasks start.
- **Canary/blue-green:** ECS blue/green deployment type; 10% traffic for 10 min at
  ≥100-clinic scale via ALB weighted groups; below that, rolling with fast rollback is
  honest and sufficient.
- **Rollback:** previous task definition re-activated (< 5 min); DB safe because
  migrations are backward-compatible by rule.
- **Synthetic monitoring:** post-deploy, a synthetic call hits the voice provider's test
  number end-to-end (book+cancel sandbox appointment) — the single highest-value
  production test we own; failure = auto-rollback + page.
- PR requirements: 1 review (CODEOWNERS for `domain/`, `db/migrations/`, `security/`),
  all gates green, signed commits.

---

## 43. Cost Architecture

### 43.1 Cost model per call (variables to measure — deliberately no invented prices)

```
cost_per_call = telephony_min × tel_rate
              + voice_orchestration_min × vapi_rate        # Mode A
              + stt_min × stt_rate
              + (llm_in_tok × in_rate + llm_out_tok × out_rate) × turns
              + tts_chars × tts_rate
              + whatsapp_msgs × wa_rate
              + infra_share                               # (api+worker+db+redis)/calls
```

All rates live in `rate_cards(provider, kind, effective_from)`; every `usage_records`
row snapshots both provider cost and our billable price → **gross margin per call/
tenant/plan is a SQL query**, and provider price hikes or migrations are visible in
margin dashboards within a day, not at invoice time.

### 43.2 Cost levers (in priority order)

1. **Turn efficiency:** tighter policy prompts, FAQ caching in context (cheapest LLM
   call is the one not made — deterministic answers for hours/address skip the model in
   Mode B).
2. **Model tiering:** Flash/mini-class models for the loop; escalation to a bigger model
   only on low-confidence (router rule).
3. **TTS/STT tiering:** per-tenant voice quality vs price; Indic languages on Sarvam
   typically price better for India than US-centric providers.
4. **Voice orchestration:** Vapi per-minute vs LiveKit self-host crossover measured from
   the ledger, not vibes (re-evaluate at each 10×).
5. **Telephony:** committed-use rates with Exotel at volume; least-cost routing rules.
6. **Infra:** Graviton (ARM) tasks, Fargate Spot for workers, S3 lifecycle tiers.

### 43.3 Margin guardrails

Per-tenant daily margin job → alert if negative 7 days (mispriced or abusive usage);
trial caps hard-enforced; per-tenant LLM token budgets; cost-per-call anomaly detection
(>3× median → anti-abuse review). Pricing changes ship as new `rate_cards` rows — never
rewrites of history.

---

## 44. Scaling Strategy

| Dimension | 0→100 clinics | 100→1,000 | 1,000+ |
|---|---|---|---|
| API | 2→8 Fargate tasks, CPU autoscaling | latency-based scaling (p95 target tracking) | same; consider split webhook-lane service from REST |
| Workers | 2 tasks; queue-depth alarm | scale on `queue_oldest_age`; per-queue worker pools | SQS migration if Redis ops burden grows; Kafka only with proven replay needs |
| Postgres | t4g.small → r6g.large | read replica for analytics; monthly partitions on event tables; vacuum tuning; PgBouncer | vertical max ~r6g.4xl; then tenant-shard (arch supports: tenant router + per-shard DSN) |
| Redis | t4g.micro | r6g.small; dedicated for queues vs cache if evictions bite | Redis Cluster |
| Voice | Vapi | Vapi volume pricing; shadow-test LiveKit | self-host LiveKit (Mode B) if ledger says so |
| Storage/egress | lifecycle policies | intelligent-tiering; CDN for dashboard | unchanged shape |
| Multi-region | none (documented risk) | cross-region backups + DR drill | warm standby ap-south-2 |
| Team/process | founder on-call + PagerDuty-lite | runbooks, SLO-driven releases | SRE rotation, game-days |

The invariant across all stages: **stateless services, DB-as-truth, outbox-for-effects,
ports-for-providers** — scaling changes instance counts and provider tiers, not
architecture.
