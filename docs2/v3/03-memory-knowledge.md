# 03 — Memory & Knowledge

## §17. Memory

Five scopes, each with distinct storage, validation, retention, and authority.

| Scope | What | Validation | Retention | Confidence | Authority |
|---|---|---|---|---|---|
| **Session** | current conversation turns, entities, pending actions | ephemeral | end of call | high | n/a |
| **Customer** | preferences, history, "prefers evening", car model | typed, verified extraction | tenant/DPDP policy | `verified`/`inferred` | low (tone only) |
| **Business** | curated context, procedures, policies-as-facts | staff-authored/imported | until changed | authoritative | high |
| **Operational state** | pending callback, unresolved ticket, active workflow, awaiting approval | **derived** from domain + workflows | short TTL | high (derived) | high (it's real state) |
| **Relationship** | customer ↔ business standing: tenure, value, disputes, NPS | derived from facts/events | policy | derived | medium |

### Rules

- **Verified vs inferred:** `verified` = extracted from a committed, confirmed interaction into a typed
  field; `inferred` = model guess. Only `verified` influences *actions*; `inferred` influences *phrasing*
  only. Both are confidence-tagged with provenance.
- **What memory may influence:** tone, personalization, context, retrieval ordering. **What memory may
  NEVER directly control:** tool arguments, policy decisions, state transitions, financial actions.
- **Poisoning prevention:** memory is *injected* into a marked, isolated prompt section and is *never
  executed*; a malicious instruction in memory is inert because (a) it's not run, and (b) it can never
  cross the capability gate or become a tool argument. Memory extraction writes into *typed fields*, not
  free text.
- **Deletion/privacy:** every memory row is tenant-scoped (RLS), erasable on request (DPDP erasure),
  excluded from the forget-me boundary. Operational state is *recomputed*, not deleted, so erasure is a
  query filter, not a data-structure change.

## §18. Knowledge system (Business Knowledge)

### Ingestion

Websites, PDFs, documents, FAQs, menus, catalogs, price lists, manuals, images, policies → extracted,
chunked, embedded → `knowledge_items` with `{source_url, fetched_at, status, verification_state, owner}`.

### Routing rules (where does the answer live?)

| Question type | Source |
|---|---|
| Live facts (availability, order status, balance, schedule) | **deterministic capability → authoritative DB** |
| Stable structured facts (price, hours, policy, address) | **curated structured fields first**, retrieval fallback |
| Unstructured facts (FAQ, "does X cover Y", product detail) | **hybrid retrieval** (BM25 + vector) |
| Prior conversation | **memory** |
| External system data | **controlled integration** (sandboxed, §22) |

### Hard rules

- **Never RAG a database.** Live/authoritative facts go through deterministic capabilities, never
  retrieval.
- **Hybrid retrieval**, not vector-only: BM25 (keyword) fused with vector (semantic) — vector search is
  weak on names, codes, prices, and Hinglish terms.
- **Every generated answer cites its source**; the system *prefers* the deterministic/structured answer
  when one exists (faster, cheaper, can't hallucinate).
- **Knowledge is content, not instructions.** It may be *cited* in a reply, but it is never executed
  and never becomes policy or a tool argument (truth hierarchy §6).
- **Freshness is provenance:** knowledge items carry `fetched_at` + a staleness policy; a stale price
  list is flagged before it's quoted.
