import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


MAX_ATTACHMENTS_PER_MESSAGE = 10


class ChatRequest(BaseModel):
    """
    Chat request schema.

    This schema represents the chat request data that can be sent
    by clients, including:
    - User content
    - Agent selection
    - Force agent flag
    - Mode selection
    - Linked attachment IDs (uploaded files whose text is injected into context)
    """
    content: str = Field(min_length=1, max_length=8000)
    agent: str | None = None
    force_agent: bool = False
    mode: Literal["auto", "quick", "mid", "deep"] = "auto"
    model: str | None = Field(default=None, max_length=100)
    reasoning_level: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    attachment_ids: list[uuid.UUID] | None = Field(default=None, max_length=MAX_ATTACHMENTS_PER_MESSAGE)
    draft: bool = False


class PendingQuestionAnswerRequest(BaseModel):
    """Request body for answering a paused workflow's ask_user question."""
    answer: str = Field(min_length=1, max_length=8000)


class ConversationOut(BaseModel):
    """
    Conversation output schema.
    
    This schema represents the conversation data that can be returned to clients,
    including:
    - Conversation ID
    - Conversation title
    - Optional folder ID
    - Conversation creation timestamp
    - Conversation update timestamp
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    folder_id: uuid.UUID | None
    project_id: uuid.UUID | None = None
    entry_agent: str | None = None
    project_memory_enabled: bool = True
    shared_from_conversation_id: uuid.UUID | None = None
    shared_by_user_id: uuid.UUID | None = None
    shared_at: datetime | None = None
    shared_base_message_count: int | None = None
    created_at: datetime
    updated_at: datetime


class ChatUploadLimits(BaseModel):
    """Public upload constraints, so the composer can validate early."""
    enabled: bool
    max_file_size_mb: int
    max_files_per_message: int


class AttachmentOut(BaseModel):
    """Attachment output schema for messages."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    mime_type: str | None
    file_size: int
    extracted_text: str | None
    extraction_status: str | None = None
    created_at: datetime


class MessageOut(BaseModel):
    """
    Message output schema.

    This schema represents the message data that can be returned to clients,
    including:
    - Message ID
    - Message role
    - Message content
    - Agent ID
    - Citations
    - Attachments
    - Message creation timestamp
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    agent_id: str | None
    agent_type: str | None = None
    citations: list[Any] | None
    tool_calls_log: list[dict[str, Any]] | None = None
    workflow_runs: list[dict[str, Any]] | None = None
    chart_data: dict[str, Any] | None = None
    pending_question: dict[str, Any] | None = None
    contract_review: dict[str, Any] | None = None
    has_trace: bool = False
    status: str = "success"
    error_category: str | None = None
    attachments: list[AttachmentOut] = []
    created_at: datetime


class MessageCostCallOut(BaseModel):
    id: uuid.UUID
    operation: str
    provider: str
    model: str
    model_name: str
    input_tokens: int
    output_tokens: int
    resource_units: float
    resource_unit: str
    billing_class: str
    cost_status: str
    billed_cost_eur: float | None
    billed_credits: float | None
    created_at: datetime


class MessageCostOut(BaseModel):
    message_id: uuid.UUID
    conversation_id: uuid.UUID
    has_usage_records: bool
    billed_cost_eur: float
    billed_credits: float
    unpriced_operation_count: int
    calls: list[MessageCostCallOut]


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    shared_by_name: str | None = None


class AgentOut(BaseModel):
    """
    Agent output schema.

    This schema represents the agent data that can be returned to clients,
    including:
    - Agent slug
    - Agent name
    - Agent description
    - Enabled tools
    - Routing flags
    """
    slug: str
    name: str | None = None
    description: str | None = None
    tools: list[str] | None = None
    suggested_prompts: list[str] = []
    allow_uploads: bool = True
    agent_type: str = "standard"
    is_router: bool = False
    is_orchestrator: bool = False
    memory_enabled: bool = False
    model_id: str | None = None


class AgentMemoryOut(BaseModel):
    """A single memory an agent has formed about the requesting user."""
    id: uuid.UUID
    category: str
    content: str
    status: str = "open"
    importance_score: float
    tags: list[str] | None = None
    access_count: int
    created_at: datetime
    updated_at: datetime


class ChatAttachmentOut(BaseModel):
    """
    Chat attachment output schema.

    Returned after a file is uploaded to a conversation.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    mime_type: str | None
    file_size: int
    extracted_text: str | None
    extraction_status: str | None = None
    created_at: datetime


