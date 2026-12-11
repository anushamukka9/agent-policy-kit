"""Receipt walkthrough: sign decisions, verify them later, catch a tamper.

Run from the repo root:

    python examples/receipt_walkthrough.py

Three actions go through the support policy. Each decision gets a
signed receipt at the moment it is made. The receipts are written
to a throwaway JSONL file, read back, and verified: all three pass.
Then one receipt is edited (a deny quietly becomes an allow, the
classic audit-trail rewrite) and verified again: it fails, and the
errors say why.

In a real deployment the key lives in a secrets manager or an
environment variable, not in the example. Here it is a fixed string
so the run is reproducible. Treat real keys like passwords.
"""

import tempfile
from pathlib import Path

from agent_policy_kit import (
    evaluate,
    issue_receipt,
    load_policy,
    read_receipts,
    verify_receipt,
    verify_receipts,
    write_receipts,
)

POLICY = Path(__file__).parent / "policies" / "support-bot.yaml"
KEY = "walkthrough-key-do-not-use-in-production"

ACTIONS = [
    {
        "agent": "support-bot",
        "tool": "tickets.read",
        "args": {"ticket": "T-1042", "assignee": "support-bot"},
    },
    {
        "agent": "support-bot",
        "tool": "refund.issue",
        "args": {"ticket": "T-1042", "amount": 45},
    },
    {
        "agent": "support-bot",
        "tool": "refund.issue",
        "args": {"ticket": "T-1042", "amount": 4500},
    },
]


def main() -> None:
    policy = load_policy(POLICY)
    receipts = []
    for action in ACTIONS:
        decision = evaluate(policy, action)
        receipt = issue_receipt(decision, KEY)
        receipts.append(receipt)
        print(f"{action['tool']}: {decision.decision} (rule: {decision.rule})")
        print(f"  receipt {receipt.receipt_id}, signature {receipt.signature[:16]}...")

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "receipts.jsonl"
        write_receipts(path, receipts)
        loaded = read_receipts(path)
        all_ok, _ = verify_receipts(loaded, KEY)
        print(f"\nreloaded {len(loaded)} receipts from disk, all verify: {all_ok}")

        tampered = loaded[2].to_dict()
        tampered["decision"] = "allow"
        result = verify_receipt(tampered, KEY)
        print(f"tampered receipt (deny rewritten as allow) verifies: {result.ok}")
        for error in result.errors:
            print(f"  - {error}")


if __name__ == "__main__":
    main()
