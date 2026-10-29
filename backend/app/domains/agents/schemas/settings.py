from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict, field_validator
from app.domains.agents.verification import MemoryVerificationPolicy


_RESEARCH_CONFIG_BOUNDS: dict[str, tuple[int, int]] = {
    "max_researcher_iterations": (1, 10),
    "max_concurrent_research_units": (1, 10),
    "max_react_tool_calls": (1, 20),
}


def _validate_research_config(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return value
    for field_name, (lo, hi) in _RESEARCH_CONFIG_BOUNDS.items():
        if field_name not in value or value[field_name] is None:
            continue
        raw = value[field_name]
        if isinstance(raw, bool) or not isinstance(raw, int) or not (lo <= raw <= hi):
            raise ValueError(f"research_config.{field_name} must be an integer between {lo} and {hi}")
    return value


class ModelCostEstimate(BaseModel):
    """Estimated credits for one typical message (see pricing.py's
    TYPICAL_MESSAGE_INPUT_TOKENS/OUTPUT_TOKENS), by response mode, with and
    without a web-search tool call. Illustrative only -- real usage is
    metered per actual token, this is not a billing guarantee."""
    quick: float
    mid: float
    deep: float
    quick_with_search: float
    mid_with_search: float
    deep_with_search: float


class ModelOption(BaseModel):
    """A selectable LLM model option with provider and jurisdiction metadata."""
    name: str
    provider: str
    label: str
    jurisdiction: str = ""
    context_window: int = 0
    max_output_tokens: int = 0
    selectable: bool = True
    status: str = "active"
    cost_estimate: ModelCostEstimate | None = None


class AgentSettingOut(BaseModel):
    """
    Agent setting output schema.
    
    This schema represents the agent settings configuration that can be returned
    to clients, including:
    - Agent identifier
    - Configuration settings
    - Retrieval and search settings
    - Connected knowledge sources
    """
    id: UUID
    slug: str
    name: str | None
    description: str | None
    llm_model: str | None
    system_prompt: str | None
    retrieval_top_k: int
    retrieval_enabled: bool
    web_search_enabled: bool
    web_search_max_results: int = 5
    jira_tickets_limit: int = 20
    connected_sources: list[Any] | None
    connected_connectors: list[str] | None = None
    tools: list[str] | None
    is_orchestrator: bool
    is_router: bool
    routes_to: list[str] | None
    suggested_prompts: list[str] | None
    visibility: str
    created_by: str | None
    allow_uploads: bool
    allowed_users: list[str] | None
    beta_users: list[str] | None
    agent_type: str = "standard"
    research_config: dict[str, Any] | None = None
    legal_config: dict[str, Any] | None = None
    memory_enabled: bool = False
    memory_verification_policy: MemoryVerificationPolicy = "always"
    created_at: datetime
    updated_at: datetime
    updated_by: str | None = None
    draft_config: dict[str, Any] | None = None
    is_published: bool = False
    published_at: datetime | None = None
    published_version_id: UUID | None = None
    sovereignty_status: str | None = None

    model_config = ConfigDict(from_attributes=True)


class AgentSettingUpdate(BaseModel):
    """
    Agent setting update schema.
    
    This schema represents the agent settings configuration that can be updated
    by clients, including:
    - Configuration settings
    - Retrieval and search settings
    - Connected knowledge sources
    """
    name: str | None = None
    description: str | None = None
    llm_model: str | None = None
    system_prompt: str | None = None
    retrieval_top_k: int = Field(default=5, ge=1, le=20)
    retrieval_enabled: bool = True
    web_search_enabled: bool = False
    web_search_max_results: int = Field(default=5, ge=1, le=20)
    jira_tickets_limit: int = Field(default=20, ge=1, le=50)
    connected_sources: list[str] | None = None
    connected_connectors: list[str] | None = None
    tools: list[str] | None = None
    is_orchestrator: bool = False
    is_router: bool = False
    routes_to: list[str] | None = None
    suggested_prompts: list[str] | None = None
    visibility: str | None = "all"
    created_by: str | None = None
    allow_uploads: bool = True
    allowed_users: list[str] | None = None
    beta_users: list[str] | None = None
    agent_type: str = "standard"
    research_config: dict[str, Any] | None = None
    legal_config: dict[str, Any] | None = None
    memory_enabled: bool = False
    memory_verification_policy: MemoryVerificationPolicy = "always"

    _check_research_config = field_validator("research_config")(classmethod(lambda cls, v: _validate_research_config(v)))


class AgentSettingCreate(BaseModel):
    """
    Agent setting creation schema.

    This schema represents the agent settings configuration that can be created
    by admin users, including:
    - Required slug identifier
    - Optional initial configuration
    """
    slug: str
    name: str | None = None
    description: str | None = None
    llm_model: str | None = None
    system_prompt: str | None = None
    retrieval_top_k: int = Field(default=5, ge=1, le=20)
    retrieval_enabled: bool = True
    web_search_enabled: bool = False
    web_search_max_results: int = Field(default=5, ge=1, le=20)
    jira_tickets_limit: int = Field(default=20, ge=1, le=50)
    connected_sources: list[str] | None = None
    connected_connectors: list[str] | None = None
    tools: list[str] | None = None
    is_orchestrator: bool = False
    is_router: bool = False
    routes_to: list[str] | None = None
    suggested_prompts: list[str] | None = None
    visibility: str | None = "all"
    created_by: str | None = None
    allow_uploads: bool = True
    allowed_users: list[str] | None = None
    beta_users: list[str] | None = None
    agent_type: str = "standard"
    research_config: dict[str, Any] | None = None
    legal_config: dict[str, Any] | None = None
    memory_enabled: bool = False
    memory_verification_policy: MemoryVerificationPolicy = "always"

    _check_research_config = field_validator("research_config")(classmethod(lambda cls, v: _validate_research_config(v)))


class AgentVersionOut(BaseModel):
    """
    Agent version output schema.

    Represents an immutable published snapshot of an agent configuration.
    """
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_settings_id: UUID
    version_number: int
    notes: str | None
    created_by: str | None
    created_at: datetime


class AgentPublishRequest(BaseModel):
    """Request body for publishing an agent draft."""
    notes: str | None = None
    force_publish_despite_failing_eval: bool = False


class AgentDraftSave(BaseModel):
    """
    Agent draft save schema.

    Same fields as AgentSettingUpdate but all optional for partial auto-save.
    """
    name: str | None = None
    description: str | None = None
    llm_model: str | None = None
    system_prompt: str | None = None
    retrieval_top_k: int = Field(default=5, ge=1, le=20)
    retrieval_enabled: bool = True
    web_search_enabled: bool = False
    web_search_max_results: int = Field(default=5, ge=1, le=20)
    jira_tickets_limit: int = Field(default=20, ge=1, le=50)
    connected_sources: list[str] | None = None
    connected_connectors: list[str] | None = None
    tools: list[str] | None = None
    is_orchestrator: bool = False
    is_router: bool = False
    routes_to: list[str] | None = None
    suggested_prompts: list[str] | None = None
    visibility: str | None = "all"
    created_by: str | None = None
    allow_uploads: bool = True
    allowed_users: list[str] | None = None
    beta_users: list[str] | None = None
    agent_type: str = "standard"
    research_config: dict[str, Any] | None = None
    legal_config: dict[str, Any] | None = None
    memory_enabled: bool = False
    memory_verification_policy: MemoryVerificationPolicy = "always"

    _check_research_config = field_validator("research_config")(classmethod(lambda cls, v: _validate_research_config(v)))


class AgentTemplateOut(BaseModel):
    """Lightweight template metadata for gallery listing."""

    id: str
    name: str
    description: str | None
    tags: list[str] = []

    model_config = ConfigDict(from_attributes=True)


class AgentTemplateDetailOut(BaseModel):
    """Full template payload for preview / deploy."""

    id: str
    name: str
    description: str | None
    tags: list[str] = []
    agent_config: dict[str, Any]
    workflows: list[dict[str, Any]] = []

    model_config = ConfigDict(from_attributes=True)


class AgentTemplateDeployRequest(BaseModel):
    """Override fields when deploying a template."""

    slug: str
    name: str | None = None
    description: str | None = None
