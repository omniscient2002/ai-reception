"""Execution Engine (authoritative).

Executes an approved Decision safely: claims a lease, re-checks the StateSnapshot,
performs the domain transition, and commits state + outbox in one transaction.
The only package allowed to mutate authoritative state.
"""
