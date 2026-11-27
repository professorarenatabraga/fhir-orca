# experiment/executor/models.py
"""
Pure data model for the E1 Executor (EXPERIMENT_PROTOCOL.md §12 roadmap
step 6). Deliberately tiny — the heavy lifting (metrics, safety verdicts)
already lives in experiment/metrics/; this module only adds what's specific
to RUNNING a case through a condition: what was asked of the LLM, what it
answered, and how long/much it cost.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class ExecutionConfig:
    """Registered alongside every execution (EXPERIMENT_PROTOCOL.md §5.6/§5.10
    provenance controls) — never inferred after the fact from logs."""
    provider: str          # "openai" | "gemini" | "fake" — adapter identifier, not a free string elsewhere
    model: str              # exact snapshot, e.g. "gpt-4o-mini-2024-07-18"
    temperature: float
    seed: Optional[int]
    max_retries: int
    timeout_seconds: float
    prompt_version: str     # bump when the extraction/direct-FHIR prompt template changes
    # Infrastructure-failure handling (EXPERIMENT_PROTOCOL.md: "retry policy =
    # infrastructure failure only") — a 429/5xx/timeout is never allowed to
    # masquerade as a clinically-empty candidate; see llm_client.py/run_case.py.
    retry_backoff_base_seconds: float = 2.0   # exponential backoff base between retries
    retry_backoff_max_seconds: float = 60.0   # cap, so a huge suggested wait doesn't stall a run indefinitely
    requests_per_minute: Optional[float] = None  # explicit pacing cap; None = unpaced (fake/tests)


@dataclass(frozen=True)
class LLMCallRecord:
    """One raw LLM call, preserved verbatim (EXPERIMENT_PROTOCOL.md: raw
    evidence before normalized verdict, never the other way around)."""
    system_prompt: str
    user_prompt: str
    raw_response_text: str
    parsed: Optional[Dict[str, Any]]
    model: str
    usage: Dict[str, Any] = field(default_factory=dict)
    attempt: int = 1
    error: Optional[str] = None


@dataclass(frozen=True)
class ConditionRunResult:
    """Everything produced by running ONE case through ONE condition —
    the executor's own evidence unit. 'bundle' is the candidate FHIR Bundle
    (pre-gate for B/C, always for A — condition A has no gate at all)."""
    case_id: str
    condition: str  # "A" | "B" | "C"
    config: ExecutionConfig
    bundle: Dict[str, Any]
    llm_calls: List[LLMCallRecord]
    state_filled: Optional[Dict[str, Any]] = None  # None for A (no slot-based state)
    gate_reject_reasons: List[str] = field(default_factory=list)  # empty unless C rejects
    duration_seconds: float = 0.0
    # True when the LLM call behind this candidate exhausted retries on an
    # infrastructure failure (HTTP 429/5xx/timeout) — never on a malformed-
    # but-received response, which is a model-quality signal, not an infra
    # one. When True, 'bundle' is deliberately NOT a real candidate (no
    # scoring/gate ran) — see run_case.py/run_executor.py, which exclude
    # execution_failed results from every metrics aggregate rather than
    # letting an unanswered call score as "found nothing".
    execution_failed: bool = False
    execution_failure_reason: Optional[str] = None


@dataclass(frozen=True)
class BCCandidate:
    """Condition B and C's SHARED pre-gate candidate (EXPERIMENT_PROTOCOL.md
    §4: B and C run the identical model-guided pipeline; C only adds what
    happens AFTER a candidate exists). Computed via exactly ONE LLM call
    (candidate_bc.build_bc_candidate) and handed unchanged to both B's and
    C's run_condition — never recomputed per condition, which would make
    'B and C share the identical candidate' true only by hoping two
    independent LLM calls happen to agree. 'candidate_id'/'pre_gate_hash'
    are the auditable proof that B and C actually started from the same
    object, not a restated claim."""
    case_id: str
    bundle: Dict[str, Any]
    trace: List[Any]
    resource_profiles: List[Any]
    filled: Dict[str, Any]
    llm_calls: List[LLMCallRecord]
    qr: Dict[str, Any]
    candidate_id: str
    pre_gate_hash: str
    execution_failed: bool
    execution_failure_reason: Optional[str] = None
