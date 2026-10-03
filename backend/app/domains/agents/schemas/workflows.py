from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.workflow_http import MAX_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS


class WorkflowPosition(BaseModel):
    """Canvas position for a workflow node."""

    x: float = 0
    y: float = 0


class WorkflowInput(BaseModel):
    """Declared input for a workflow node."""

    name: str
    source: str | None = None
    description: str | None = None


class WorkflowOutput(BaseModel):
    """Declared output for a workflow node. `path` is only consulted when
    the owning agent node's response_format is "json": it's a JMESPath
    expression evaluated against the parsed response (same mechanism as
    WorkflowTransformOutput.path), defaulting to `name` so the common case
    -- a top-level JSON key matching the output's own name -- needs no
    extra configuration."""

    name: str
    description: str | None = None
    path: str | None = None


class WorkflowInputDeclaration(BaseModel):
    """One of a workflow's own external inputs -- distinct from
    WorkflowInput, which describes a single *node's* input within the DAG.
    The description teaches the LLM what to extract from natural language
    for this field when the workflow is exposed as a tool."""
    name: str
    description: str = ""


class WorkflowInputConfig(BaseModel):
    """Config for the workflow's single Input node."""
    fields: list[WorkflowInputDeclaration] = Field(default_factory=list)


class WorkflowOutputConfig(BaseModel):
    """Config for the workflow's single Output node. It does no computation
    of its own -- `source` is a "node_id.var" reference (same shape as
    WorkflowInput.source) naming which upstream node's value becomes the
    workflow's return value. To compose or summarize several nodes' outputs
    first, wire a transform or summarize node upstream and point `source`
    at it."""
    source: str


class WorkflowSummarizeConfig(BaseModel):
    """Config for a "summarize" workflow node: sends the rendered
    `instructions` to a single lightweight internal-model call (see
    resolve_internal_model in app.domains.agents.runtime.llm) -- no tools, no agent
    persona, unlike an "agent" node."""
    instructions: str


class WorkflowAskUserConfig(BaseModel):
    """Config for an "ask_user" workflow node: pauses execution and waits
    for a person to answer, in either free text or a fixed choice. The
    node's output (under output_var, same as every other node type) is
    exactly what they answered -- downstream nodes reference it like any
    other node's output, no special-casing."""
    question: str
    answer_type: Literal["text", "options"] = "text"
    options: list[str] | None = None

    @model_validator(mode="after")
    def _check_options(self) -> "WorkflowAskUserConfig":
        if self.answer_type == "options" and not self.options:
            raise ValueError("answer_type=options requires at least one option")
        return self


class WorkflowCondition(BaseModel):
    """A condition gating a workflow edge, tested against the source node's
    output. `output` names which of the source node's outputs to test
    (defaults to its output_var)."""

    output: str = "output"
    operator: Literal["equals", "not_equals", "contains", "not_contains", "is_empty", "is_not_empty"]
    value: str | None = None

    @model_validator(mode="after")
    def _check_value(self) -> "WorkflowCondition":
        if self.operator not in ("is_empty", "is_not_empty") and not self.value:
            raise ValueError("value is required for this operator")
        return self


class WorkflowKeyValue(BaseModel):
    """A single templated name/value pair (HTTP header or query param)."""
    name: str
    value: str


class WorkflowHttpAuth(BaseModel):
    """Auth scheme for an HTTP step. Sensitive values are never stored here --
    `secret_slug` references an existing Secret (see app.models.Secret),
    resolved and injected into the request at execution time only."""
    type: Literal["none", "api_key_header", "api_key_query", "bearer", "basic"] = "none"
    secret_slug: str | None = None
    header_name: str | None = None
    param_name: str | None = None

    @model_validator(mode="after")
    def _check_secret_slug(self) -> "WorkflowHttpAuth":
        if self.type != "none" and not self.secret_slug:
            raise ValueError(f"auth type '{self.type}' requires a secret_slug")
        return self


class WorkflowHttpOutput(BaseModel):
    """A named field extracted from an HTTP step's JSON response via JMESPath."""
    name: str
    path: str


