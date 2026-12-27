# agent-policy-kit

Policy-as-code guardrails for AI agents. You write YAML rules that say
what your agents may do. Every action gets a deterministic decision:
**allow**, **deny**, or **approve** (route to a human). No models, no
network calls, no guessing. The same action always gets the same
decision.

This is the enforcement half of my agent-security work. If
[llm-sentinel](https://github.com/anushamukka9/llm-sentinel) is the
bouncer checking what goes into the model, this is the rulebook
deciding what the agent is allowed to do once it acts.

## Why this exists

I kept watching the same failure mode: an agent with a powerful tool
and nobody watching the tool call. The usual answers are either "trust
the model to behave" (no) or a full policy engine that needs a team to
operate (also no, for most of us). I wanted the middle ground: a file
I can read in two minutes, rules I can explain in one sentence each,
and a third decision besides yes and no.

That third decision is the whole point. Plenty of agent actions are
not clearly safe and not clearly forbidden. Refunding a customer,
deploying to staging, running a big warehouse scan: these are judgment
calls, and judgment calls belong to humans. So the policy says
`approve`, the action waits, a person decides, and the decision lands
in the audit log. Expired approvals mean denied. Silence is never
consent.

## Quickstart

```bash
pip install agent-policy-kit
```

Write a policy:

```yaml
# policy.yaml
name: support-bot-policy
default: deny
rules:
  - name: read-own-ticket
    decision: allow
    match:
      tool: tickets.read
      args.assignee: "{agent}"
  - name: small-refund-needs-approval
    decision: approve
    match:
      tool: refund.issue
      args.amount: {lte: 200}
  - name: no-user-management
    decision: deny
    match:
      tool: "users.*"
```

Describe the action:

```json
// action.json
{"agent": "support-bot", "tool": "refund.issue",
 "args": {"ticket": "T-1042", "amount": 45}}
```

Evaluate it:

```bash
$ policy-kit check --policy policy.yaml --action action.json \
    --approvals approvals.json --audit audit.log
decision: approve
rule:     small-refund-needs-approval
reason:   rule 'small-refund-needs-approval' matched (tool, args.amount) -> approve
approval: apr-3f9a1c (pending, expires in 30 min)
$ echo $?
3
```

Exit codes are the CI contract: 0 allow, 2 deny, 3 needs a human. Then
the human decides:

```bash
$ policy-kit approve apr-3f9a1c --approvals approvals.json --by anusha \
    --note "customer confirmed" --audit audit.log
apr-3f9a1c approved by anusha
```

Or from Python:

```python
from agent_policy_kit import evaluate, load_policy

policy = load_policy("policy.yaml")
decision = evaluate(policy, {
    "agent": "support-bot",
    "tool": "refund.issue",
    "args": {"ticket": "T-1042", "amount": 4500},
})
print(decision.decision, "-", decision.reason)
# deny - no rule matched, policy default -> deny
```

Try the bundled examples: `examples/policies/` (support bot, deploy
bot, data analyst, org baseline), `examples/check_example.py` (five
actions against the support policy), `examples/approval_flow.py` (the
full request-approve-audit loop against throwaway files),
`examples/policy_composition.py` (baseline plus team policy under each
composition strategy), `examples/explain_dryrun.py` (a rule-by-rule
trace of a surprising denial, plus a dry run),
`examples/simulate_walkthrough.py` (inline, file, and batch
simulations against the support policy, with the scenario batch in
`examples/simulate-scenarios.json`),
`examples/elicitation_walkthrough.py` (the elicitation policy pack
below, with a scripted human confirming, declining, and cancelling),
`examples/receipt_walkthrough.py` (signed decision receipts below:
three decisions signed, saved, reloaded, verified, and tampered
with so you can watch verification fail),
`examples/scoped_rbac_walkthrough.py` (the scoped RBAC example
below: four callers against one unchanged tickets API),
and
`examples/export_example.py` (the support policy exported to Rego and
Cedar, warnings and all). Framework examples live
in `examples/adapters/` (OpenAI Agents SDK and CrewAI, runnable without
an API key).

## What the match language can express

- Tool, agent, and resource matching with globs (`tickets.*`) or
  `regex:` patterns.
- Argument checks: exact values, `{gte: 100}` / `{lte: 200}` style
  numeric comparisons, `{in: [...]}`, `{regex: ...}`, `{exists: true}`,
  `{contains: ...}`, `{startswith: ...}`, `{endswith: ...}`, and
  `{length: {max: 5}}` for bounding strings, lists, and dicts.
- Time windows (`time.window: "09:00-17:00"`, UTC, overnight windows
  work) for rules like "no prod deploys at night", with optional
  `time.days: [mon, tue, wed, thu, fri]` for weekday restrictions.
- `any_of` groups for OR conditions, and `not` blocks for carve-outs
  (allow `api.*` except `api.admin.*`).
- `{agent}` / `{args.field}` placeholders, so one policy serves every
  bot instance.
- Missing fields never match (except `{exists: false}`). A policy must
  never allow something it cannot see.

Full schema and tips in [docs/policies.md](docs/policies.md).
Approval flows in [docs/approvals.md](docs/approvals.md). The audit
log format in [docs/audit-log.md](docs/audit-log.md). CLI reference in
[docs/cli.md](docs/cli.md). Policy composition in
[docs/composition.md](docs/composition.md). Framework adapters in
[docs/adapters.md](docs/adapters.md). Exporting to OPA/Rego and
Cedar in [docs/export.md](docs/export.md). Simulating tool calls
before they run in [docs/simulate.md](docs/simulate.md). Confirming
high-risk actions in the flow, in the style of MCP elicitation, in
[docs/elicitation.md](docs/elicitation.md). Signed decision receipts
in [docs/receipts.md](docs/receipts.md). Scoped RBAC at the API layer
in [docs/scoped-rbac.md](docs/scoped-rbac.md).

## Elicitation: a confirmation pause for high-risk actions

Approval gates are a queue: the action waits in a store until a
human comes back. Some actions want the other shape. The human is
right there, the agent is about to send, pay, delete, or publish,
and the right move is to pause and ask that person now.

The bundled pack, `examples/policies/elicitation-high-risk.yaml`,
does exactly that: send, pay, delete, and publish all come back as
`approve`, payments over $1,000 and deletes of protected items are
denied outright (a dialog is not a way around a limit), and reads
stay quiet so the pauses keep their meaning. `build_elicitation`
turns an approve decision into a structured request, a plain message
naming the tool and every argument plus a small schema with one
required field, `confirm`, and `elicit` hands it to a responder
function you supply and interprets the answer: accept with
`confirm: true` proceeds, decline and cancel never do. The library
builds the question and reads the answer; how it reaches the human
(terminal, chat card, web form) is your UI. Full guide in
[docs/elicitation.md](docs/elicitation.md); runnable walkthrough in
`examples/elicitation_walkthrough.py`.

## Signed decision receipts

An audit log line can be edited after the fact, and nobody can
tell. A receipt is the version that can be checked. `issue_receipt`
signs one decision (the call, the decision, the rule that decided
it, the policy, the reason, and the time) with a shared secret key,
using HMAC-SHA256 over a canonical rendering of those fields.
`verify_receipt` recomputes the signature later, in another tool or
on another machine, and fails loudly on any change: a deny quietly
rewritten as an allow does not verify.

```python
from agent_policy_kit import evaluate, issue_receipt, load_policy, verify_receipt

policy = load_policy("policy.yaml")
receipt = issue_receipt(evaluate(policy, action), key)
assert verify_receipt(receipt, key).ok
```

Receipts are plain JSON, one per decision, and the format is fully
documented in [docs/receipts.md](docs/receipts.md) so other tools
can verify them without this library. That is the point:
[agent-audit](https://github.com/anushamukka9/agent-audit) chains
these receipts into its tamper-evident log. The honest limit is in
the doc too: HMAC is symmetric, so anyone holding the key can mint
receipts as well as verify them. That fits a team auditing its own
agents; it is not third-party proof.

## Policy composition

Real deployments stack policies: an org baseline under team policies.
Repeat `--policy` and pick the precedence:

```bash
policy-kit check --policy org-baseline.yaml --policy deploy-bot.yaml \
  --action planned-action.json --combine deny_overrides
```

`deny_overrides` (the default) lets the most restrictive decision win,
so a baseline stays a floor no team policy can punch through.
`allow_overrides` lets carve-outs win. `first_wins` reads the stack as
an override chain, most-specific first. The decision names the winning
policy and the strategy, so the audit log shows how the layers
combined. Full story in [docs/composition.md](docs/composition.md); the
Python API is `load_policy_set` / `evaluate_set`.

## Export to OPA/Rego and Cedar

Already running a policy engine? Take the YAML with you:

```bash
policy-kit export --policy policy.yaml --format rego --output policy.rego
policy-kit export --policy policy.yaml --format cedar --output policy.cedar
```

The Rego export is faithful: rule order survives (first match wins,
exactly like the built-in engine), all three decisions survive, and
I verified it against real OPA: every one of the 59 bundled
benchmark scenarios gives the same decision and rule name in both
engines. The Cedar export is honest about being lossy: Cedar has no
approve decision (approve rules become forbid, flagged in the
warnings), no rule order (any forbid beats every permit), and no
clock, regex, or length operation, so rules using those are left in
the file as NOT EXPORTED comments with the reason, never silently
weakened. Every loss is printed as a warning by the CLI and returned
in `ExportResult.warnings` from Python. Full mapping tables, the
context shape Cedar expects, and the caveats in
[docs/export.md](docs/export.md); ready-made exports of the support
bot policy in `examples/exports/`.

## Framework adapters

The core library decides; the adapters enforce. Wrap your framework's
tool calls and the policy you tested with the CLI is the policy that
runs in production:

```python
from agent_policy_kit import ApprovalStore, load_policy
from agent_policy_kit.adapters import AdapterConfig
from agent_policy_kit.adapters.openai_agents import wrap_function_tool
# pip install agent-policy-kit[openai]

config = AdapterConfig(
    policy=load_policy("policy.yaml"),
    approval_store=ApprovalStore("approvals.json"),
    audit_path="audit.log",
    agent_name="billing-bot",
)

agent = Agent(
    name="billing-bot",
    tools=[wrap_function_tool(billing_refund, config)],
    ...
)
```

Or guard a whole CrewAI crew in one call (`pip install
agent-policy-kit[crewai]`):

```python
from agent_policy_kit.adapters.crewai import apply_policy_to_crew

apply_policy_to_crew(crew, config)
```

Deny stops the tool call. Approve queues a human-approval ticket and
stops the call; when the human approves, the agent's retry of the same
action goes through. Every decision lands in the audit log. Per-call
overhead is microseconds (see Benchmarks). Full guide, decision
tables, and the approve loop in [docs/adapters.md](docs/adapters.md);
runnable examples in `examples/adapters/` (no API key needed).

## Debugging: explain, validate, dry-run

When a decision surprises you, ask why:

```bash
policy-kit explain --policy policy.yaml --action action.json
```

It prints the rule-by-rule trace: which rules fired, and for the ones
that did not, exactly which condition said no. The same trace is
available from Python as `explain(policy, action)`.

Before a policy ships, check it parses:

```bash
policy-kit validate policy.yaml org-baseline.yaml
```

And when you are testing a policy change, `--dry-run` computes the
decision without recording anything: no approval request, no audit
log line.

## Simulating before you ship a policy

`simulate` is the rehearsal command. Give it a tool call, inline or
from a file, and it prints the decision with the exact rule that
decided it. Give it a batch of named scenarios and it runs them all:

```bash
policy-kit simulate --policy policy.yaml --tool refund.issue \
  --agent support-bot --args '{"amount": 50}'
policy-kit simulate --policy policy.yaml --actions scenarios.json
```

Simulation records nothing, by construction: the command has no
approval or audit options at all. Scenarios can carry an `expect`
decision, which turns the batch into a regression test for your
policy: edit a rule, re-run the batch, and any decision that moved
fails with the scenario name and the deciding rule. The Python API
is `simulate` / `simulate_many` / `simulate_set`, with
`load_scenarios` for the files. Full guide in
[docs/simulate.md](docs/simulate.md); runnable walkthrough in
`examples/simulate_walkthrough.py`.

## Scoped RBAC at the API layer

Signing in should not mean seeing everything. `scoped_view` layers
scoped filtering onto an API you already have, with no authorization
rewrite: the policy decides whether the agent may use the tool, the
caller's token must carry the scope the action needs, and the caller
then gets only the fields that tool may see. Read-only agents get a
filtered view, write actions need a scoped token, and an `approve`
decision releases no records at all while a human is deciding.
Sensitive fields like internal notes are dropped even when a field
list names them by mistake, unless the tool is explicitly cleared.

```python
from agent_policy_kit import load_policy, scoped_view

result = scoped_view(
    policy, action, full_rows_from_your_api,
    presented_scopes=["tickets.read"],
    needed_scope="tickets.read",
    visible_fields={"tickets.read": ("id", "subject", "status", "assignee")},
)
```

Full guide in [docs/scoped-rbac.md](docs/scoped-rbac.md); runnable
walkthrough in `examples/scoped_rbac_walkthrough.py`, against the
policy in `examples/policies/scoped-rbac.yaml`.

## Benchmarks

Fixtures under `benchmarks/`: 59 labeled action scenarios across the
four example policies, each with a note explaining why the expected
decision is right. Boundary cases included (refund of exactly $200,
deploy at exactly 17:00, query of exactly 100,000 rows, a Saturday
morning prod deploy, six filters against a max of five). Run them
yourself:

```bash
python -m agent_policy_kit.benchmark
```

Results on the bundled set:

| Metric | Result |
|---|---|
| Accuracy (59 labeled scenarios) | 1.00 (59/59) |
| Precision / recall / F1 per decision (allow, deny, approve) | 1.00 / 1.00 / 1.00 |
| Mean evaluation latency | ~35 us per action (median of one run; varies a little by machine) |

Take these numbers for what they are: a wiring check, not a security
certification. The engine is deterministic, so a perfect score means
the loader, the matchers, rule ordering, and time windows behave the
way the cases say they should. It says nothing about whether your
policy is wise. Writing a good policy is the real work, and no
benchmark does it for you. The labeled set is small and hand-written;
add your own cases to `benchmarks/cases.jsonl` when your policy
changes.

Adapter overhead (3,000 calls each, `benchmarks/run_adapter_overhead.py`):

| Path | Mean | p95 |
|---|---|---|
| bare `evaluate()` | 15.2 us | 16.0 us |
| OpenAI Agents SDK tool guardrail | 42.6 us | 50.5 us |
| CrewAI wrapped `tool.run()` | 23.7 us | 29.2 us |

The check is microseconds; model latency dominates every real run by
four to six orders of magnitude. Guarding every tool call costs
nothing you will notice. Numbers vary a little by machine; re-run the
script yourself.

## CI usage

Gate a deployment on policy. Exit 2 fails the job on deny, exit 3 on
needs-approval, exit 0 lets it through:

```yaml
- name: Policy check
  run: |
    policy-kit check --policy policies/deploy-bot.yaml \
      --action planned-action.json --audit audit.log
```

Copy-paste snippets in [docs/cli.md](docs/cli.md).

## Honest limitations

- The policy is only as good as its author. A bad rule enforced
  perfectly is still a bad rule. Review policies like code, because
  they are code.
- Matching is deterministic string, glob, regex, and number
  comparison. It does not understand intent, and it will not catch a
  clever rephrasing of a forbidden action. Name your tools and
  arguments so the policy can see what is happening.
- Time windows use UTC. If your team thinks in local time, convert
  when you write the policy.
- The approval store is a JSON file. It is fine for a single service
  and a handful of approvers; it is not a distributed queue. Do not
  point two writers at it over NFS and expect happiness.
- The audit log is append-only JSONL, not signed. If the trail matters
  for compliance, ship it somewhere tamper-evident, or issue a signed
  receipt per decision (above) and verify those instead. The log
  itself is still plain text by design.
- The core library decides; the adapters enforce. If you call
  `evaluate()` directly, your code must still refuse denied actions
  and must actually wait on approvals. A policy nobody checks is a
  comment. If you want enforcement for free, use the adapters.

## Roadmap

- Asymmetric (Ed25519) receipt signatures, for third-party verification
- Multi-approver rules (two humans for destructive actions)
- Slack/email notifier hooks for pending requests
- Policy linter: unreachable rules, shadowed rules, overlapping
  approve/deny pairs

## Part of a small suite

This is one of a small suite of agent security tools I build and maintain. Each one covers a different part of an agent system, and they are designed to work on their own or together:

- [llm-sentinel](https://github.com/anushamukka9/llm-sentinel) guards prompts going in.
- [mcp-audit](https://github.com/anushamukka9/mcp-audit) audits MCP server surfaces.
- [rag-canary](https://github.com/anushamukka9/rag-canary) plants canary tokens in RAG corpora and watches retrieval for leaks.
- [agent-audit](https://github.com/anushamukka9/agent-audit) keeps the tamper-evident record of what an agent did.
- [output-contracts](https://github.com/anushamukka9/output-contracts) guards tool outputs coming out.
- [agent-scopes](https://github.com/anushamukka9/agent-scopes) issues short-lived, task-scoped credentials.
- [agent-redteam](https://github.com/anushamukka9/agent-redteam) runs adversarial checks against agents.
- [ai-bom](https://github.com/anushamukka9/ai-bom) inventories what an agent is made of.
- [agent-threat-model](https://github.com/anushamukka9/agent-threat-model) threat-models an agent system before you build it.
- [mcp-trust-console](https://github.com/anushamukka9/mcp-trust-console) inventories the agent configs on your own machine, snapshots them, and flags what changed, including remote endpoints and pre-approved hooks.

## License

MIT. See LICENSE.
