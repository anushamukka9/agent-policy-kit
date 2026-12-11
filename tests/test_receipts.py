"""Tests for signed decision receipts."""

import json
from datetime import datetime, timezone

import pytest

from agent_policy_kit import (
    Decision,
    Receipt,
    generate_key,
    issue_receipt,
    load_policy,
    read_receipts,
    verify_receipt,
    verify_receipts,
    write_receipts,
)

KEY = "test-key-that-is-long-enough"
OTHER_KEY = "other-key-that-is-long-enough"
STAMP = datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc)


def make_decision(**overrides):
    base = {
        "decision": "deny",
        "rule": "no-big-payments",
        "reason": "rule 'no-big-payments' matched (tool, args.amount) -> deny",
        "policy": "support-bot-policy",
        "action": {
            "agent": "support-bot",
            "tool": "payment.pay",
            "args": {"amount": 5000, "currency": "USD"},
            "resource": "payments/prod",
        },
    }
    base.update(overrides)
    return Decision(**base)


def test_issue_and_verify_round_trip():
    receipt = issue_receipt(make_decision(), KEY, issued_at=STAMP)
    result = verify_receipt(receipt, KEY)
    assert result.ok
    assert result.errors == []
    assert result.receipt is receipt
    assert receipt.decision == "deny"
    assert receipt.rule == "no-big-payments"
    assert receipt.issued_at == "2026-12-10T14:30:00+00:00"
    assert receipt.receipt_id.startswith("rcpt-")
    assert receipt.version == 1
    assert receipt.algorithm == "HMAC-SHA256"


def test_default_stamp_is_utc_now():
    receipt = issue_receipt(make_decision(), KEY)
    parsed = datetime.fromisoformat(receipt.issued_at)
    assert parsed.tzinfo is not None
    assert verify_receipt(receipt, KEY).ok


def test_receipt_from_a_real_evaluation(tmp_path):
    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(
        "name: p\n"
        "default: deny\n"
        "rules:\n"
        "  - name: reads-ok\n"
        "    decision: allow\n"
        "    match:\n"
        "      tool: 'files.read'\n",
        encoding="utf-8",
    )
    policy = load_policy(policy_file)
    from agent_policy_kit import evaluate

    decision = evaluate(policy, {"agent": "a", "tool": "files.read", "args": {}})
    receipt = issue_receipt(decision, KEY, issued_at=STAMP)
    assert verify_receipt(receipt, KEY).ok
    assert receipt.decision == "allow"
    assert receipt.rule == "reads-ok"


def test_rule_is_none_for_a_default_decision():
    receipt = issue_receipt(make_decision(rule=None), KEY, issued_at=STAMP)
    assert receipt.rule is None
    assert verify_receipt(receipt, KEY).ok


def test_json_round_trip():
    receipt = issue_receipt(make_decision(), KEY, issued_at=STAMP)
    rebuilt = Receipt.from_json(receipt.to_json())
    assert rebuilt == receipt
    assert verify_receipt(rebuilt, KEY).ok
    assert verify_receipt(receipt.to_json(), KEY).ok
    assert verify_receipt(receipt.to_dict(), KEY).ok


def test_dict_key_order_does_not_matter():
    receipt = issue_receipt(make_decision(), KEY, issued_at=STAMP)
    shuffled = dict(reversed(list(receipt.to_dict().items())))
    assert verify_receipt(shuffled, KEY).ok


@pytest.mark.parametrize(
    "field,value",
    [
        ("decision", "allow"),
        ("rule", "some-other-rule"),
        ("policy", "other-policy"),
        ("reason", "a nicer reason"),
        ("issued_at", "2026-12-10T14:31:00+00:00"),
        ("receipt_id", "rcpt-0000000000000000"),
    ],
)
def test_tampered_field_fails(field, value):
    data = issue_receipt(make_decision(), KEY, issued_at=STAMP).to_dict()
    data[field] = value
    result = verify_receipt(data, KEY)
    assert not result.ok
    assert result.errors


def test_tampered_action_fails():
    data = issue_receipt(make_decision(), KEY, issued_at=STAMP).to_dict()
    data["action"]["args"]["amount"] = 50
    result = verify_receipt(data, KEY)
    assert not result.ok
    assert any("signature" in error for error in result.errors)


def test_tampered_signature_fails():
    data = issue_receipt(make_decision(), KEY, issued_at=STAMP).to_dict()
    data["signature"] = "0" * 64
    assert not verify_receipt(data, KEY).ok


def test_wrong_key_fails():
    receipt = issue_receipt(make_decision(), KEY, issued_at=STAMP)
    result = verify_receipt(receipt, OTHER_KEY)
    assert not result.ok
    assert any("signature" in error for error in result.errors)


def test_missing_field_fails_without_raising():
    data = issue_receipt(make_decision(), KEY, issued_at=STAMP).to_dict()
    del data["signature"]
    result = verify_receipt(data, KEY)
    assert not result.ok
    assert "signature" in result.errors[0]


def test_malformed_json_fails_without_raising():
    result = verify_receipt("{not json", KEY)
    assert not result.ok


def test_unknown_version_and_algorithm_fail():
    data = issue_receipt(make_decision(), KEY, issued_at=STAMP).to_dict()
    data["version"] = 99
    data["algorithm"] = "none"
    result = verify_receipt(data, KEY)
    assert not result.ok
    assert len(result.errors) >= 2


def test_short_key_is_a_caller_error():
    with pytest.raises(ValueError, match="too short"):
        issue_receipt(make_decision(), "short")
    with pytest.raises(ValueError, match="too short"):
        verify_receipt(make_decision().__dict__, "short")


def test_generate_key_verifies_and_is_random():
    key_one, key_two = generate_key(), generate_key()
    assert key_one != key_two
    receipt = issue_receipt(make_decision(), key_one, issued_at=STAMP)
    assert verify_receipt(receipt, key_one).ok
    assert not verify_receipt(receipt, key_two).ok


def test_bytes_key_matches_str_key():
    receipt = issue_receipt(make_decision(), KEY.encode(), issued_at=STAMP)
    assert verify_receipt(receipt, KEY).ok


def test_verify_receipts_batch():
    receipts = [
        issue_receipt(make_decision(), KEY, issued_at=STAMP),
        issue_receipt(make_decision(decision="allow", rule="reads-ok"), KEY, issued_at=STAMP),
    ]
    ok, results = verify_receipts(receipts, KEY)
    assert ok
    assert len(results) == 2
    tampered = receipts[1].to_dict()
    tampered["decision"] = "deny"
    ok, results = verify_receipts([receipts[0], tampered], KEY)
    assert not ok
    assert results[0].ok and not results[1].ok


def test_write_and_read_receipts_file(tmp_path):
    receipts = [
        issue_receipt(make_decision(), KEY, issued_at=STAMP),
        issue_receipt(make_decision(decision="allow", rule="reads-ok"), KEY, issued_at=STAMP),
    ]
    path = tmp_path / "receipts.jsonl"
    write_receipts(path, receipts)
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    for line in lines:
        json.loads(line)
    loaded = read_receipts(path)
    assert loaded == receipts
    ok, _ = verify_receipts(loaded, KEY)
    assert ok
