# 8. Dashboard, AI employees, onboarding

## §23. Business dashboard

Organized around **"what needs attention?"** — a queue, not a CRUD grid.

- **Attention queue:** missed calls, pending callbacks, unresolved tickets, failed workflows,
  human-handoff requests, approval requests, AI errors, unbooked-but-eligible leads — sorted by
  urgency × business value.
- **Today at a glance:** calls, appointments/reservations, leads, orders, revenue opportunities, and
  the live cost of the AI today.
- **Every item is actionable in one click** (approve refund → the action + context is pre-filled; call
  back → the AI does it; fix a workflow → jump to the failing step).
- **Deep links into every conversation** (transcript redacted, actions, latency breakdown).
- **Performance + cost** tabs (per AI employee, per capability, per channel) feed the gross-margin
  question directly.

**Design rule:** the dashboard is a to-do list for the business owner, not a database browser.

## §24. AI employee system

An `AIEmployee` is a first-class, permissioned agent:

```yaml
id, tenant, name, role (receptionist/sales/support/…)
persona, tone, languages
capabilities (enabled + config)          # ⊆ tenant capabilities
knowledge (Business Brain scope)
permissions (RBAC set)
policies (risk thresholds, escalation)
working_hours, quiet_hours
goals, kpis
```

**Multiple agents share context safely** through scoped access: the Receptionist sees availability +
booking; Sales sees leads + quotes; Collections sees invoices — all over the *same* Business Brain and
*same* customer memory, but with **per-agent permission filters** applied to both the tool manifest
and the memory injection. No agent can read or act on data its role doesn't grant. "Safe sharing" =
one source of truth (Business Brain + memory) with **per-agent authorization**, not per-agent silos.

## §25. Onboarding

Zero → "AI is answering" in under ~10 minutes, with automatic conflict detection:

1. **Business discovery** — name, industry, location(s), timezone.
2. **Website import** — extract services, hours, staff, pricing, FAQ (structured extractors per
   template + generic crawler).
3. **Knowledge extraction** — auto-generate FAQ knowledge items with source citations; flag
   low-confidence items for review.
4. **Services/Resources import** — detect services + durations + prices; detect staff/rooms/tables.
5. **Hours/staff/resources** — inferred from website + calendar, presented for confirmation.
6. **Integrations** — OAuth Google/MS calendar, CRM, payments (optional, non-blocking).
7. **Phone number** — provision (Exotel) or port.
8. **AI persona** — template default + one-line override.
9. **Capabilities** — template default enablement, shown as a checklist with risk tiers.
10. **Test call** — synthetic scenario the owner listens to, with the transcript + actions.
11. **Publish + monitor.**

**Conflict/incompleteness detection:** onboarding runs *consistency checks* — e.g., "hours say open
Sunday but no Sunday availability", "service 'cleaning' has no duration", "no payment method but
ordering enabled", "no escalation target but refunds enabled" — surfaced as blocking/warning items
before publish. This is the difference between "AI that answers" and "AI that answers *and is safe to
trust*."
