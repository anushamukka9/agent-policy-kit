# Scoped RBAC at the API layer

Most small APIs I meet have exactly two authorization states: you are
signed in, so you can see everything the endpoint returns, or you are
not, so you can see nothing. Agents break that model. An agent is
signed in, it is doing real work, and it still should not see the
customer's email address or the internal notes on a ticket.

The usual fix people reach for is a rewrite: new roles in the
database, new middleware in every handler, new response shapes per
caller. This example shows the smaller move. Leave the API alone and
put a scoped view in front of the records it already returns.

## The three gates

`scoped_view` in `agent_policy_kit.scoped_view` runs three checks, in
order, and releases records only when all three pass.

1. **Policy gate.** The action goes through the normal policy engine.
   Deny releases nothing. Approve releases nothing either, on purpose:
   the data waits until a human has decided, so a pending approval
   cannot leak the very records it is supposed to protect.
2. **Scope gate.** The caller presents the scopes on its token, plain
   strings like `tickets.read`. The action names the one scope it
   needs. A scope counts when it matches exactly or by glob, so a
   token carrying `tickets.*` covers `tickets.read`. A policy allow
   with the wrong scope is still a no. No token means no scopes, and
   no scopes means no data.
3. **Field filter.** Each tool names the fields its callers may see.
   Everything not named is dropped. Fields listed as sensitive
   (`password`, `secret`, `token`, and `internal_notes` by default)
   are dropped even when a field list names them by mistake, unless
   the tool is explicitly listed in `sensitive_tools`.

The original records are never mutated. The filter returns copies.

## Run the walkthrough

```bash
python examples/scoped_rbac_walkthrough.py
```

Four callers against one unchanged tickets API, using
`examples/policies/scoped-rbac.yaml`:

- `reader-ana` reads with a read scope and gets id, subject, status,
  and assignee. No email, no internal notes.
- `support-bot` reads its own tickets under the same field list.
- `writer-max` has a policy allow for `tickets.comment` but its token
  only carries `tickets.read`, so the scope gate stops it and it gets
  zero records.
- An admin close comes back as `approve`, and zero records move until
  a human decides.

## Use it from Python

```python
from agent_policy_kit import load_policy, scoped_view

policy = load_policy("examples/policies/scoped-rbac.yaml")
result = scoped_view(
    policy,
    {"agent": "reader-ana", "tool": "tickets.read", "args": {}},
    full_ticket_rows_from_your_api,
    presented_scopes=["tickets.read"],
    needed_scope="tickets.read",
    visible_fields={"tickets.read": ("id", "subject", "status", "assignee")},
)
if result.allowed:
    hand_to_agent(result.records)
```

`result.decision` is the normal policy `Decision`, so the rule that
decided and its reason are right there for your audit log.
`result.scope_ok` tells you whether the scope gate passed, which is
worth logging separately: a run of scope failures usually means a
token was issued too narrowly, or an agent is asking for more than
its job.

## Honest limitations

- This filters records after your API produced them. If the API
  itself is reachable by the agent through another path, the agent
  can go around the view. Put the view on the only path, or treat it
  as defense in depth, not as the wall.
- Scopes here are claims you check, not tokens you verify. Issuing
  and signing tokens belongs to your identity layer (or to
  agent-scopes, the sibling project in this suite). This layer
  answers "does this presented scope cover this action", not "is
  this token genuine".
- Field filtering is per record key, one level deep for the field
  list itself. Nested dicts are copied whole when their key is
  visible, so do not name a nested field visible unless everything
  under it is safe to share.
- Approve releasing nothing is a choice, not a law. If your flow
  needs a human to see the records before deciding, show them through
  a human-only path, not through the agent's view.
