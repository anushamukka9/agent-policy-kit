"""In-flow human confirmation, in the style of MCP elicitation.

The ``approve`` decision in :mod:`agent_policy_kit.approvals` is a
ticket: the action waits in a store until a human comes back, maybe
much later. Some actions want a different shape. The human is right
there in the session, the agent is about to send, pay, delete, or
publish, and the right move is to pause and ask that person, now:
"here is exactly what I am about to do, do you want me to?"

That pause is what MCP calls elicitation, and it is what this module
builds. :func:`build_elicitation` turns an ``approve`` decision into
a small structured request: a plain message naming the tool and the
arguments, and a requested schema with one required field, a boolean
``confirm``. :func:`elicit` hands that request to a responder you
supply (a terminal prompt, a chat card, a web form, a test double)
and interprets the answer.

The outcomes follow the MCP shape:

- ``accept`` with ``confirm: true`` means confirmed, proceed.
- ``accept`` with ``confirm: false`` means declined, do not proceed.
- ``decline`` means the human said no, do not proceed.
- ``cancel`` means the human walked away, do not proceed.

There is no timeout outcome that proceeds. A responder that raises,
or a dialog nobody answers, is the caller's problem to turn into a
cancel. Silence is never consent here either, same as the approval
store.

This module does no I/O and shows no UI. It builds the request and
reads the answer; how the question reaches the human is your code.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from agent_policy_kit.engine import Decision

ACTIONS = ("accept", "decline", "cancel")


@dataclass
class ElicitationRequest:
    """One confirmation question, ready to hand to a human."""

    policy: str
    rule: str | None
    action: dict[str, Any]
    message: str
    requested_schema: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """The request as a plain dict, MCP elicitation shaped."""
        return {
            "method": "elicitation/create",
            "params": {
                "mode": "form",
                "message": self.message,
                "requestedSchema": self.requested_schema,
            },
            "policy": self.policy,
            "rule": self.rule,
            "action": self.action,
        }


@dataclass
class ElicitationOutcome:
    """What the human said, and whether the action may proceed."""

    status: str  # confirmed | declined | cancelled
    proceed: bool
    note: str = ""


def _summarize(action: dict[str, Any]) -> str:
    tool = action.get("tool", "(unknown tool)")
    agent = action.get("agent", "(unknown agent)")
    args = action.get("args") or {}
    parts = [f"{agent} wants to run {tool}"]
    if args:
        rendered = ", ".join(f"{key}={value!r}" for key, value in sorted(args.items()))
        parts.append(f"with {rendered}")
    resource = action.get("resource")
    if resource:
        parts.append(f"on {resource}")
    return " ".join(parts) + "."


def build_elicitation(decision: Decision) -> ElicitationRequest:
    """Build a confirmation request from an ``approve`` decision.

    Raises ``ValueError`` for allow and deny decisions: those need no
    question, and building one anyway would train a human to rubber
    stamp actions the policy already settled.
    """
    if decision.decision != "approve":
        raise ValueError(f"elicitation is only for approve decisions, got '{decision.decision}'")
    action = decision.action
    message = (
        f"{_summarize(action)} The policy rule '{decision.rule}' says a human "
        "has to confirm this one before it runs. Confirm?"
    )
    schema = {
        "type": "object",
        "properties": {
            "confirm": {
                "type": "boolean",
                "description": "True runs the action exactly as shown. False stops it.",
            },
            "note": {
                "type": "string",
                "description": "Optional note for the audit log.",
            },
        },
        "required": ["confirm"],
    }
    return ElicitationRequest(
        policy=decision.policy,
        rule=decision.rule,
        action=action,
        message=message,
        requested_schema=schema,
    )


def interpret_response(response: Any) -> ElicitationOutcome:
    """Interpret a responder's answer. See the module docstring.

    A plain ``True`` or ``False`` is accepted as shorthand for an
    accept with that confirm value, which keeps tests and simple
    prompts short. Anything malformed raises ``ValueError`` instead
    of guessing: a confirmation you cannot parse is not a yes.
    """
    if isinstance(response, bool):
        if response:
            return ElicitationOutcome(status="confirmed", proceed=True)
        return ElicitationOutcome(status="declined", proceed=False)
    if not isinstance(response, dict):
        raise ValueError(f"elicitation response must be a dict or bool, got {type(response)}")
    action = response.get("action")
    if action not in ACTIONS:
        raise ValueError(f"elicitation response action must be one of {ACTIONS}, got {action!r}")
    if action == "cancel":
        return ElicitationOutcome(status="cancelled", proceed=False)
    if action == "decline":
        return ElicitationOutcome(status="declined", proceed=False)
    content = response.get("content") or {}
    if not isinstance(content, dict) or "confirm" not in content:
        raise ValueError("an accept response needs content with a 'confirm' field")
    confirm = content["confirm"]
    if not isinstance(confirm, bool):
        raise ValueError(f"'confirm' must be true or false, got {confirm!r}")
    note = content.get("note") or ""
    if confirm:
        return ElicitationOutcome(status="confirmed", proceed=True, note=str(note))
    return ElicitationOutcome(status="declined", proceed=False, note=str(note))


def elicit(
    decision: Decision,
    responder: Callable[[ElicitationRequest], Any],
) -> ElicitationOutcome:
    """Build the request, ask ``responder``, interpret the answer.

    ``responder`` receives the :class:`ElicitationRequest` and returns
    a response in the shape :func:`interpret_response` accepts. If the
    responder raises ``KeyboardInterrupt``, that is a cancel, not a
    crash: the human walked away mid question.
    """
    request = build_elicitation(decision)
    try:
        response = responder(request)
    except KeyboardInterrupt:
        return ElicitationOutcome(status="cancelled", proceed=False)
    return interpret_response(response)
