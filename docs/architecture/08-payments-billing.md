# 24. Payments / Billing (Razorpay) + Internal Usage Ledger

## 24.1 Principles

1. **We meter everything ourselves.** Provider dashboards are for reconciliation, not
   billing. Frontend displays come from our ledger — never trusted as input.
2. **Two cost columns on every usage row:** `unit_cost_paise` (what the provider charges
   us, snapshotted at write time from our rate card) and `billable_cost_paise` (what we
   charge the tenant, snapshotted from their plan). Provider price changes then never
   rewrite history — and gross margin is always computable.
3. **Money flows only through webhooks + reconciliation**, never through redirect
   callbacks alone.

## 24.2 Provider-neutral usage metering

Canonical units (provider-independent):

| Kind | Unit | Source of measurement |
|---|---|---|
| `call_minute` | started seconds (ceil to 6 s ticks) | our `calls` row (authoritative — cross-checked vs provider invoice) |
| `stt_second` | streamed audio seconds | voice provider usage API / per-call metadata |
| `llm_token_in/out` | tokens | LLM response `usage` field (logged per turn) |
| `tts_char` | characters synthesized | TTS request log |
| `telephony_minute` | carrier minutes | telephony provider CDR webhook |
| `whatsapp_msg` | per template message | our `messages` row + Meta status webhook |
| `sms_msg` / `email_msg` | per message | provider ack |

Metering pipeline: call end / message send → `q:billing` worker writes `usage_records`
(idempotent on `(tenant_id, kind, call_id)`) → nightly rollup into per-tenant
`usage_counters` cache for dashboard + invoice generation. **Provider migration changes
only the unit-cost rate card** (`rate_cards(provider, kind, effective_from)`) — metering
code is untouched, which is exactly the decoupling requirement.

## 24.3 Plans & overage

| Plan | Monthly | Included | Overage |
|---|---|---|---|
| Trial (14 d) | ₹0 | 100 min, 1 number, 1 doctor | hard cap → graceful "upgrade to continue" agent message |
| Starter | ₹X | N minutes, 1 number, 2 doctors | per-minute overage, soft cap alert at 80%/100% |
| Growth | ₹Y | more minutes, 3 numbers, unlimited doctors, calendar sync | overage + priority support |
| Scale | custom | multi-location, ENFORCED calendars, SLA | committed-use discount |

(Prices are product decisions — the schema supports them; nothing here invents numbers.)

- **Limits enforcement:** usage counter check at call start (pre-authorization, cheap
  Redis read) + true-up in ledger. Hard-cap tenants: agent answers, takes message,
  explains limit, offers callback — never a dead line.
- **GST:** invoices carry GST (18%) line; Razorpay invoices/exports reconcile.

## 24.4 Razorpay integration mechanics

- Subscriptions via Razorpay Subscriptions (UPI autopay + cards + netbanking eNACH).
  **Webhook events** (`subscription.activated`, `payment.captured`, `payment.failed`,
  `subscription.halted`, `refund.processed`) → signature-verified (`X-Razorpay-Signature`
  HMAC-SHA256, raw body) → normalized → `subscriptions`/`invoices` updates, all
  idempotent on `provider_event_id` (dedupe table) and monotonic status transitions.
- **Duplicate payment events:** dedupe index; replayed webhooks return 200 no-op.
- **Failed payments / dunning:** `payment.failed` → `past_due` → retry schedule
  (Razorpay handles retries) → day-3 email/WhatsApp reminder → day-7 downgrade to
  read-only dashboard (calls still answered politely with "please contact clinic" —
  we never punish the *patient* for the clinic's billing issue; the clinic sees a
  banner). Auto-resume on capture.
- **Refunds:** dashboard-initiated, approved by owner role, executed via Razorpay API,
  ledger contra-entry, audit event. Never auto-refund from AI actions in MVP.
- **Reconciliation:** nightly job pulls Razorpay settlements, matches invoices,
  flags mismatches > ₹1 → finance alert.

## 24.5 Cost observability (per call, per tenant)

Every call closes with a cost breakdown assembled from `usage_records`:
`telephony + voice_orchestration + stt + llm + tts + messaging` vs plan revenue
allocation → **gross margin per tenant** dashboard + alert when any tenant's margin
goes negative for 7 days (mispriced plan or abuse). Cost-per-call anomaly detection
(e.g., 3× median duration) feeds the anti-abuse rules in `09-security.md`.
