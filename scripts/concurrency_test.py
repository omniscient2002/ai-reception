"""Run concurrent webhook requests and report transport-level outcomes."""

import argparse
import asyncio
import os

import httpx


async def run(base_url: str, count: int) -> None:
    headers = {"Authorization": f"Bearer {os.environ['VAPI_WEBHOOK_SECRET']}"}
    payload = {"message": {"type": "assistant-request"}}
    async with httpx.AsyncClient(base_url=base_url, headers=headers, timeout=10) as client:
        responses = await asyncio.gather(*(client.post("/webhooks/vapi", json=payload) for _ in range(count)), return_exceptions=True)
    failures = [r for r in responses if isinstance(r, Exception) or r.status_code != 200]
    print(f"requests={count} successes={count - len(failures)} failures={len(failures)}")
    if failures:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.getenv("PUBLIC_BASE_URL", "http://localhost:8000"))
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()
    asyncio.run(run(args.base_url, args.count))


if __name__ == "__main__":
    main()
