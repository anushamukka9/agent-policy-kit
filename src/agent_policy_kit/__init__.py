"""agent-policy-kit: policy-as-code guardrails for AI agents.

Write YAML rules that say what your agents may do. Every action gets a
deterministic decision: allow, deny, or approve (human-in-the-loop).
"""

from agent_policy_kit.adapters.base import ApprovalRequiredError, PolicyDeniedError
from agent_policy_kit.approvals import (
    ApprovalStore,
    list_pending,
    request_approval,
    resolve_approval,
    sweep_expired,
)
from agent_policy_kit.audit import log_decision, log_resolution, read_tail
from agent_policy_kit.compose import PolicySet, evaluate_set, load_policy_set
from agent_policy_kit.elicitation import (
    ElicitationOutcome,
    ElicitationRequest,
    build_elicitation,
    elicit,
    interpret_response,
)
from agent_policy_kit.engine import Decision, Explanation, RuleTrace, evaluate, explain
from agent_policy_kit.exporters import (
    FORMATS as EXPORT_FORMATS,
)
from agent_policy_kit.exporters import (
    ExportResult,
    export_cedar,
    export_policy,
    export_rego,
)
from agent_policy_kit.policy import Policy, PolicyError, Rule, load_policy
from agent_policy_kit.receipts import (
    ALGORITHM as RECEIPT_ALGORITHM,
)
from agent_policy_kit.receipts import (
    RECEIPT_VERSION,
    Receipt,
    VerificationResult,
    generate_key,
    issue_receipt,
    read_receipts,
    verify_receipt,
    verify_receipts,
    write_receipts,
)
from agent_policy_kit.scoped_view import ScopedResult, scoped_view
from agent_policy_kit.simulate import (
    Scenario,
    SimulationReport,
    SimulationResult,
    load_scenarios,
    simulate,
    simulate_many,
    simulate_set,
)

__version__ = "0.8.0"

__all__ = [
    "EXPORT_FORMATS",
    "RECEIPT_ALGORITHM",
    "RECEIPT_VERSION",
    "ApprovalRequiredError",
    "ApprovalStore",
    "Decision",
    "ElicitationOutcome",
    "ElicitationRequest",
    "Explanation",
    "ExportResult",
    "Policy",
    "PolicyDeniedError",
    "PolicyError",
    "PolicySet",
    "Receipt",
    "Rule",
    "RuleTrace",
    "Scenario",
    "ScopedResult",
    "SimulationReport",
    "SimulationResult",
    "VerificationResult",
    "build_elicitation",
    "elicit",
    "evaluate",
    "evaluate_set",
    "explain",
    "export_cedar",
    "export_policy",
    "export_rego",
    "generate_key",
    "interpret_response",
    "issue_receipt",
    "list_pending",
    "load_policy",
    "load_policy_set",
    "load_scenarios",
    "log_decision",
    "log_resolution",
    "read_receipts",
    "read_tail",
    "request_approval",
    "resolve_approval",
    "scoped_view",
    "simulate",
    "simulate_many",
    "simulate_set",
    "sweep_expired",
    "verify_receipt",
    "verify_receipts",
    "write_receipts",
]
