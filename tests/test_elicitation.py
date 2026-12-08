"""Elicitation requests, outcomes, and the high-risk policy pack."""

from pathlib import Path

import pytest

from agent_policy_kit import (
    build_elicitation,
    elicit,
    evaluate,
    interpret_response,
    load_policy,
)

PACK = (
    Path(__file__).resolve().parent.parent / "examples" / "policies" / "elicitation-high-risk.yaml"
)


def _decision(action):
    return evaluate(load_policy(PACK), action)


def test_build_from_approve_names_tool_and_args():
    decision = _decision({"agent": "ops-bot", "tool": "payment.pay", "args": {"amount": 250}})
    assert decision.decision == "approve"
    request = build_elicitation(decision)
    assert "payment.pay" in request.message
    assert "amount=250" in request.message
    assert request.rule == "pay-needs-confirmation"
    assert request.requested_schema["required"] == ["confirm"]


def test_build_rejects_allow_and_deny():
    allow = _decision({"agent": "a", "tool": "file.read", "args": {"path": "x"}})
    deny = _decision({"agent": "a", "tool": "payment.pay", "args": {"amount": 5000}})
    with pytest.raises(ValueError):
        build_elicitation(allow)
    with pytest.raises(ValueError):
        build_elicitation(deny)


def test_request_to_dict_is_mcp_shaped():
    decision = _decision({"agent": "a", "tool": "email.send", "args": {"to": "x@y.z"}})
    data = build_elicitation(decision).to_dict()
    assert data["method"] == "elicitation/create"
    assert data["params"]["mode"] == "form"
    assert data["params"]["requestedSchema"]["type"] == "object"


def test_accept_confirm_proceeds():
    outcome = interpret_response({"action": "accept", "content": {"confirm": True}})
    assert outcome.status == "confirmed"
    assert outcome.proceed is True


def test_accept_without_confirm_declines():
    outcome = interpret_response(
        {"action": "accept", "content": {"confirm": False, "note": "not this one"}}
    )
    assert outcome.status == "declined"
    assert outcome.proceed is False
    assert outcome.note == "not this one"


def test_decline_and_cancel_never_proceed():
    assert interpret_response({"action": "decline"}).proceed is False
    outcome = interpret_response({"action": "cancel"})
    assert outcome.status == "cancelled"
    assert outcome.proceed is False


def test_bool_shorthand():
    assert interpret_response(True).proceed is True
    assert interpret_response(False).status == "declined"


def test_malformed_responses_raise():
    with pytest.raises(ValueError):
        interpret_response({"action": "accept", "content": {}})
    with pytest.raises(ValueError):
        interpret_response({"action": "accept", "content": {"confirm": "yes"}})
    with pytest.raises(ValueError):
        interpret_response({"action": "shrug"})
    with pytest.raises(ValueError):
        interpret_response("yes")


def test_elicit_hands_request_to_responder():
    decision = _decision({"agent": "a", "tool": "file.delete", "args": {"path": "x.csv"}})
    seen = {}

    def responder(request):
        seen["message"] = request.message
        return {"action": "accept", "content": {"confirm": True}}

    outcome = elicit(decision, responder)
    assert outcome.proceed is True
    assert "file.delete" in seen["message"]


def test_elicit_keyboard_interrupt_is_a_cancel():
    decision = _decision({"agent": "a", "tool": "content.publish", "args": {"slug": "s"}})

    def responder(request):
        raise KeyboardInterrupt

    outcome = elicit(decision, responder)
    assert outcome.status == "cancelled"
    assert outcome.proceed is False


@pytest.mark.parametrize(
    "tool,args",
    [
        ("email.send", {"to": "x@y.z"}),
        ("chat.post", {"channel": "general"}),
        ("payment.pay", {"amount": 10}),
        ("payment.pay", {"amount": 1000}),
        ("file.delete", {"path": "a.csv"}),
        ("content.publish", {"slug": "post"}),
    ],
)
def test_pack_pauses_high_risk_actions(tool, args):
    decision = _decision({"agent": "a", "tool": tool, "args": args})
    assert decision.decision == "approve"


def test_pack_denies_out_of_bounds_without_a_question():
    over = _decision({"agent": "a", "tool": "payment.pay", "args": {"amount": 1001}})
    assert over.decision == "deny"
    protected = _decision(
        {"agent": "a", "tool": "file.delete", "args": {"path": "k", "protected": True}}
    )
    assert protected.decision == "deny"


def test_pack_allows_reads_and_denies_the_rest():
    for tool in ("file.read", "ticket.list", "kb.search"):
        decision = _decision({"agent": "a", "tool": tool, "args": {}})
        assert decision.decision == "allow", tool
    unknown = _decision({"agent": "a", "tool": "shell.exec", "args": {"cmd": "ls"}})
    assert unknown.decision == "deny"
