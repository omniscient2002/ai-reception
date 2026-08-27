# .company/state

Holds current execution state as lightweight files (current plan, current decisions, current
blockers). Historical information belongs in `docs/`, NOT here.

Convention: one file per concern (e.g. `current-task.md`, `blockers.md`); replace rather than
append. The orchestrator updates `.company/active-project.md` and `.company/backlog.md` when the
active project changes.