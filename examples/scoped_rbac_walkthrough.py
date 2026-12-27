"""Layer scoped RBAC onto a small tickets API, with no auth rewrite.

Run from the repo root:

    python examples/scoped_rbac_walkthrough.py

The API below is deliberately ordinary: an in-memory list of ticket
dicts, the kind of rows any small service already returns, including
fields no agent should ever see (customer email, internal notes).
Nothing in the API changes. The scoped view sits in front of it:

1. The policy decides whether the agent may use the tool at all.
2. The caller's token must carry the scope the action needs.
3. The caller gets only the fields that tool is allowed to see.

Watch the four callers. The reader gets a short, safe view. The
support bot gets the same view for its own tickets. The writer has a
policy allow for commenting but the wrong token scope, so it gets
nothing. And the admin action comes back as approve, which also
releases nothing: data waits until a human has decided.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agent_policy_kit import load_policy, scoped_view  # noqa: E402

HERE = Path(__file__).resolve().parent
POLICY = HERE / "policies" / "scoped-rbac.yaml"

# The existing API, unchanged. Full rows, sensitive fields included.
TICKETS = [
    {
        "id": "T-1042",
        "subject": "Refund never arrived",
        "status": "open",
        "assignee": "support-bot",
        "customer_email": "customer@example.com",
        "internal_notes": "Customer called twice, be kind.",
    },
    {
        "id": "T-1043",
        "subject": "Export button spins forever",
        "status": "open",
        "assignee": "support-bot",
        "customer_email": "other@example.com",
        "internal_notes": "Known bug, fix is in review.",
    },
]

# Gate three: the fields each tool may hand back. Note that
# tickets.read names internal_notes nowhere, and even if it did,
# scoped_view drops sensitive fields for tools that are not cleared.
VISIBLE_FIELDS = {
    "tickets.read": ("id", "subject", "status", "assignee"),
    "tickets.comment": ("id", "subject", "status"),
}


def show(label: str, result) -> None:
    decision = result.decision
    print(f"== {label} ==")
    print(f"policy: {decision.decision} via {decision.rule or '(policy default)'}")
    print(f"scope gate passed: {result.scope_ok}")
    print(f"records released: {len(result.records)}")
    for record in result.records:
        print(f"  {record}")
    print()


def main_example() -> None:
    policy = load_policy(POLICY)

    reader = scoped_view(
        policy,
        {"agent": "reader-ana", "tool": "tickets.read", "args": {}},
        TICKETS,
        presented_scopes=["tickets.read"],
        needed_scope="tickets.read",
        visible_fields=VISIBLE_FIELDS,
    )
    show("reader-ana reads tickets with a read scope", reader)

    bot = scoped_view(
        policy,
        {"agent": "support-bot", "tool": "tickets.read", "args": {"assignee": "support-bot"}},
        TICKETS,
        presented_scopes=["tickets.read"],
        needed_scope="tickets.read",
        visible_fields=VISIBLE_FIELDS,
    )
    show("support-bot reads its own tickets", bot)

    writer = scoped_view(
        policy,
        {"agent": "writer-max", "tool": "tickets.comment", "args": {}},
        TICKETS,
        presented_scopes=["tickets.read"],
        needed_scope="tickets.comment",
        visible_fields=VISIBLE_FIELDS,
    )
    show("writer-max comments, but its token only carries a read scope", writer)

    admin = scoped_view(
        policy,
        {"agent": "reader-ana", "tool": "tickets.admin.close", "args": {}},
        TICKETS,
        presented_scopes=["tickets.admin.close"],
        needed_scope="tickets.admin.close",
        visible_fields=VISIBLE_FIELDS,
    )
    show("reader-ana tries an admin close, which needs a human first", admin)

    print("The full rows never left the API. Email addresses and internal")
    print("notes stayed home in every case above, including the allows.")


if __name__ == "__main__":
    main_example()
