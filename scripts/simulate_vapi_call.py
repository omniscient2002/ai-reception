"""Exercise the Vapi webhook contract against a running API."""

import argparse
import json
import os
import sys

import httpx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.getenv("PUBLIC_BASE_URL", "http://localhost:8000"))
    args = parser.parse_args()
    secret = os.environ["VAPI_WEBHOOK_SECRET"]
    headers = {"Authorization": f"Bearer {secret}"}
    with httpx.Client(base_url=args.base_url, timeout=10) as client:
        response = client.post("/webhooks/vapi", headers=headers, json={"message": {"type": "assistant-request"}})
        response.raise_for_status()
        body = response.json()
        tools = body.get("model", {}).get("tools", [])
        if len(tools) != 9:
            print(f"Expected 9 tools, received {len(tools)}", file=sys.stderr)
            return 1
        print(json.dumps({"assistant": body.get("name"), "tools": len(tools)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
