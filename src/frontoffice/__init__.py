"""The AI front-office conversation engine.

This package is the "mouth and ears" of the AI receptionist; the frozen ``spine`` is its
"hand". It manages durable conversations, intent, tenant-scoped knowledge, a strict tool
execution boundary, caller identity, escalation, scoped memory, and a hallucination gate —
and it performs **no** authoritative side effects itself: every consequential action flows
through a tool whose handler is the authoritative system (the spine), and replies are built
only from authoritative results.

Dependency direction (same discipline as the spine): ``domain`` imports nothing internal;
``application → domain, ports``; ``infra → ports, domain``; tools are adapters behind ports.
"""