class JiraTicketDraft(BaseModel):
    """
    Jira ticket draft schema.
    
    This schema represents a draft of a Jira ticket that can be generated
    from conversation context, including:
    - Ticket summary
    - Ticket description
    - Project key
    - Issue type
    """
    summary: str
    description: str
    project_key: str | None = None
    issue_type: str = "Task"


class JiraTicketCreateRequest(BaseModel):
    """
    Jira ticket create request schema.
    
    This schema represents the Jira ticket create request data that can be sent
    by clients, including:
    - Ticket summary
    - Ticket description
    - Project key
    - Issue type
    """
    summary: str = Field(max_length=255)
    description: str = Field(max_length=10_000)
    project_key: str | None = None
    issue_type: str = "Task"


class JiraTicketOut(BaseModel):
    """
    Jira ticket output schema.
    
    This schema represents the Jira ticket data that can be returned to clients,
    including:
    - Ticket ID
    - Ticket key
    - Ticket URL
    - Ticket summary
    """
    id: str
    key: str
    url: str
    summary: str


class ConversationFolderOut(BaseModel):
    """Conversation folder output schema."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None = None
    name: str
    color: str | None
    created_at: datetime
    updated_at: datetime


class ConversationFolderCreate(BaseModel):
    """Conversation folder create schema."""
    name: str = Field(min_length=1, max_length=100)
    color: str | None = None
    project_id: uuid.UUID | None = None


class ConversationFolderUpdate(BaseModel):
    """Conversation folder update schema."""
    name: str | None = Field(default=None, min_length=1, max_length=100)
    color: str | None = None


class MoveToFolderRequest(BaseModel):
    """Request schema to move a conversation to a folder."""
    folder_id: uuid.UUID | None


class RenameConversationRequest(BaseModel):
    """Request schema to rename a conversation."""
    title: str = Field(min_length=1, max_length=200)


class MessageFeedbackCreate(BaseModel):
    """Schema for creating feedback on an assistant message."""
    thumbs_up: bool
    comment: str | None = Field(default=None, max_length=2000)
    screenshot_attachment_id: uuid.UUID | None = None


class MessageFeedbackOut(BaseModel):
    """Schema for feedback output (admin view with full context)."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    message_id: uuid.UUID
    conversation_id: uuid.UUID
    user_id: uuid.UUID
    agent_id: str
    thumbs_up: bool
    comment: str | None
    screenshot_attachment_id: uuid.UUID | None
    conversation_snapshot: list[dict[str, Any]] | None = None
    tool_calls_log: list[dict[str, Any]] | None = None
    retrieved_sources: list[dict[str, Any]] | None = None
    conversation_actions: list[dict[str, Any]] | None = None
    created_at: datetime


class MessageFeedbackUserOut(BaseModel):
    """Schema for feedback output (user-facing, no snapshots)."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    message_id: uuid.UUID
    thumbs_up: bool
    comment: str | None
    created_at: datetime


class UserDataExport(BaseModel):
    """The full export bundle for GET /users/me/export-data."""
    exported_at: datetime
    conversations: list[ConversationDetail]
    memories: list[AgentMemoryOut]
    feedback: list[MessageFeedbackUserOut]


class ClearMyDataRequest(BaseModel):
    """Body for DELETE /users/me/data -- password re-entry is the
    confirmation step for this irreversible action."""
    password: str


class AgentFeedbackSummary(BaseModel):
    """Summary of feedback for an agent."""
    total: int
    thumbs_up: int
    thumbs_down: int
    up_rate_pct: float


class FeedbackTrendPoint(BaseModel):
    """One agent's daily thumbs up/down counts, for the analytics
    dashboard's feedback trend chart."""
    date: str
    agent_slug: str
    thumbs_up: int
    thumbs_down: int