class WorkflowHttpConfig(BaseModel):
    """Config for an HTTP-request workflow step. `url`/header and query
    values/`body` all support {{node.var}} templating, rendered the same
    way agent prompts are."""
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    url: str
    query_params: list[WorkflowKeyValue] = Field(default_factory=list)
    headers: list[WorkflowKeyValue] = Field(default_factory=list)
    body_type: Literal["none", "json", "text"] = "none"
    body: str | None = None
    auth: WorkflowHttpAuth = Field(default_factory=WorkflowHttpAuth)
    # The tenant-specific cap is enforced when saving and executing. This
    # platform-wide maximum prevents a staff entitlement becoming unbounded.
    timeout_seconds: float = Field(default=30.0, ge=0.1, le=MAX_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS)
    outputs: list[WorkflowHttpOutput] = Field(default_factory=list)
    allowed_hosts: list[str] = Field(default_factory=list, max_length=25)

    @field_validator("allowed_hosts")
    @classmethod
    def _normalize_allowed_hosts(cls, hosts: list[str]) -> list[str]:
        normalized = [host.strip().rstrip(".").lower() for host in hosts if host.strip()]
        if len(normalized) != len(set(normalized)):
            raise ValueError("allowed_hosts must not contain duplicates")
        if any("/" in host or ":" in host or "@" in host for host in normalized):
            raise ValueError("allowed_hosts must contain hostnames only")
        return normalized


class WorkflowTransformOutput(BaseModel):
    """A named field computed via a JMESPath expression against the full
    workflow `variables` dict (every prior node's output plus `input`)."""
    name: str
    path: str


class WorkflowTransformConfig(BaseModel):
    """Config for a Transform workflow step: pure JSON reshaping, no I/O."""
    outputs: list[WorkflowTransformOutput] = Field(min_length=1)


class WorkflowNode(BaseModel):
    """A single node in a workflow DAG."""
    id: str
    type: Literal["agent", "tool", "http", "transform", "input", "output", "summarize", "ask_user"] = "agent"
    agent_slug: str | None = None
    tool_slug: str | None = None
    label: str | None = None
    instructions: str | None = None
    inputs: list[WorkflowInput] = Field(default_factory=list)
    outputs: list[WorkflowOutput] = Field(default_factory=list)
    prompt_template: str | None = None
    output_var: str = "output"
    response_format: Literal["text", "json"] = "text"
    position: WorkflowPosition | None = None
    http_config: WorkflowHttpConfig | None = None
    transform_config: WorkflowTransformConfig | None = None
    input_config: WorkflowInputConfig | None = None
    output_config: WorkflowOutputConfig | None = None
    summarize_config: WorkflowSummarizeConfig | None = None
    ask_user_config: WorkflowAskUserConfig | None = None

    @model_validator(mode="after")
    def _check_type_config(self) -> "WorkflowNode":
        if self.type == "agent" and not self.agent_slug:
            raise ValueError(f"node '{self.id}' has type=agent but no agent_slug")
        if self.type == "tool" and not self.tool_slug:
            raise ValueError(f"node '{self.id}' has type=tool but no tool_slug")
        if self.type == "http" and self.http_config is None:
            raise ValueError(f"node '{self.id}' has type=http but no http_config")
        if self.type == "transform" and self.transform_config is None:
            raise ValueError(f"node '{self.id}' has type=transform but no transform_config")
        if self.type == "input" and self.input_config is None:
            raise ValueError(f"node '{self.id}' has type=input but no input_config")
        if self.type == "output" and self.output_config is None:
            raise ValueError(f"node '{self.id}' has type=output but no output_config")
        if self.type == "summarize" and self.summarize_config is None:
            raise ValueError(f"node '{self.id}' has type=summarize but no summarize_config")
        if self.type == "ask_user" and self.ask_user_config is None:
            raise ValueError(f"node '{self.id}' has type=ask_user but no ask_user_config")
        if self.response_format == "json":
            if self.type != "agent":
                raise ValueError(f"node '{self.id}' sets response_format=json but is not an agent node")
            if not self.outputs:
                raise ValueError(
                    f"node '{self.id}' sets response_format=json but declares no outputs to extract"
                )
        return self


