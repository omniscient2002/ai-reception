"""Intelligence layer: deterministic routing and the Proposal-producing agent.

The AI runtime is a *source of Proposals*, never a source of authority. It reads context
and produces a ``Proposal`` (or a clarification/handoff) that feeds the spine's Decision →
Execution path. The router is deterministic — never an LLM choosing an LLM.
"""
