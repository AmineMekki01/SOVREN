from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class SourceInfo(TypedDict):
    rank: int
    title: str
    id: str


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    user_request: str | None
    file_manifest: list[dict] | None
    _file_tools_enabled: bool | None
    _analysis_results_enabled: bool | None
    analysis_results: dict[str, dict] | None
    new_analysis_results: dict[str, dict] | None
    current_agent: str
    routing_agent: str | None
    routing_entry_agent: str | None
    orchestrator_agent: str | None
    forced_agent: str | None
    sources: list[SourceInfo] | None
    mode: str | None
    effective_mode: str | None
    agent_type: str | None
    retrieval_budget: int | None
    reflection_done: bool | None
    step_count: int | None
    _needs_rethink: bool | None
    _citation_registry: dict[str, int] | None
    user_allowed_slugs: list[str] | None
    response_text: str | None
    orchestrator_history: list[dict] | None
    _orchestrator_result_pending: bool | None
    user_id: str | None
    user_email: str | None
    conversation_id: str | None
    agent_message_id: str | None
    trace_id: str | None
    project_context: str | None
    _project_scope: str | None
    project_file_context: str | None
    memory_context: str | None
    user_profile_context: str | None
    commitment_context: str | None
    recall_context: str | None
    memory_pipeline_enabled: bool | None
    memory_disabled: bool | None
    _needs_revision: bool | None
    _memory_revised: bool | None
    pending_attachments: list[dict] | None
    pending_charts: dict[str, dict] | None
    pending_workflow_runs: list[dict] | None
    pending_new_question: dict | None
    _execute_code_calls: int | None
    _answer_validation_attempts: int | None
    _answer_needs_repair: bool | None
    _analysis_completion_attempts: int | None
    _analysis_needs_completion: bool | None
    _coding_finished: bool | None
    _coding_needs_completion: bool | None
    _coding_completion_attempts: int | None
    _coding_browser_image: dict | None
    _coding_plan: dict | None
    _mode_resolution_logged: bool | None
    _history_recall_enabled: bool | None
    _context_error: str | None
    pending_contract_review: dict | None
    contract_review: dict | None
