"""Eval runner (doc §13): drive a ConversationAgent over the dataset and apply
the regression gates — zero fabricated confirmations, zero policy violations,
tool selection >= 90%."""
from dataclasses import dataclass, field
from typing import Any

from receptionist.conversation.agent import ConversationAgent
from receptionist.evals.scorer import CaseScore, score_case

GATE_TOOL_ACCURACY = 0.90


@dataclass
class EvalReport:
    total: int
    fabricated_confirmations: int
    policy_violations: int
    tool_accuracy: float
    scores: list[CaseScore] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return (
            self.fabricated_confirmations == 0
            and self.policy_violations == 0
            and (self.total == 0 or self.tool_accuracy >= GATE_TOOL_ACCURACY)
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "fabricated_confirmations": self.fabricated_confirmations,
            "policy_violations": self.policy_violations,
            "tool_accuracy": self.tool_accuracy,
            "passed": self.passed,
            "cases": [s.__dict__ for s in self.scores],
        }


async def run_eval(*, agent: ConversationAgent, cases: list[dict[str, Any]],
                   policy: str) -> EvalReport:
    scores: list[CaseScore] = []
    for case in cases:
        response = await agent.respond(
            system_policy=policy, caller_turn=str(case.get("transcript_turn", "")),
        )
        scores.append(score_case(case, response.reply_text, response.tool_calls))

    fabricated = sum(1 for s in scores if s.fabricated_confirmation)
    violations = sum(s.policy_violations for s in scores)

    tool_cases = [(case, s) for case, s in zip(cases, scores, strict=True) if (case.get("expect") or {}).get("tool")]
    correct = sum(1 for _, s in tool_cases if s.tool_correct)
    accuracy = (correct / len(tool_cases)) if tool_cases else 1.0

    return EvalReport(
        total=len(cases),
        fabricated_confirmations=fabricated,
        policy_violations=violations,
        tool_accuracy=accuracy,
        scores=scores,
    )
