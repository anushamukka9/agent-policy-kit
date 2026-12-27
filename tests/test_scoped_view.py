"""Tests for the scoped RBAC view: policy gate, scope gate, field filter."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agent_policy_kit import load_policy, scoped_view  # noqa: E402
from agent_policy_kit.scoped_view import filter_record, scope_matches  # noqa: E402

HERE = Path(__file__).resolve().parent
POLICY = HERE.parent / "examples" / "policies" / "scoped-rbac.yaml"

RECORDS = [
    {
        "id": "T-1",
        "subject": "Help",
        "status": "open",
        "assignee": "support-bot",
        "customer_email": "a@example.com",
        "internal_notes": "note",
    }
]
VISIBLE = {"tickets.read": ("id", "subject", "status", "assignee")}


def _view(**overrides):
    kwargs = {
        "presented_scopes": ["tickets.read"],
        "needed_scope": "tickets.read",
        "visible_fields": VISIBLE,
    }
    kwargs.update(overrides)
    action = kwargs.pop("action", {"agent": "reader-ana", "tool": "tickets.read", "args": {}})
    return scoped_view(load_policy(POLICY), action, RECORDS, **kwargs)


def test_scope_matches_exact_and_glob():
    assert scope_matches(["tickets.read"], "tickets.read")
    assert scope_matches(["tickets.*"], "tickets.read")
    assert not scope_matches(["tickets.read"], "tickets.comment")
    assert not scope_matches([], "tickets.read")


def test_allow_with_scope_releases_only_visible_fields():
    result = _view()
    assert result.allowed
    assert result.records == [
        {"id": "T-1", "subject": "Help", "status": "open", "assignee": "support-bot"}
    ]
    # The original record is untouched.
    assert RECORDS[0]["customer_email"] == "a@example.com"


def test_allow_with_wrong_scope_releases_nothing():
    result = _view(presented_scopes=["tickets.comment"], needed_scope="tickets.read")
    assert result.decision.decision == "allow"
    assert not result.scope_ok
    assert result.records == []


def test_deny_releases_nothing():
    result = _view(action={"agent": "reader-ana", "tool": "tickets.delete", "args": {}})
    assert result.decision.decision == "deny"
    assert result.records == []


def test_approve_releases_nothing_while_a_human_decides():
    result = _view(
        action={"agent": "reader-ana", "tool": "tickets.admin.close", "args": {}},
        presented_scopes=["tickets.admin.close"],
        needed_scope="tickets.admin.close",
    )
    assert result.decision.decision == "approve"
    assert result.records == []


def test_sensitive_field_dropped_even_when_listed():
    record = {"id": "T-1", "internal_notes": "note"}
    assert filter_record(record, ("id", "internal_notes")) == {"id": "T-1"}
    cleared = filter_record(record, ("id", "internal_notes"), allow_sensitive=True)
    assert cleared == {"id": "T-1", "internal_notes": "note"}


def test_tool_with_no_field_entry_sees_no_fields():
    result = scoped_view(
        load_policy(POLICY),
        {"agent": "writer-max", "tool": "tickets.comment", "args": {}},
        RECORDS,
        presented_scopes=["tickets.comment"],
        needed_scope="tickets.comment",
        visible_fields=VISIBLE,
    )
    assert result.allowed
    assert result.records == [{}]


def test_walkthrough_example_runs(capsys):
    example = HERE.parent / "examples" / "scoped_rbac_walkthrough.py"
    code = example.read_text(encoding="utf-8")
    namespace = {"__name__": "__main__", "__file__": str(example)}
    exec(compile(code, str(example), "exec"), namespace)
    out = capsys.readouterr().out
    assert "records released: 2" in out
    assert "records released: 0" in out
    assert "customer@example.com" not in out
