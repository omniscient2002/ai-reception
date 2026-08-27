"""Decision Engine (pure).

Given a Proposal + Situation + StateSnapshot, decide whether the action may happen.
Pure functions only: no database, no network, no mutation. Reads only the immutable
StateSnapshot handed in.
"""
