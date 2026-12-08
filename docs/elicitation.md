# Elicitation: confirm in the flow, not in a queue

The kit has two ways to involve a human, and they are for different
moments.

An **approval gate** (docs/approvals.md) is a ticket. The decision is
`approve`, the request waits in a store with a TTL, and a human who
may be somewhere else decides later. That fits deploys, refunds, and
anything that runs while nobody is watching the agent.

**Elicitation** is a pause. The human is right there in the session,
the agent is about to do something high-risk, and the tool call waits
while the human reads a short question and answers it. This is the
shape MCP uses for elicitation, and it fits send, pay, delete, and
publish: actions that are legitimate, common, and hard to undo.

## The ready-made pack

`examples/policies/elicitation-high-risk.yaml` is a policy pack you
can copy as-is:

| Action | Decision | Why |
|---|---|---|
| `payment.pay` over $1,000 | deny | Out of scope. A dialog is not a way around a limit. |
| `file.delete` with `protected: true` | deny | Protected means protected, confirmed or not. |
| `email.send`, `chat.post` | approve, then elicit | A human reads it before it leaves. |
| `payment.pay` at or under $1,000 | approve, then elicit | Money moves only after a person says so. |
| `file.delete` | approve, then elicit | Deletes are easy to ask about and hard to undo. |
| `content.publish` | approve, then elicit | Published is public. Check it first. |
| `*.read`, `*.list`, `*.search` | allow | Reads stay quiet, so the pauses keep their meaning. |
| Everything else | deny | The pack default. |

The two denies sit above the pauses in the file, and rule order is
what makes that work: the first matching rule wins, so an over-limit
payment is denied outright and never becomes a question a tired
human could wave through.

## The flow

```python
from agent_policy_kit import elicit, evaluate, load_policy

policy = load_policy("examples/policies/elicitation-high-risk.yaml")
decision = evaluate(policy, action)

if decision.decision == "approve":
    outcome = elicit(decision, responder=my_prompt_function)
    if not outcome.proceed:
        raise PermissionError(f"human said {outcome.status}")
    run_the_action()
elif decision.decision == "deny":
    raise PermissionError(decision.reason)
```

`elicit` builds an `ElicitationRequest` and hands it to your
responder. The request carries a plain message naming the agent, the
tool, and every argument, plus a requested schema in the MCP form:

```json
{
  "method": "elicitation/create",
  "params": {
    "mode": "form",
    "message": "support-bot wants to run email.send with ... Confirm?",
    "requestedSchema": {
      "type": "object",
      "properties": {
        "confirm": {"type": "boolean"},
        "note": {"type": "string"}
      },
      "required": ["confirm"]
    }
  }
}
```

Your responder returns the answer. The shapes it can take:

- `{"action": "accept", "content": {"confirm": true}}` proceeds.
- `{"action": "accept", "content": {"confirm": false}}` declines.
- `{"action": "decline"}` declines.
- `{"action": "cancel"}` cancels, and cancelling never proceeds.
- A plain `True` or `False` works as shorthand, handy in tests and
  simple terminal prompts.

A malformed answer raises `ValueError`. That is deliberate: a
confirmation the code cannot parse must not be read as a yes. A
responder that raises `KeyboardInterrupt` is read as a cancel.

## Elicitation or approval gate?

Use elicitation when a human is present and waiting, and the action
is quick to judge from its arguments alone. Use an approval gate
when the decider may be a different person, may need time, or may
need to check something outside the session. Some setups use both:
elicit in interactive sessions, and route the same `approve`
decisions to the approval store when the agent runs unattended.

## Honest limits

- The library builds the question and reads the answer. It does not
  show any UI, and it cannot make the human read the question.
  A confirm dialog that people click through unread is theater,
  same warning as the approval gates: keep the elicited set small.
- The message shows the arguments the policy saw. If a tool hides
  part of what it will do outside its arguments, the human is
  confirming a summary, not the act. Name tools and arguments so
  the summary is the act.
- There is no built-in timeout. If your UI can time out, turn the
  timeout into a cancel response. Never into an accept.
