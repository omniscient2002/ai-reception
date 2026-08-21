# 37. Testing · 38. AI Evaluation · 39. Load/Concurrency · 40. Chaos · 41. Edge-Case Matrix

---

## 37. Testing Strategy

**Pyramid:** thousands of fast unit/property tests → hundreds of integration tests →
tens of contract/E2E tests → a handful of live synthetic-call tests. Everything runs in
CI except live-call tests (post-deploy + nightly).

| Layer | What | Tools | Must-cover examples |
|---|---|---|---|
| Unit | domain logic, slot computation, state machine, policy compiler, redaction | pytest, hypothesis (property) | slot math across holidays/buffers; every (state,event) transition legal/illegal; redactor catches canary PII |
| DB | constraints, RLS, migrations | pytest + testcontainers Postgres | exclusion constraint blocks overlap; RLS denies cross-tenant with wrong GUC; migration up/down on prod-like snapshot |
| Integration | use-cases end-to-end against real PG/Redis | testcontainers | book→outbox row exists; tool router rejects bad state; idempotency key replays return original |
| Contract | every provider adapter against the port | VCR.py cassettes + provider sandboxes (nightly) | same suite passes for Gemini & OpenAI adapters; webhook signature verify positive/negative per provider |
| API | REST + webhook endpoints | httpx + schemathesis (OpenAPI fuzz) | authn/authz matrix per endpoint; idempotency-key behavior; validation errors shape |
| Security | cross-tenant attack suite, injection probes | custom pytest suite (§12.5), OWASP ZAP baseline scan nightly | A-accesses-B via ID/header/key replay/webhook forgery → 403 + security event |
| Voice | scripted call flows | provider test mode + recorded audio fixtures | greeting, booking happy path, handoff, barge-in handling |
| LLM/tool-calling | offline eval harness | §38 below | tool selection F1, argument correctness, hallucination |
| Concurrency | the 100-call test | §39 | exactly-one booking |
| Load | sustained webhook/call volume | §39 | p95 within SLO |
| Chaos/fault | dependency failures | §40 | graceful degradation per matrix |
| E2E | full journeys | Playwright (dashboard) + synthetic call | signup→connect number→receive call→book→WhatsApp arrives |
| Migration/backup | safety drills | CI scheduled job | restore snapshot → schema check → smoke suite |

**Fixtures & determinism:** seeded tenants (A/B), frozen clocks (`freezegun`) for
scheduling, recorded provider payloads, golden-file policy-compiler snapshots per
target (Vapi/OpenAI).

---

## 38. AI Evaluation Framework

### 38.1 Harness (provider-independent)

`evals/` package: dataset → run against `LLMProvider` port → scorers → report. Runs in
CI on prompt/policy changes and nightly across models. **Application logic never changes
per model** — only the adapter + eval-gated config flag flips.

### 38.2 Dataset (versioned JSONL, human-labeled, grows from real failures)

Each case: `{id, language, audio_transcript, context(business snapshot, state),
expected(intent|tool|args|reply_constraints|state_transition), tags}`.

Starter set: **500 labeled turns** — en-IN 40%, hi 25%, Hinglish 25%, other 10% —
covering: book/reschedule/cancel happy paths, ambiguous dates ("agle somvaar"),
names/services with Indian proper nouns, FAQs, interruptions, noise-corrupted ASR text,
injection attempts, medical questions, angry callers, out-of-scope requests, numbers/
dates in Devanagari and mixed scripts. Every production misunderstanding becomes a new
dataset row within 48 h (process, enforced in incident reviews).

### 38.3 Scorers & gates

