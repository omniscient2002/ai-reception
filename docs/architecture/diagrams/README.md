# Architecture Diagrams

Standalone diagram files live here; the canonical visual material is otherwise inline (Mermaid)
within `docs/architecture/*`. Place new `.mmd` / `.svg` files here and link them from the relevant
architecture document.

## Current inventory (detected this session)
```text
diagram files:
mermaid refs in arch docs:
  docs/architecture/02-call-lifecycle-realtime.md
  docs/architecture/01-executive-architecture.md
  docs/architecture/12-deployment-cicd-scaling-cost.md
  docs/architecture/06-events-workers.md
  docs/architecture/03-conversation-agent-tools.md
```

## Convention
- Render `.mmd` (Mermaid) and commit the source; export `.svg`/`.png` only when a consumer cannot
  render Mermaid.
- Every diagram is cited from at least one architecture doc; no orphan diagrams.