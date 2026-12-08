"""Elicitation walkthrough: high-risk actions pause, a human answers.

Run from the repo root:

    python examples/elicitation_walkthrough.py

Six actions against the elicitation policy pack in
examples/policies/elicitation-high-risk.yaml. The send, pay, delete,
and publish actions come back as approve decisions, so each one is
turned into a confirmation request and handed to a scripted human
(the responder functions below). One human confirms, one declines,
one cancels. The over-limit payment and the read show the other two
shapes: a hard deny that never becomes a question, and an allow that
never needs one.

In a real deployment the responder is your UI: a terminal prompt, a
chat card, a web form. Here it is a function that prints the question
and returns a canned answer, so you can watch the whole flow.
"""

from pathlib import Path

from agent_policy_kit import build_elicitation, elicit, evaluate, load_policy

POLICY = Path(__file__).parent / "policies" / "elicitation-high-risk.yaml"


def scripted(answer):
    """A responder that prints the question and returns a canned answer."""

    def respond(request):
        print(f"  question: {request.message}")
        return answer

    return respond


def run(label, action, responder=None):
    policy = load_policy(POLICY)
    decision = evaluate(policy, action)
    print(f"{label}: decision {decision.decision} (rule: {decision.rule})")
    if decision.decision != "approve":
        print(f"  proceed: {decision.decision == 'allow'} (no question asked)")
        print()
        return
    request = build_elicitation(decision)
    print(f"  schema requires: {request.requested_schema['required']}")
    outcome = elicit(decision, responder)
    print(f"  outcome: {outcome.status}, proceed: {outcome.proceed}")
    print()


def main() -> None:
    run(
        "email send to a customer",
        {
            "agent": "support-bot",
            "tool": "email.send",
            "args": {"to": "customer@example.com", "subject": "Your refund is on its way"},
        },
        scripted({"action": "accept", "content": {"confirm": True, "note": "read it, fine"}}),
    )
    run(
        "delete a scratch export",
        {
            "agent": "data-bot",
            "tool": "file.delete",
            "args": {"path": "exports/scratch.csv"},
        },
        scripted({"action": "decline"}),
    )
    run(
        "publish a blog post",
        {
            "agent": "docs-bot",
            "tool": "content.publish",
            "args": {"slug": "december-notes", "channel": "blog"},
        },
        scripted({"action": "cancel"}),
    )
    run(
        "pay an invoice for $250",
        {
            "agent": "ops-bot",
            "tool": "payment.pay",
            "args": {"amount": 250, "currency": "USD", "to": "vendor@example.com"},
        },
        scripted(True),
    )
    run(
        "pay an invoice for $5,000",
        {
            "agent": "ops-bot",
            "tool": "payment.pay",
            "args": {"amount": 5000, "currency": "USD", "to": "vendor@example.com"},
        },
    )
    run(
        "read a file",
        {"agent": "data-bot", "tool": "file.read", "args": {"path": "exports/report.csv"}},
    )


if __name__ == "__main__":
    main()