class EditMessageRequest(BaseModel):
    """Request schema for editing a user message and resubmitting."""
    content: str = Field(min_length=1, max_length=8000)
    mode: Literal["auto", "quick", "mid", "deep"] = "auto"


class RegenerateRequest(BaseModel):
    """Request schema for regenerating an assistant response."""
    mode: Literal["auto", "quick", "mid", "deep"] = "auto"


class ReportExportRequest(BaseModel):
    """Request schema for exporting a message's markdown as a Word document.

    `markdown` is expected export-ready (citations already relinked to real
    source URLs, a References section already appended) -- the frontend
    owns that formatting since it already tracks citation/source dedup for
    on-screen rendering; this endpoint is a pure markdown-to-docx converter.
    """
    title: str = Field(min_length=1, max_length=300)
    markdown: str = Field(min_length=1, max_length=500_000)
    images: dict[str, str] | None = Field(default=None, max_length=32)

    @field_validator("images")
    @classmethod
    def _validate_export_images(cls, v):
        """Chart images arrive as image data URLs keyed by their markdown src."""
        if v is None:
            return v
        for src, data_url in v.items():
            if len(src) > 200 or not data_url.startswith("data:image/") or len(data_url) > 10_000_000:
                raise ValueError("invalid export image")
        return v


class ShareConversationRequest(BaseModel):
    """Recipients for a one-shot conversation fork. Each gets an independent
    copy owned by them; the original is untouched."""
    recipient_user_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class ShareableUserOut(BaseModel):
    """A teammate the current user can share a conversation with. Minimal
    shape -- just enough for the picker UI, no roles or PII beyond a name."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    first_name: str | None
    last_name: str | None


class ConversationShareOut(BaseModel):
    """One share the current user has sent out: who they shared with, when,
    and the forked copy's id (so the sharer can open the recipient's view in
    a read-only fashion later if desired)."""
    forked_conversation_id: uuid.UUID
    original_conversation_id: uuid.UUID
    recipient_user_id: uuid.UUID
    recipient_email: str
    recipient_name: str | None
    title: str | None
    shared_at: datetime


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    instructions: str = Field(default="", max_length=6000)
    context: str = Field(default="", max_length=12000)
    memory_enabled: bool = True

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Project name cannot be blank")
        return value.strip()


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    instructions: str | None = Field(default=None, max_length=6000)
    context: str | None = Field(default=None, max_length=12000)
    memory_enabled: bool | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Project name cannot be blank")
        return value.strip() if value is not None else None


class ProjectOut(ConversationFolderOut):
    instructions: str
    context: str
    memory_enabled: bool


class ConversationCreate(BaseModel):
    project_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None


class ProjectTransferRequest(BaseModel):
    project_id: uuid.UUID
    confirm_context_change: bool = False


class ProjectMemorySetting(BaseModel):
    enabled: bool


class ProjectMemoryWrite(BaseModel):
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Memory cannot be blank")
        return value.strip()


class ProjectMemoryOut(BaseModel):
    id: uuid.UUID
    content: str
    source_conversation_id: uuid.UUID | None = None
    source_message_id: uuid.UUID | None = None
    source_title: str | None = None
    edited: bool = False
    created_at: datetime


class ProjectFileOut(BaseModel):
    """Project file lists never ship the entire extracted document to the browser."""
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    filename: str
    mime_type: str | None
    file_size: int
    extraction_status: str | None
    created_at: datetime
