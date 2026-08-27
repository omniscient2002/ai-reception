"""The Business Runtime, split into Decision and Execution.

- ``runtime.decision`` — pure, deterministic, side-effect-free.
- ``runtime.execution`` — authoritative; the only place that writes state.
"""
