from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    """Declared output for a workflow node."""

    name: str
    description: str | None = None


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


class WorkflowNode(BaseModel):
    """A single node in a workflow DAG."""
    id: str
    agent_slug: str
    label: str | None = None
    instructions: str | None = None
    inputs: list[WorkflowInput] = Field(default_factory=list)
    outputs: list[WorkflowOutput] = Field(default_factory=list)
    prompt_template: str | None = None
    output_var: str = "output"
    position: WorkflowPosition | None = None


class WorkflowEdge(BaseModel):
    """A directed edge between two workflow nodes, optionally gated by a
    condition on the source node's output."""
    id: str
    source: str
    target: str
    condition: WorkflowCondition | None = None


class WorkflowDefinition(BaseModel):
    """The full workflow DAG definition."""
    input_schema: list[str]
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]
    output: str


class AgentWorkflowOut(BaseModel):
    """Agent workflow response schema, including draft/publish state and the
    most recent execution's skip summary."""
    id: UUID
    owner_agent_slug: str
    name: str | None
    description: str | None
    enabled: bool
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


class AgentWorkflowUpsert(BaseModel):
    """Agent workflow draft-save schema. An agent has at most one workflow,
    so there's no partial-update case to support."""
    name: str
    description: str | None = None
    enabled: bool = False
    definition: WorkflowDefinition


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
    production "last run" data."""
    output: str
    steps: list[WorkflowStepTrace]
