# 05 — Integrations, Risk/Approval, Multi-agent

## §22. Integration platform

### Managed integrations

Google Calendar, Microsoft Calendar, Shopify, WooCommerce, CRM, ERP, POS, Helpdesk, Email, Payments,
WhatsApp. Each implements a common `IntegrationProvider` port: OAuth, encrypted credentials, token
refresh, webhook verification.

### Custom integrations — safe by construction

The AI **never** receives arbitrary URLs or raw HTTP access. A custom integration is declared as a set
of **sandboxed actions**:

```yaml
integration: my_crm
auth: api_key | oauth
actions:
  find_customer: { method: GET,  url: "https://api.acme.com/customers", params: {phone: "{phone}"},
                   input_schema: …, output_schema: … }
  create_lead:   { method: POST, url: "https://api.acme.com/leads", body: "{...}" }
```

### Sandboxed connector runtime enforces

- **host allowlist** (no arbitrary hosts → kills SSRF)
- **method allowlist**
- **schema-validated input/output** (no arbitrary payloads)
- **credential isolation** (secrets never reach the model)
- **timeout + retry + circuit breaker + rate limit**
- **egress proxy** (all connector traffic egresses through a controlled proxy)
- **audit of every call**

The AI sees `find_customer`/`create_lead` as *named capabilities* with schemas — it has no idea a URL
exists. This is the only safe way to let businesses plug in arbitrary systems.

## §23. Risk + approval engine

Every action carries `risk`, `monetary_impact`, `reversibility`, `trust_requirements`,
`approval_requirements`. Disposition:

```text
AUTOMATIC      — LOW/MEDIUM within threshold
CONDITIONAL    — predicate hit (amount > X, off-hours, first-time customer)
HUMAN_APPROVAL — HIGH / irreversible / predicate
PROHIBITED     — CRITICAL / tenant-blocked
```

| Example | Disposition |
|---|---|
| answer FAQ | AUTOMATIC |
| book appointment | AUTOMATIC (MEDIUM, reversible) |
| send quote | CONDITIONAL (amount threshold) |
| refund | HUMAN_APPROVAL (HIGH, irreversible) |
| delete sensitive customer data | PROHIBITED / human-only |

**Policy is data, not code** (tenant-editable thresholds), while **hard state invariants stay in
code/DB** (exclusion constraints, state machines). This separation is what lets a tenant tune risk
without a deploy, while never allowing a config change to break correctness.

## §24. Multi-agent system

Multiple `AIEmployee`s (Receptionist, Sales, Support, Booking, Lead qualification, Collections,
Customer success) share **customer identity, Business Brain (Knowledge), memory, and business state** —
but with per-agent **capability, data, and policy boundaries**.

- **Shared truth, scoped access:** all agents read the same Knowledge/domain state; each agent's
  permission set filters its tool manifest and its memory/knowledge injection. Sales sees leads +
  quotes; Collections sees invoices; Receptionist sees availability + booking.
- **Safe handoff (agent-to-agent):** a handoff is an *event* (`AgentHandoffRequested`) with a
  structured context packet (same shape as the human handoff, §20). The receiving agent is authorized
  by its own permission set and rebuilds its own Situation. No agent inherits another's authority; the
  handoff transfers *context*, not *privilege*.
- **No agent can read or act on data its role doesn't grant.** "Safe sharing" = one source of truth +
  per-agent authorization, never per-agent silos.
