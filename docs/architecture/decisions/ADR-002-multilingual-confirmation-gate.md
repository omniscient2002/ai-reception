# ADR-002 — Language-Aware Confirmation Gate (multilingual hallucination guard)

> Status: accepted (revised after independent code + security review).

## Context
The server-side hallucination gate `guard_reply()` (`conversation/agent.py`) enforces invariant #2:
the assistant must never tell a caller their appointment is confirmed unless `book_appointment`
actually returned `success`. The deterministic defense is `guard_tool_result()` (tags a non-success
booking with `must_not_claim_confirmed` and a caller-message hint); `guard_reply()` is the
detect-and-replace safety net. As built, the safety net matched only English surface forms via a
single regex, so a non-English confirmation (native script or romanized) bypassed it.

## Problem
The product supports 12 tenant languages (`domain/languages.py`). The gate's English-only regex
was a false-negative safety gap: it could not detect fabricated confirmations in Hindi, Marathi,
Bengali, Tamil, Telugu, Kannada, Malayalam, Gujarati, Punjabi, Odia, or Urdu (native script).

## Decision
1. Detect confirmation in the 12 supported languages via native-script confirm/booking/reserve
   loanwords (`Language.confirm_terms`), plus the romanized English set — with the English
   `confirm` matcher fixed so `confirms|confirming|confirmation` no longer slip through.
2. Centralize detection in `mentions_confirmation(text)` (NFKC-folded + zero-width-stripped), used
   by both `guard_reply` (live path) and `evals/scorer.py` (eval signal).
3. Keep the committed check authoritative: `guard_reply` requires `book_appointment`
   `status == "success"` from server-derived tool results.
4. Exclude dual-use "certainty" words (pakka, nakki, khayam, uruthi, ...) from the lexicon to avoid
   over-censoring legitimate replies — they are not confirmation-specific (Bengali "paka" also
   means "permanent teeth").

## Alternatives Considered
- One giant multi-script regex in `agent.py`: fragile, hard to review, duplicates language data.
- LLM-as-judge for confirmation detection: non-deterministic, adds cost/latency to a safety net.
- Certainty words + broad romanized nouns (booking/reservation/pakka/pukka): higher recall but
  measurably over-censors (questions, offers, dental "paka") and inflates the eval metric —
  rejected after independent review.
- Leave English-only and rely solely on `must_not_claim_confirmed`: rejected — a defense-in-depth
  net must be language-complete.

## Why This Decision
Precision over marginal recall for a fail-safe layer; the primary deterministic defense
(`must_not_claim_confirmed` + policy) already handles the rest. Loanwords are confirmation-
specific and shared across all 12 languages; native-only certainty words are context-dependent.

## Consequences
- Safety net now covers native-script confirmations in all 11 non-English languages and fixes the
  English `confirmation` suffix gap; the eval harness shares the definition.
- The gate is a heuristic supplement, NOT a security boundary: a closed set cannot cover every
  inflection/negation/paraphrase. The authoritative fix (construct the confirmation server-side
  only when committed) is tracked separately.

## Risks
- Remaining false negatives: inflected/gendered forms, negations, unusual paraphrases, confusables
  beyond ZWSP/ZWJ/NFKC. Mitigation: the primary defense is deterministic + language-agnostic.
- Best-effort transliterations (e.g. Malayalam "കൺഫേം") may not match every rendering.

## Verification
- `pytest`: 226 passed (11-language confirm-word sweep; Devanagari/Hinglish/Tamil guard cases;
  English `confirmation` suffix; precision negatives for dental/certainty; 100-concurrent booking
  and RLS isolation stay green).
- `ruff check src tests scripts` and `mypy --strict src` clean.

## Post-implementation review
Two independent reviews (code + security) converged: the detector is a heuristic supplement, not a
security boundary; both flagged the certainty-word over-censorship, the `booking`/`reservation`
noun matches, and the `confirm(ed)?` suffix gap — all fixed in this revision. Tracked follow-ups:
authoritative server-constructed confirmation; `/v1/agent/turn` server-derived status
(pre-existing); non-English eval dataset (recall + precision); negation awareness.