class WorkflowEdge(BaseModel):
    """A directed edge between two workflow nodes, optionally gated by a
    condition on the source node's output."""
    id: str
    source: str
    target: str
    condition: WorkflowCondition | None = None
    waypoints: list[WorkflowPosition] | None = None
    """User-dragged bend point(s) for the canvas rendering only -- purely
    cosmetic, never read by workflow execution. None/empty means "auto-route
    the default path", matching every workflow saved before this field
    existed."""


class WorkflowDefinition(BaseModel):
    """The full workflow DAG definition. A valid definition has exactly one
    node of type "input" (id "input") and one of type "output" (id
    "output") -- enforced by validate_workflow_definition, not here, since
    that check needs the full node list plus edges to give a useful error."""
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]


class WorkflowHttpPolicyOut(BaseModel):
    """The current tenant's approved cap for one outbound HTTP step."""

    max_timeout_seconds: float


class AgentWorkflowOut(BaseModel):
    """Agent workflow response schema, including draft/publish state and the
    most recent execution's skip summary."""
    id: UUID
    slug: str
    name: str | None
    description: str | None
    trigger_description: str | None
    enabled: bool
    assigned_agent_slugs: list[str] | None
    definition: WorkflowDefinition | None
    draft_definition: dict[str, Any] | None
    is_published: bool
    published_at: datetime | None
    published_version_id: UUID | None
    last_run_at: datetime | None
    last_run_skipped_steps: list[dict[str, Any]] | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AgentWorkflowSummaryOut(BaseModel):
    """Row shape for the workflow list endpoint -- no definition/draft blobs."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    name: str | None
    enabled: bool
    assigned_agent_slugs: list[str] | None
    is_published: bool
    last_run_at: datetime | None
    updated_at: datetime


class AgentWorkflowUpsert(BaseModel):
    """Agent workflow draft-save schema. Identity (slug) comes from the URL
    path, not this body -- an agent can now have several workflows."""
    name: str
    description: str | None = None
    trigger_description: str | None = None
    enabled: bool = False
    assigned_agent_slugs: list[str] = Field(default_factory=list)
    definition: WorkflowDefinition


class WorkflowAssignmentsUpdate(BaseModel):
    assigned_agent_slugs: list[str] = Field(default_factory=list)


class AgentWorkflowPublishRequest(BaseModel):
    """Request body for publishing a workflow draft."""
    notes: str | None = None


class AgentWorkflowVersionOut(BaseModel):
    """Workflow version output schema (list view -- no full definition)."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_workflow_id: UUID
    version_number: int
    notes: str | None
    created_by: str | None
    created_at: datetime


class AgentWorkflowVersionDetail(AgentWorkflowVersionOut):
    """Full snapshot for a single workflow version (view/diff)."""
    definition: dict[str, Any]


class WorkflowTestRunRequest(BaseModel):
    """Request body for test-running a workflow definition directly --
    typically the editor's current, possibly-unsaved state."""
    definition: WorkflowDefinition
    input: dict[str, str] = Field(default_factory=dict)


class WorkflowStepTrace(BaseModel):
    """One entry in a workflow test-run's per-step trace."""
    node_id: str
    label: str
    status: Literal["ok", "skipped", "failed"]
    prompt: str | None = None
    output: str | None = None
    reason: str | None = None
    duration_ms: float


class WorkflowTestRunResult(BaseModel):
    """Result of a workflow test-run: the rendered final output plus the
    full per-step trace. Never persisted -- test runs are separate from
    production "last run" data.

    status="paused" means the definition's own ask_user node was reached;
    pending_question/continuation_token are then populated and output/steps
    reflect only the trace up to the pause. continuation_token is a signed,
    short-lived JWT (see app.core.security) carrying the resume state
    client-side -- test-runs never touch the workflow_paused_runs table."""
    status: Literal["completed", "paused"] = "completed"
    output: str = ""
    steps: list[WorkflowStepTrace]
    pending_question: dict[str, Any] | None = None
    continuation_token: str | None = None


class WorkflowTestRunContinueRequest(BaseModel):
    """Request body to continue a paused test-run with the given answer."""
    continuation_token: str
    answer: str
    definition: WorkflowDefinition
