"""Legal Agent contract review pipeline.

Given a contract's full text plus a tenant's guidelines and gold-standard
template (both injected in full, not RAG-retrieved -- a review needs the
complete reference text, not a chunk-boundary-fuzzed fragment), produces a
structured, cited `ContractReview` in a single LLM call.
"""

import logging
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.messages import HumanMessage
from pydantic import BaseModel

from app.domains.agents.runtime.catalogue import DEFAULT_MODEL
from app.domains.agents.specialties.legal_review_prompts import LEGAL_REVIEW_PROMPT
from app.domains.agents.runtime.llm import get_chat_model, resolve_agent_model
from app.domains.agents.runtime.requests import require_complete_response, stage_request_options
from app.core.execution_context import record_usage_from_context

logger = logging.getLogger(__name__)


class ClauseCitation(BaseModel):
    source: Literal["guidelines", "template"]
    locator: str


class ClauseFinding(BaseModel):
    clause_id: str
    clause_title: str
    contract_text_excerpt: str
    verdict: Literal["critical", "moderate", "compliant"]
    issue_explanation: str
    citations: list[ClauseCitation]
    suggested_text: str | None = None


class ContractReview(BaseModel):
    critical_count: int
    moderate_count: int
    compliant_count: int
    findings: list[ClauseFinding]


class _ReviewFindings(BaseModel):
    findings: list[ClauseFinding]


@dataclass
class LegalReviewConfig:
    """Configuration for a legal agent instance's contract review pipeline."""
    review_model: str = DEFAULT_MODEL
    guidelines_text: str = ""
    guidelines_filename: str = ""
    template_text: str = ""
    template_filename: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "LegalReviewConfig":
        if not data:
            return cls()
        return cls(
            review_model=data.get("review_model", DEFAULT_MODEL),
            guidelines_text=data.get("guidelines_text", ""),
            guidelines_filename=data.get("guidelines_filename", ""),
            template_text=data.get("template_text", ""),
            template_filename=data.get("template_filename", ""),
        )


def _record_review_tokens(
    raw_response: Any,
    agent_slug: str,
    model_name: str,
    user_id: str | None,
    conversation_id: str | None,
) -> None:
    """Record usage from the raw response returned by structured generation."""
    record_usage_from_context(
        raw_response,
        model_name,
        agent_slug=agent_slug,
        operation="legal_review",
        user_id=user_id,
        conversation_id=conversation_id,
    )


async def run_legal_review(
    contract_text: str,
    contract_filename: str,
    config: LegalReviewConfig,
    *,
    agent_slug: str = "legal",
    user_id: str | None = None,
    conversation_id: str | None = None,
    project_context: str = "",
) -> ContractReview:
    model_id = await resolve_agent_model(config.review_model)
    model = get_chat_model(model_id, temperature=0.1)
    structured_model = model.with_structured_output(_ReviewFindings, include_raw=True)
    prompt_content = LEGAL_REVIEW_PROMPT.format(
        contract_filename=contract_filename,
        contract_text=contract_text,
        guidelines_filename=config.guidelines_filename or "(none provided)",
        guidelines_text=config.guidelines_text or "(no guidelines provided)",
        template_filename=config.template_filename or "(none provided)",
        template_text=config.template_text or "(no gold-standard template provided)",
    )
    if project_context:
        prompt_content += "\n\nProject background (not contract text or authoritative review criteria):\n" + project_context[:32000]
    messages = [HumanMessage(content=prompt_content)]
    options = await stage_request_options(model_id, model, messages, stage="legal_review", tools=[_ReviewFindings])
    result = await structured_model.ainvoke(messages, **options)
    _record_review_tokens(result.get("raw"), agent_slug, model_id, user_id, conversation_id)
    require_complete_response(result.get("raw"))

    if result.get("parsing_error") is not None:
        raise result["parsing_error"]
    parsed = result.get("parsed")
    if parsed is None:
        raise ValueError("Legal review model returned no parseable findings")

    findings = parsed.findings
    return ContractReview(
        critical_count=sum(1 for f in findings if f.verdict == "critical"),
        moderate_count=sum(1 for f in findings if f.verdict == "moderate"),
        compliant_count=sum(1 for f in findings if f.verdict == "compliant"),
        findings=findings,
    )
