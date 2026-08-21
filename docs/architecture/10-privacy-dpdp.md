# 29. Privacy / DPDP (India) + Call Recordings & Transcripts

> **Legal honesty note:** the Digital Personal Data Protection Act, 2023 (and its Rules)
> impose obligations that are partly legal/organizational, not purely technical. This
> document designs the *technical controls* and flags where **professional legal review
> is required**. We do not claim "DPDP compliant" — we claim "engineered for DPDP
> readiness".

## 29.1 Roles & data map

| Data | We are | Tenant (clinic) is | Notes |
|---|---|---|---|
| Caller's name/phone/appointments/transcripts | **Data Processor** (process on tenant's documented instructions) | **Data Fiduciary** (determines purpose: running their reception) | DPA between us and every tenant (contract template — legal review) |
| Tenant's own users, billing, usage | **Data Fiduciary** | — | Our own privacy notice + consent at signup |
| Sub-processors | — | — | Vapi, Deepgram, Gemini, Exotel, Meta, Razorpay, AWS — published subprocessor list, DPAs each, change-notification clause |

Data residency: primary storage in `ap-south-1` (Mumbai). Some subprocessors process
audio/transcripts offshore (LLM/STT) — disclosed in DPA; DPDP permits cross-border
transfer except to blacklisted countries, but we prefer providers offering India-region
or zero-retention processing where available and mark it in the subprocessor register.
**Legal review:** sectoral rules (e.g., future health-data rules) may tighten this.

## 29.2 DPDP-aligned controls

| Principle | Technical control | Organizational/legal control |
|---|---|---|
| **Notice & consent** | IVR disclosure at call start (configurable, on by default): "This call is answered by an AI assistant and may be recorded…"; explicit consent flags in `customers.consent` (recording, WhatsApp) with timestamps | Tenant-facing notice templates; caller-facing scripts (legal-reviewed wording, en + hi) |
| **Purpose limitation** | Tools/data access scoped to reception purposes; no secondary use (no ad tech, no training external models on tenant data — contractually and via provider zero-retention settings) | DPA purpose clauses; subprocessor terms verified |
| **Data minimization** | Collect name+phone+service need only; free-text `notes` optional; transcripts redacted (below) before analytics; recordings optional per tenant | Product policy: no Aadhaar, no health details solicited — agent actively steers away from medical content |
| **Retention & deletion** | Per-tenant retention config: recordings default 90 d (S3 lifecycle), transcripts 12 mo, audit 7 y, ledger permanent (financial); automated deletion jobs with completion receipts | Retention schedule published in DPA |
| **Data principal rights** | `dsr_requests` workflow: access export (per-customer JSON + recordings signed links), **erasure** (delete customer row cascade-anonymize appointments, S3 prefix delete, crypto-shred field keys; ledger rows anonymized not deleted — financial record exemption), correction via dashboard | SLA tracking (statutory timelines — legal to confirm current Rules); identity verification procedure |
| **Security safeguards** | All of `09-security.md` | — |
| **Breach notification** | Incident runbook: detect → contain → assess → notify affected fiduciaries (tenants) without undue delay; tenants notify Data Protection Board/principals per their obligation; we notify Board for data where *we* are fiduciary | Templates + contact tree; **legal review on exact timelines/formats under current Rules** |
| **Accountability/audit** | Immutable `audit_logs`, DSR receipts, consent records | Annual third-party security review when enterprise customers demand |

## 29.3 Healthcare-adjacent stance (dental/clinical tenants)

- The agent is **administrative-only**: appointments, hours, prices, directions, prep
  instructions *from tenant-approved FAQ text*. Medical-question detection → fixed
  script: "Main iske liye doctor se baat karwa deti hoon" → human transfer/callback.
- We never ask for or store diagnosis/symptoms; transcript redaction includes
  health-term flagging for extra review sampling.
- Risk register entry: caller may volunteer medical info anyway → it lands in encrypted
  transcripts under the same controls; FAQ instructs staff workflows accordingly.
- **Legal review:** applicability of any future EHR/health-data specific regulation
  (e.g., ABDM alignment if we ever integrate) is explicitly out of MVP scope.

## 29.4 Call recordings & transcripts — engineering design

| Aspect | Design |
|---|---|
| **Enablement** | Per-tenant toggle (`agents.settings.recording_enabled`), default ON with disclosure; tenant can set transcription-only (no audio retained) |
| **Disclosure/consent** | Spoken announcement before AI greeting; `calls.recording_consent` captured; if caller objects → recording stopped (provider API) + flag stored; human-transfer recordings follow same rule |
| **Storage** | S3 `tenants/{tenant}/calls/{call_id}/recording.enc` — SSE-KMS + app-level Fernet envelope for transcript JSON; bucket: no public access, TLS-only, access logged |
| **Access** | Dashboard playback via **short-TTL (5 min) signed URLs**, role-gated (`call:read`), every issuance in `audit_logs`; no direct S3 paths exposed; range-request streaming |
| **Retention/deletion** | S3 lifecycle per tenant retention; deletion job verifies removal + writes receipt; DSR erasure deletes prefix + DB refs |
| **Redaction pipeline** | Post-call worker: regex+NER passes over transcript → masks card numbers, OTPs, emails beyond caller's own, health-term flags → **redacted copy is the default view**; raw accessible only to owner role, audited |
| **Logging discipline** | App logs contain metadata only (durations, counts, IDs) — **never** transcript bodies or audio URLs; a CI test asserts log-scrubber catches canary PII |
| **Playback for AI** | LLM context uses the live call's transcript only; historical transcripts are never fed to the model |
