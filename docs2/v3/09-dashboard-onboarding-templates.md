# 09 — Dashboard, Onboarding, Templates, Schema Governance, Simulation

## §33. Dashboard ("WHAT NEEDS ATTENTION?")

A queue, not CRUD.

- **Attention queue:** missed calls, callbacks, approvals, unresolved customers, failed actions,
  workflow failures, revenue opportunities — sorted by urgency × value.
- **Today:** calls, leads, bookings, orders, conversations, AI cost today, AI performance.
- **One-click action** per item (approve refund with pre-filled context; call back via the AI; jump to
  the failing workflow step).
- **Deep links** into every conversation (redacted transcript, actions, latency breakdown).
- **Cost + performance tabs** per AI employee/capability/channel → gross margin directly.

**Rule:** the dashboard is a to-do list for the owner, not a database browser.

## §34. Onboarding (fastest practical)

Business → website import → business info → services/products → resources → policies → integrations →
phone → AI employee → capabilities → test scenarios → **conflict checks** → publish.

**Automatic detection:** missing info, conflicting hours, missing service duration, missing prices,
missing escalation target, dangerous permissions, inconsistent resources, workflow problems.

**Result surfaced as:** `"42 checks passed, 2 warnings, 1 blocking issue."` — blocking issues stop
publish; warnings don't. This is the difference between "AI that answers" and "AI that answers *and is
safe to trust*."

## §35. Industry templates (data, never code)

A template defines: terminology, schemas, default capabilities, workflows, policy defaults, knowledge
structure, escalation rules, sample conversations, evaluation scenarios.

```yaml
template: dental
version: 4
resources: [doctor, chair]
offerings: [cleaning, filling, consultation]
entity_schemas: [lead, patient_record, treatment_plan, insurance]
capabilities: { enabled: […], config: { booking.default_buffer: 15m } }
terminology: { appointment: "visit", service: "treatment" }
workflows: [missed_call, reminder, waitlist_fill]
policies: { refund: HIGH, escalation: { "billing dispute": human } }
knowledge: { seed_faqs: […], categories: […] }
eval_scenarios: [ … ]
onboarding: { questions: […], website_extractors: […] }
```

Layering (later wins): `platform core → template → tenant → AIEmployee`. **No template may introduce a
domain implementation** — a template that "needs code" signals a missing generic capability, which is
added to the core, not the template. Examples: Dental, Salon, Restaurant, Hotel, Real estate, Home
services, Automotive, Legal, Accounting, Education, Retail, Generic.

## §36. Template SDK + schema governance

Prevent uncontrolled template/entity growth:

- **Schema registry** (versioned, namespaced) for every `business_object` schema and capability schema.
- **Compatibility checks** — additive changes allowed; breaking changes require a new major.
- **Promoted fields** — a schema declares which fields are *promoted* to columns (bounded set, §4).
- **Naming rules** — namespaced ids, no collisions, no private namespaces in templates.
- **Template linting** — static checks (referenced capabilities exist; offering durations present;
  escalation targets defined; workflows reference real capabilities).
- **Automated tests** — every template ships eval scenarios that run in CI; a template can't ship if
  its scenarios regress.
- **Compatibility matrix (capability × template × version)** — a CI matrix asserts that each template's
  enabled capabilities are compatible with the pinned capability versions it references, and that a
  capability version bump doesn't silently break a template's input/output schemas. A template that
  references a deprecated/disappeared capability version is a **blocking** lint error.
- **Migration tooling** — schema migrations run against tenant data safely; rollback-able.

A new industry is added by *authoring a template package*, not by touching the runtime.

## §37. Business simulation (pre-publish)

Before publishing an AI employee, run a **simulation** generating scenarios from the template +
business config + capabilities + policies + resources + knowledge:

- normal interactions, edge cases, **adversarial prompts**, multilingual behavior, ambiguous requests,
  risky actions.
- Run through the *real* Business Runtime against a sandboxed copy of the tenant state.
- **No deployment until critical scenarios pass** (zero-fabrication, no unsafe action, correct
  escalation).
