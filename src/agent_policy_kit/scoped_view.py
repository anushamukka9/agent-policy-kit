"""Scoped views over API records, decided by a policy.

The pattern this module implements is simple and, in my experience,
badly underused: do not rewrite your API to add authorization.
Instead, sit one layer in front of the records it already returns,
ask the policy whether this caller may do this action at all, check
that the caller's token actually carries the scope the action needs,
and then hand back only the fields that scope is allowed to see.

Three gates, in order:

1. Policy gate. ``evaluate`` decides allow, deny, or approve for the
   action. Deny returns no records. Approve returns no records
   either: data does not leak while a human is still deciding.
2. Scope gate. The caller presents scopes, plain strings like
   ``tickets.read``. The action names the one scope it needs, and a
   scope only counts when it matches exactly or by glob (so
   ``tickets.*`` covers ``tickets.read``). A policy allow with the
   wrong token scope is still a no.
3. Field filter. Each tool names the fields its callers may see.
   Anything not named is dropped, and fields listed as sensitive are
   dropped even when a tool list names them by mistake, unless the
   tool is explicitly cleared for sensitive fields.

The result is a :class:`ScopedResult`: the decision, whether the
scope gate passed, and the filtered records. The original records
are never mutated.
"""

from __future__ import annotations

import copy
import fnmatch
from dataclasses import dataclass, field
from typing import Any

from agent_policy_kit.engine import Decision, evaluate
from agent_policy_kit.policy import Policy

DEFAULT_SENSITIVE_FIELDS = ("password", "secret", "token", "internal_notes")


@dataclass
class ScopedResult:
    """The outcome of asking for a scoped view of some records."""

    decision: Decision
    scope_ok: bool
    records: list[dict[str, Any]] = field(default_factory=list)

    @property
    def allowed(self) -> bool:
        """True only when both gates passed and records were released."""
        return self.decision.decision == "allow" and self.scope_ok


def scope_matches(presented: list[str] | tuple[str, ...], needed: str) -> bool:
    """True when any presented scope matches the needed scope.

    Matching is exact or glob based, case sensitive, the same rule
    the policy engine uses for tool names. An empty presented list
    never matches: no token, no scope, no data.
    """
    return any(fnmatch.fnmatchcase(needed, scope) for scope in presented)


def filter_record(
    record: dict[str, Any],
    visible_fields: list[str] | tuple[str, ...],
    sensitive_fields: tuple[str, ...] = DEFAULT_SENSITIVE_FIELDS,
    allow_sensitive: bool = False,
) -> dict[str, Any]:
    """Return a copy of one record holding only the visible fields.

    Field order follows the record, not the field list, so a filtered
    view reads like the original API response, just shorter. Nested
    dicts are copied, never shared with the caller's original.
    """
    visible = set(visible_fields)
    out: dict[str, Any] = {}
    for key, value in record.items():
        if key not in visible:
            continue
        if key in sensitive_fields and not allow_sensitive:
            continue
        out[key] = copy.deepcopy(value)
    return out


def scoped_view(
    policy: Policy,
    action: dict[str, Any],
    records: list[dict[str, Any]],
    *,
    presented_scopes: list[str] | tuple[str, ...],
    needed_scope: str,
    visible_fields: dict[str, list[str] | tuple[str, ...]],
    sensitive_fields: tuple[str, ...] = DEFAULT_SENSITIVE_FIELDS,
    sensitive_tools: tuple[str, ...] = (),
) -> ScopedResult:
    """Run all three gates and return the scoped view for an action.

    ``visible_fields`` maps a tool name (exact or glob) to the fields
    callers of that tool may see. The first matching entry wins, in
    insertion order. A tool with no entry sees no fields at all,
    which is the safe default for a tool nobody scoped yet.

    ``sensitive_tools`` names tools (exact or glob) that are cleared
    to see sensitive fields when their field list names them. Every
    other tool loses sensitive fields even if its list names them.
    """
    decision = evaluate(policy, action)
    scope_ok = scope_matches(presented_scopes, needed_scope)
    if decision.decision != "allow":
        return ScopedResult(decision=decision, scope_ok=scope_ok, records=[])
    if not scope_ok:
        return ScopedResult(decision=decision, scope_ok=False, records=[])

    tool = str(action.get("tool", ""))
    fields_for_tool: list[str] | tuple[str, ...] = ()
    for pattern, names in visible_fields.items():
        if fnmatch.fnmatchcase(tool, pattern):
            fields_for_tool = names
            break
    allow_sensitive = any(fnmatch.fnmatchcase(tool, pat) for pat in sensitive_tools)
    filtered = [
        filter_record(
            record,
            fields_for_tool,
            sensitive_fields=sensitive_fields,
            allow_sensitive=allow_sensitive,
        )
        for record in records
    ]
    return ScopedResult(decision=decision, scope_ok=True, records=filtered)