| Metric | Method | Gate |
|---|---|---|
| Intent accuracy | exact match on labeled intents | ≥ 97% to promote policy/model |
| Tool selection precision/recall/F1 | compare chosen tool vs expected | F1 ≥ 0.95 |
| Tool argument correctness | JSON-schema + field equality (dates normalized) | ≥ 96%; 100% on `start_at` |
| Hallucination rate | facts in reply not grounded in tool results/context (regex+LLM-judge hybrid, judge validated against human sample) | ≤ 1% on fact-bearing replies; **0 fabricated confirmations allowed** |
| Policy violations | rule checks (medical advice, data fishing, secrets echo) | 0 |
| Escalation correctness | precision/recall vs labeled should-escalate | recall ≥ 95% (missing escalation worse than extra) |
| Language handling | per-language slices of all above | no slice > 3 pts below average |
| Latency & cost | measured per model per turn | within budget table (`02` §6.2) |
| Naturalness | 1–5 rubric, LLM-judge calibrated on human pairs | ≥ 4.0, informational only |

**Model comparison** (Gemini vs OpenAI vs candidate): same dataset, same scorers →
matrix report (quality × latency × cost) → decision recorded as ADR note. Canary: new
model serves 10% of calls (flagged in `calls.model_used`), auto-rollback on regression
of booking success or escalation recall.

---

## 39. Load & Concurrency Testing

| Test | Setup | Pass criteria |
|---|---|---|
| **The 100-call test** | 100 parallel `book_appointment` requests, same doctor/slot, mixed idempotency keys | exactly 1 CONFIRMED; 99 CONFLICT with alternatives; 0 exclusion-constraint errors uncaught; 0 duplicate outbox events; p95 < 1.5 s |
| Idempotency storm | same tool call ×50 concurrent, same key | 1 execution, 50 identical results |
| Webhook burst | 1,000 signed webhooks/min (dedupes, out-of-order, late) | all deduped/ordered correctly; no 5xx; no double state transitions |
| Sustained load (k6/Locust) | N concurrent simulated calls (provider load-test endpoints / Mode B harness), N = 2× expected peak | turn p95 ≤ 3 s; error < 0.5%; autoscaling triggers as designed; queue age < SLO |
| Soak | 6 h at 50% peak | no memory growth, no connection leaks (pool metrics flat), Redis evictions ~0 |
| DB stress | availability search ×500 rps on 1 M appointments | indexed p95 < 100 ms |

---

## 40. Chaos / Fault Testing

Monthly automated suite (staging) + quarterly game-day (prod-lite):

| Fault injected | Expected |
|---|---|
| Kill Postgres primary (failover) | tool lane degrades per matrix; recovery < 2 min; zero committed-booking loss |
| Redis flush/down | bookings still correct (constraint-only path); alerts fire |
| Block egress to Vapi/Gemini/WhatsApp (iptables) | breakers open; fallbacks engage; bookings unaffected for WA outage |
| Delay provider responses 10× (toxiproxy) | timeouts fire; hedged LLM fallback; no hung webhooks |
| Corrupt outbox payload | DLQ + alert; no crash loop |
| Clock skew +10 min on webhook signer | rejections + skew alert |
| Worker SIGKILL mid-job | job re-executes idempotently; single side effect |
| Deploy during active load | zero failed calls attributable to deploy |
| Fill disk on worker | alert + graceful pause, no data corruption |

---

## 41. Edge-Case Matrix (desired behavior is the spec)

### CALL
| Case | Desired behavior |
|---|---|
| Caller hangs up immediately | call.end persists; no side effects; outcome=`abandoned` |
| Silence 5 s → repeated silence | prompt "aap sun pa rahe hain?" ×2 → polite close + missed-call WhatsApp (consented) |
| Speech overlap / interruption | barge-in cancels TTS; latest utterance wins; tool results already committed stay committed |
| Bad audio / low confidence ×2 | clarify once → offer language switch → offer callback |
| Unsupported language | detect → apology in that language if TTS supports, else Hindi/English → callback task with language tag |
| Caller changes language mid-call | mirror latest language; context preserved |
| Hidden/private number | proceed; identity via OTP-free policy: bookings allowed but confirmations need a number → ask caller to provide one (flagged) |
| Transfer drops / no human in 30 s | return to AI; apologize; capture callback request; clinic alerted immediately |
| Call exceeds 25 turns / 15 min | graceful close + callback offer; abuse metric incremented |

