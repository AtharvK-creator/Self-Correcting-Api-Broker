"""Measure synthetic provider proposals without opening a database connection."""
import argparse
import asyncio
from decimal import Decimal, InvalidOperation
import json

from app.evaluation.runner import measure_provider


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, choices=["gemini", "groq"])
    parser.add_argument("--trials", type=int, default=1, choices=range(1, 11))
    parser.add_argument("--budget-usd", required=True)
    parser.add_argument("--allow-live", required=True, action="store_true")
    args = parser.parse_args()
    try:
        report = await measure_provider(args.provider, args.trials, Decimal(args.budget_usd))
    except (InvalidOperation, ValueError, TimeoutError) as exc:
        # Validation errors may contain credential values.
        parser.error("Check testing configuration, timeout and budget. " + type(exc).__name__)
    print(json.dumps(report, indent=2))
    if report["summary"]["provider_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
