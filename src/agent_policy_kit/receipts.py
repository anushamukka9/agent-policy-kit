"""Signed decision receipts.

An audit log line says what the policy decided, but a plain JSONL
line can be edited after the fact and nobody can tell. A receipt is
the portable version of that line: one decision, signed at the moment
it is made, that anyone holding the key can verify later, in another
tool, on another machine, without trusting the log it travelled in.

:func:`issue_receipt` takes a :class:`~agent_policy_kit.engine.Decision`
and a shared secret key and returns a :class:`Receipt`: the call
(the action dict), the decision, the rule that decided it, the
policy, the reason, and the time, plus an HMAC-SHA256 signature over
a canonical rendering of all of those fields. Change any field, by
one character, and :func:`verify_receipt` says no.

This is the signed audit record the pre-action authorization work
keeps asking for: not just a log of what happened after the fact,
but a small proof, issued before the action runs, of what the policy
said and why.

Honest limits, stated up front:

- HMAC is symmetric. Anyone who holds the key can both verify and
  forge receipts. That fits a team that issues and audits its own
  receipts. It does not fit proving a decision to a third party who
  should not be able to mint their own; that needs asymmetric
  signatures, which are not in this module.
- A receipt proves the record has not changed since it was signed.
  It does not prove the action actually ran, or ran the way the
  receipt describes. It signs the decision, not the world.
- ``issued_at`` is signed, but it is only as trustworthy as the
  clock of the machine that issued the receipt.
- Key handling is your code: where the key lives, who can read it,
  and when it rotates. :func:`generate_key` makes a fresh one; the
  rest is on you. A leaked key means every receipt under it is
  suspect, so treat it like any other secret.

Receipts are plain JSON. They can ride in the audit log, a ticket,
or a file of their own, and :mod:`agent_audit` style tooling can
verify and chain them later without this library in the loop, as
long as it follows docs/receipts.md.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_policy_kit.engine import Decision

RECEIPT_VERSION = 1
ALGORITHM = "HMAC-SHA256"
MIN_KEY_BYTES = 16

_SIGNED_FIELDS = (
    "version",
    "algorithm",
    "policy",
    "rule",
    "decision",
    "reason",
    "action",
    "issued_at",
)


def _normalize_key(key: str | bytes) -> bytes:
    if isinstance(key, str):
        raw = key.encode("utf-8")
    elif isinstance(key, (bytes, bytearray)):
        raw = bytes(key)
    else:
        raise TypeError(f"receipt key must be str or bytes, got {type(key).__name__}")
    if len(raw) < MIN_KEY_BYTES:
        raise ValueError(
            f"receipt key is too short ({len(raw)} bytes); use at least "
            f"{MIN_KEY_BYTES} bytes, or generate_key() for a fresh one"
        )
    return raw


def generate_key() -> str:
    """Return a fresh random receipt key as a hex string.

    Store it like any other secret. Losing it means old receipts can
    no longer be verified; leaking it means anyone can mint receipts
    that verify.
    """
    return secrets.token_hex(32)


def _canonical(payload: dict[str, Any]) -> bytes:
    """The one rendering of a payload that gets signed.

    Sorted keys, tight separators, UTF-8. Verification rebuilds this
    exact rendering from the receipt fields, so a receipt written by
    any tool that follows docs/receipts.md verifies here, and the
    other way around.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _sign(payload: dict[str, Any], key: bytes) -> str:
    return hmac.new(key, _canonical(payload), hashlib.sha256).hexdigest()


def _receipt_id(payload: dict[str, Any]) -> str:
    digest = hashlib.sha256(_canonical(payload)).hexdigest()
    return f"rcpt-{digest[:16]}"