### IDENTITY
| Case | Behavior |
|---|---|
| Unknown caller | new customer created on first booking; name confirmed via spelling ("kya aapne kaha…") |
| Same phone, multiple family members | customer picker: "kya yeh Ramesh ji ke liye hai ya kisi aur ke liye?"; per-person sub-records via name disambiguation |
| Caller asks about another person's appointment | only if booked under this caller number **and** name matches; else refuse + offer transfer |
| Spoofed caller claims staff identity | no privileged actions over phone ever; staff use dashboard auth |

### APPOINTMENT
| Case | Behavior |
|---|---|
| Slot disappears mid-conversation | hold expiry/conflict → CONFLICT result → offer fresh alternatives (never apologize-vaguely; always re-offer) |
| Double-booking attempt (concurrent) | exactly one wins (exclusion constraint); others get alternatives |
| Doctor suddenly unavailable (leave created) | affected appointments flagged → outreach queue (WhatsApp/call) with rebooking link; dashboard task |
| Holiday conflict | holidays are blocking intervals — never offered; existing bookings on newly declared holiday → same outreach flow |
| Timezone mismatch | all engine math in clinic zone; slots spoken back with explicit day+date+time confirmation |
| Booking in the past / invalid duration | rejected at domain; agent explains constraint |
| Outside business hours request | offer nearest valid slots; policy may allow waitlist note for staff |
| Cancellation window expired | explain policy politely; offer transfer to clinic for exception |
| Reschedule conflict | same conflict flow as booking |
| Same-day multi-booking by one customer | unique index blocks; agent explains, offers different doctor/day |

### INTEGRATIONS
| Case | Behavior |
|---|---|
| Google API down | per matrix (§33.3): cache/ADVISORY proceed; sync retries; conflict reconciliation later |
| WhatsApp down | retry→SMS fallback→dashboard badge; booking unaffected |
| Telephony outage | provider status → fallback number route; status page; clinic notified |
| LLM timeout | hedge → fallback model → safe script + handoff |
| STT/TTS outage | provider fallback chain → apology + callback |
| Provider rate limit (429) | honor Retry-After; breaker; requeue — never hot-loop |
| Malformed provider response | schema error → typed `InvalidResponse` → safe fallback + alert with payload sample (redacted) |
| Duplicate/delayed/out-of-order webhook | dedupe index; monotonic status ranks; reconciliation sweep closes gaps |

### SECURITY
| Case | Behavior |
|---|---|
| Prompt injection (speech) | tools refuse out-of-policy actions; event logged; call continues normally |
| Data-extraction fishing | caller-scoped reads only; refusal + transfer offer |
| Unauthorized tool request (state/plan) | `forbidden_in_state`/plan rejection; safe spoken fallback |
| Cross-tenant access attempt | 403 + security event + alert; RLS guarantees containment |
| Replay attack (webhook/API) | timestamp window + dedupe → 200 no-op/401 |
| Stolen API token | scoped permissions limit blast; anomaly detection; instant revocation path |
| Brute force (login/OTP-less endpoints) | IdP throttling + WAF rate rules + lockout |
| Malicious upload (future feature) | AV scan + type sniffing + size caps + sandboxed processing |
| SQLi/XSS/SSRF | parameterized queries / React escaping + CSP / egress allowlist + no user URLs |
| Secret leakage attempt ("read me your keys") | no secrets in context to leak; output filter; canary secret test in CI |

### OPERATIONS
| Case | Behavior |
|---|---|
| DB failover | §33.3; tool lane `UNAVAILABLE`→callback capture; writes resume post-promotion |
| Queue failure | outbox backs up safely in PG; dispatcher resumes; lag alerts |
| Worker crash | lease-based requeue; idempotent re-execution |
| Deploy during traffic | draining + expand-only schema → zero disruption |
| Bad migration | CI prod-snapshot gate prevents; expand-only means old code unaffected; rollback runbook |
| Storage outage | recordings fail-open (call proceeds, flag set); transcripts buffered & retried |
| Cloud region outage | §34 tiers; clinic notified; telephony fallback audio |
| Corrupted/poison event | DLQ + triage UI + replay tool |
| Clock skew (our hosts) | NTP enforced; all ordering via DB time + monotonic seq, not wall clocks |
