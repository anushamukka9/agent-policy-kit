# Signed decision receipts

The audit log says what the policy decided. A receipt proves it.
When a decision is issued, `issue_receipt` signs the call, the
decision, the deciding rule, and the time with a shared secret key.
Later, in another tool or on another machine, `verify_receipt`
recomputes the signature and tells you whether the record is exactly
the one that was signed. Edit one character anywhere in it and
verification fails.

This is the format other tools in the suite verify against.
`agent-audit` chains receipts into its hash-linked log and fails
loudly on a missing, altered, or reordered one. Anything that
follows this document can do the same without this library.

## A receipt

```json
{
  "version": 1,
  "algorithm": "HMAC-SHA256",
  "policy": "support-bot-policy",
  "rule": "no-big-payments",
  "decision": "deny",
  "reason": "rule 'no-big-payments' matched (tool, args.amount) -> deny",
  "action": {"agent": "support-bot", "tool": "payment.pay",
             "args": {"amount": 5000, "currency": "USD"},
             "resource": "payments/prod"},
  "issued_at": "2026-12-10T14:30:00+00:00",
  "receipt_id": "rcpt-1f2e3d4c5b6a7980",
  "signature": "9f86d081884c7d659a2feaa0c55ad015..."
}
```

Fields:

| Field | Meaning |
|---|---|
| `version` | Receipt format version. Currently 1. |
| `algorithm` | How the signature was made. Currently `HMAC-SHA256`. |
| `policy` | Name of the policy that decided. |
| `rule` | Name of the deciding rule, or null when the policy default decided. |
| `decision` | `allow`, `deny`, or `approve`. |
| `reason` | The engine's one-sentence explanation, signed like everything else. |
| `action` | The full action dict that was judged, exactly as evaluated. |
| `issued_at` | When the receipt was issued, ISO-8601, UTC. |
| `receipt_id` | `rcpt-` plus the first 16 hex characters of the SHA-256 of the canonical payload (below). Derived, not signed; verification recomputes it. |
| `signature` | HMAC-SHA256 hex digest of the canonical payload under the key. |

## How the signature is computed

The signed payload is every field above except `receipt_id` and
`signature`. Render it as canonical JSON: keys sorted, tight
separators (`,` and `:`), UTF-8, no ASCII escaping. Then:

```
signature = HMAC-SHA256(key, canonical_json(payload)) as hex
receipt_id = "rcpt-" + SHA-256(canonical_json(payload)) hex, first 16 chars
```

That is the whole format. A verifier needs nothing else: parse the
receipt, rebuild the payload, recompute both values, compare the
signature in constant time. Key order in the stored receipt does
not matter, because verification rebuilds the canonical rendering
from the fields, never from the stored bytes.

## Issuing and verifying

```python
import os
from agent_policy_kit import evaluate, issue_receipt, load_policy, verify_receipt

key = os.environ["POLICY_RECEIPT_KEY"]  # at least 16 bytes; generate_key() makes one

policy = load_policy("policy.yaml")
decision = evaluate(policy, action)
receipt = issue_receipt(decision, key)
print(receipt.to_json())  # one JSON line, ready for a log or a ticket

result = verify_receipt(receipt, key)  # Receipt, dict, or JSON line all work
if not result.ok:
    print("do not trust this receipt:", result.errors)
```

`verify_receipt` never raises over a bad receipt. A malformed,
altered, or wrong-key receipt comes back with `ok` False and the
reasons in `errors`, in plain words. A bad key (too short, wrong
type) does raise: that is a caller bug, not a bad receipt.

Batches and files:

```python
from agent_policy_kit import read_receipts, verify_receipts, write_receipts

write_receipts("receipts.jsonl", [receipt])     # one receipt per line
loaded = read_receipts("receipts.jsonl")
all_ok, results = verify_receipts(loaded, key)  # results are per receipt
```

A runnable end-to-end version is in
`examples/receipt_walkthrough.py`: three decisions from the support
policy, signed, saved, reloaded, verified, and then tampered with
so you can watch verification fail.

## The key

One shared secret signs and verifies. Keep it where you keep other
secrets: an environment variable or a secrets manager, never in the
policy file, never in the repo. `generate_key()` returns a fresh
32-byte hex key. Keys shorter than 16 bytes are refused.

Rotation is simple and a little unforgiving: receipts signed under
the old key verify only under the old key. Keep the old key around
(read-only) for as long as you need to verify old receipts, and
issue new receipts under the new one.

## Honest limits

- HMAC is symmetric. Anyone holding the key can verify receipts and
  can also forge them. That fits a team auditing its own agents. It
  does not fit proving a decision to an outside party who must not
  be able to mint receipts; that needs asymmetric signatures, which
  this format does not use.
- A receipt proves the decision record has not changed since it was
  signed. It does not prove the action ran, or ran as described.
  Pair receipts with your execution logs for that.
- `issued_at` is signed, but it is only as honest as the clock on
  the issuing machine.
- A receipt covers one decision. Ordering and completeness across
  many receipts (a missing receipt, a replayed one) are the job of
  the log that chains them, not of a single receipt.
