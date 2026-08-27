# Session — 2026-08-21 multilingual confirmation gate (P0)

## Objective
Close the P0 safety gap: `guard_reply` matched only English confirmation surface forms, so a
fabricated non-English confirmation (native script) could be spoken to a caller without a committed
booking — violating invariant #2.

## Starting state
- `guard_reply` used a single English regex `CONFIRM_RE` (confirm/booked/reserved/all set/all booked).
- 12 supported languages in `domain/languages.py`; deterministic `guard_tool_result` already tags
  non-success bookings with `must_not_claim_confirmed`.
- Baseline: 204 tests passing; `ruff` + `mypy --strict` clean.

## Requirements
1. Detect confirmation claims in all 12 supported languages (native script + romanized).
2. Keep the committed-transaction check authoritative (`book_appointment` status == success).
3. Legit confirmations (with success) and non-confirm text untouched.
4. Eval harness (`evals/scorer.py`) must use the same detection.
5. Never weaken existing safety.

## Decisions
- Per-language native confirmation lexicon in `domain/languages.py` (`Language.confirm_terms`).
- Detection centralized in `mentions_confirmation()` shared by the live gate and the eval scorer.
- English `confirm` matcher fixed so `confirms|confirming|confirmation` are caught.
- Confined to confirm/booking/reserve loanwords; dual-use certainty words (pakka/nakki/khayam/
  uruthi/…) EXCLUDED for precision (Bengali "paka" = "permanent teeth").
- NFKC + zero-width normalization to resist confusable bypass. See ADR-002.

## Files modified
- `src/receptionist/domain/languages.py` — `confirm_terms` field + 11-language lexicon.
- `src/receptionist/conversation/agent.py` — `ROMANIZED_CONFIRM_RE` (suffix fix) +
  `_NATIVE_CONFIRM_TERMS` + `_normalize()` + `mentions_confirmation()`; `guard_reply` uses it.
- `src/receptionist/evals/scorer.py` — uses `mentions_confirmation()`.
- `tests/unit/test_agent.py`, `tests/unit/test_eval_scorer.py` — multilingual + precision + sweep tests.
- `docs/CHANGELOG.md`, `docs/architecture/decisions/ADR-002-*.md`, `.company/backlog.md`.

## Commands executed (final)
- Targeted (test_agent + test_eval_scorer + test_languages): 51 passed.
- Full suite: 226 passed (incl. 100-concurrent booking + RLS isolation).
- `make lint` clean; `make typecheck` clean (121 source files).

## Failures & fixes
- ruff import order (conversation before domain); cosmetic blank line.
- Review-driven revision: dropped certainty words + over-broad romanized nouns; fixed `confirm`
  suffix; added NFKC/zero-width normalization; narrowed native terms to loanwords.

## Review findings (two independent subagents)
- Security review: P1 the gate is a heuristic supplement, not a security boundary (a closed set
  cannot cover every inflection/negation/confusable); P2 `/v1/agent/turn` client-trusted
  tool_results (pre-existing, tracked); P3 certainty-word false positives. Clean: no
  ReDoS/injection; committed check not widened.
- Code review: P1 `confirm(ed)?` missed `confirmation/confirms`; P1 certainty-word over-censorship;
  P2 `booking`/`reservation` noun matches; P2 eval scorer status divergence (pre-existing); P3
  gate split + test gaps. Clean: no weakened/skipped tests, no dangling refs, typing/imports OK.

## Final state
Multilingual gate implemented, independently reviewed, revised, and green (226 tests). Documented
limitation: defense-in-depth supplement, not a security boundary; the authoritative fix is tracked
in the backlog.

## Unresolved issues / next actions
- P0: make confirmation authoritative (server-constructed only when committed).
- P0: remove any-tenant fallback; authenticate `/agentstream`; `/v1/agent/turn` server-derived status.
- P3: non-English eval dataset (recall + precision), negation awareness, native-speaker lexicon
  validation (best-effort transliterations).