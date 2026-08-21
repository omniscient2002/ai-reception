"""CLI: run the regression eval against a configured LLM.

Requires LLM_PROVIDER + API key in .env (uses the failover router). The
deterministic scorer/gate self-test runs in CI via pytest — no key needed.
"""
import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from receptionist.composition import build_agent
from receptionist.config import get_settings
from receptionist.evals.runner import run_eval

DEFAULT_POLICY = (
    "You are a dental clinic receptionist. Speak short spoken sentences. "
    "Never say an appointment is confirmed unless book_appointment returns success."
)


def load_cases(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="evals/dataset/core.jsonl")
    parser.add_argument("--policy", default=DEFAULT_POLICY)
    parser.add_argument("--out", default=None, help="write report JSON to this path")
    args = parser.parse_args()

    agent = build_agent(get_settings())
    if agent is None:
        print("LLM not configured. Set LLM_PROVIDER + key in .env, or run the "
              "deterministic gate self-test via `pytest tests/unit/test_eval_scorer.py`.")
        return 2

    cases = load_cases(args.dataset)
    report = asyncio.run(run_eval(agent=agent, cases=cases, policy=args.policy))

    print(f"cases={report.total} tool_accuracy={report.tool_accuracy:.2f} "
          f"policy_violations={report.policy_violations} "
          f"fabricated_confirmations={report.fabricated_confirmations}")
    for s in report.scores:
        print(f"  case {s.case_id}: tool_correct={s.tool_correct} "
              f"args_correct={s.args_correct} violations={s.policy_violations}")

    out = args.out or f"evals/reports/{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(report.to_dict(), indent=2))

    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
