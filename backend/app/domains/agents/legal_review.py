"""Legal Agent contract review pipeline.

Given a contract's full text plus a tenant's guidelines and gold-standard
template (both injected in full, not RAG-retrieved -- a review needs the
complete reference text, not a chunk-boundary-fuzzed fragment), produces a
structured, cited `ContractReview` in a single LLM call.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.messages import HumanMessage
from pydantic import BaseModel

from app.domains.agents.catalogue import DEFAULT_MODEL
from app.domains.agents.legal_review_prompts import LEGAL_REVIEW_PROMPT
from app.domains.agents.llm import get_chat_model
from app.domains.usage.services.token_tracker import record_usage as _record_token_usage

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
    """Extract usage_metadata from the raw LLM response behind a structured-output
    call and fire-and-forget record it. with_structured_output's default parsed
    return (a plain Pydantic model) carries no usage_metadata -- that only lives
    on the raw AIMessage, which is why run_legal_review asks for include_raw."""
    try:
        usage = getattr(raw_response, "usage_metadata", None)
        if usage is None:
            return
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        if input_tokens == 0 and output_tokens == 0:
            return
        asyncio.create_task(
            _record_token_usage(
                user_id=user_id,
                agent_slug=agent_slug,
                model=model_name,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                conversation_id=conversation_id,
            )
        )
    except Exception:
        logger.debug("Could not record legal review token usage", exc_info=True)


async def run_legal_review(
    contract_text: str,
    contract_filename: str,
    config: LegalReviewConfig,
    *,
    agent_slug: str = "legal",
    user_id: str | None = None,
    conversation_id: str | None = None,
) -> ContractReview:
    model = get_chat_model(config.review_model, temperature=0.1)
    structured_model = model.with_structured_output(_ReviewFindings, include_raw=True)
    prompt_content = LEGAL_REVIEW_PROMPT.format(
        contract_filename=contract_filename,
        contract_text=contract_text,
        guidelines_filename=config.guidelines_filename or "(none provided)",
        guidelines_text=config.guidelines_text or "(no guidelines provided)",
        template_filename=config.template_filename or "(none provided)",
        template_text=config.template_text or "(no gold-standard template provided)",
    )
    result = await structured_model.ainvoke([HumanMessage(content=prompt_content)])
    _record_review_tokens(result.get("raw"), agent_slug, config.review_model, user_id, conversation_id)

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