@dataclass
class Receipt:
    """One signed policy decision.

    ``signature`` covers every other field except ``receipt_id``,
    which is derived from the signed payload. Build these with
    :func:`issue_receipt`, not by hand: a hand-built receipt will
    not verify.
    """

    policy: str
    rule: str | None
    decision: str
    reason: str
    action: dict[str, Any]
    issued_at: str
    signature: str
    receipt_id: str
    version: int = RECEIPT_VERSION
    algorithm: str = ALGORITHM

    def _payload(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "algorithm": self.algorithm,
            "policy": self.policy,
            "rule": self.rule,
            "decision": self.decision,
            "reason": self.reason,
            "action": self.action,
            "issued_at": self.issued_at,
        }

    def to_dict(self) -> dict[str, Any]:
        """The receipt as a plain JSON-ready dict."""
        return {**self._payload(), "receipt_id": self.receipt_id, "signature": self.signature}

    def to_json(self) -> str:
        """The receipt as one JSON line, ready for a JSONL file."""
        return json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Receipt:
        """Rebuild a receipt from :meth:`to_dict` output.

        Raises ``ValueError`` when a field is missing or has the
        wrong shape. A receipt that parses is not necessarily a
        receipt that verifies; that is :func:`verify_receipt`'s job.
        """
        if not isinstance(data, dict):
            raise ValueError(f"receipt must be a dict, got {type(data).__name__}")
        missing = [
            name for name in (*_SIGNED_FIELDS, "receipt_id", "signature") if name not in data
        ]
        if missing:
            raise ValueError(f"receipt is missing fields: {', '.join(missing)}")
        if not isinstance(data["action"], dict):
            raise ValueError("receipt 'action' must be a dict")
        for name in ("policy", "decision", "reason", "issued_at", "receipt_id", "signature"):
            if not isinstance(data[name], str):
                raise ValueError(f"receipt '{name}' must be a string")
        if data["rule"] is not None and not isinstance(data["rule"], str):
            raise ValueError("receipt 'rule' must be a string or null")
        return cls(
            policy=data["policy"],
            rule=data["rule"],
            decision=data["decision"],
            reason=data["reason"],
            action=data["action"],
            issued_at=data["issued_at"],
            signature=data["signature"],
            receipt_id=data["receipt_id"],
            version=data["version"],
            algorithm=data["algorithm"],
        )

    @classmethod
    def from_json(cls, text: str) -> Receipt:
        """Rebuild a receipt from :meth:`to_json` output."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"receipt is not valid JSON: {exc}") from exc
        return cls.from_dict(data)


@dataclass
class VerificationResult:
    """The outcome of checking one receipt.

    ``ok`` is the whole story most callers need. ``errors`` names
    every problem found, in plain words, for the caller who has to
    explain a failure to a human. ``receipt`` is the parsed receipt
    when parsing succeeded, signed or not.
    """

    ok: bool
    errors: list[str] = field(default_factory=list)
    receipt: Receipt | None = None


def _format_time(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat()


def issue_receipt(
    decision: Decision,
    key: str | bytes,
    issued_at: datetime | str | None = None,
) -> Receipt:
    """Sign one policy decision and return its receipt.

    ``issued_at`` defaults to now (UTC). Pass a datetime or an
    ISO-8601 string to stamp a decision made at a known time, for
    example when replaying a recorded call set.
    """
    raw_key = _normalize_key(key)
    if issued_at is None:
        stamp = _format_time(datetime.now(timezone.utc))
    elif isinstance(issued_at, datetime):
        stamp = _format_time(issued_at)
    else:
        stamp = str(issued_at)
    payload: dict[str, Any] = {
        "version": RECEIPT_VERSION,
        "algorithm": ALGORITHM,
        "policy": decision.policy,
        "rule": decision.rule,
        "decision": decision.decision,
        "reason": decision.reason,
        "action": decision.action,
        "issued_at": stamp,
    }
    return Receipt(
        policy=decision.policy,
        rule=decision.rule,
        decision=decision.decision,
        reason=decision.reason,
        action=decision.action,
        issued_at=stamp,
        signature=_sign(payload, raw_key),
        receipt_id=_receipt_id(payload),
    )


def verify_receipt(receipt: Receipt | dict[str, Any] | str, key: str | bytes) -> VerificationResult:
    """Check one receipt against the key.

    Accepts a :class:`Receipt`, its dict form, or its JSON line.
    Never raises for a bad receipt: a malformed, altered, reordered
    field set, or wrong-key receipt comes back as ``ok=False`` with
    the reasons in ``errors``. (A bad *key*, too short or the wrong
    type, still raises: that is a caller bug, not a bad receipt.)
    """
    raw_key = _normalize_key(key)
    if isinstance(receipt, str):
        try:
            receipt = Receipt.from_json(receipt)
        except ValueError as exc:
            return VerificationResult(ok=False, errors=[str(exc)])
    elif isinstance(receipt, dict):
        try:
            receipt = Receipt.from_dict(receipt)
        except ValueError as exc:
            return VerificationResult(ok=False, errors=[str(exc)])
    errors: list[str] = []
    if receipt.version != RECEIPT_VERSION:
        errors.append(f"unsupported receipt version {receipt.version!r}")
    if receipt.algorithm != ALGORITHM:
        errors.append(f"unsupported receipt algorithm {receipt.algorithm!r}")
    try:
        datetime.fromisoformat(receipt.issued_at)
    except ValueError:
        errors.append(f"issued_at {receipt.issued_at!r} is not an ISO-8601 timestamp")
    payload = receipt._payload()
    if receipt.receipt_id != _receipt_id(payload):
        errors.append("receipt_id does not match the receipt contents")
    expected = _sign(payload, raw_key)
    if not hmac.compare_digest(expected, receipt.signature):
        errors.append("signature does not match the receipt contents under this key")
    return VerificationResult(ok=not errors, errors=errors, receipt=receipt)


def verify_receipts(receipts: Any, key: str | bytes) -> tuple[bool, list[VerificationResult]]:
    """Verify a batch of receipts. Returns (all_ok, per-receipt results)."""
    results = [verify_receipt(item, key) for item in receipts]
    return all(result.ok for result in results), results


def write_receipts(path: str | Path, receipts: Any) -> None:
    """Write receipts to a JSONL file, one receipt per line."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for receipt in receipts:
            if not isinstance(receipt, Receipt):
                receipt = Receipt.from_dict(receipt)
            fh.write(receipt.to_json() + "\n")


def read_receipts(path: str | Path) -> list[Receipt]:
    """Read receipts written by :func:`write_receipts`.

    Raises ``ValueError`` on the first line that is not a receipt;
    verify each returned receipt before trusting it.
    """
    path = Path(path)
    receipts = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            receipts.append(Receipt.from_json(line))
    return receipts
