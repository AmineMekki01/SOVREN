from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.domains.agents.legal_review import (
    ClauseCitation,
    ClauseFinding,
    ContractReview,
    LegalReviewConfig,
    run_legal_review,
)

pytestmark = pytest.mark.asyncio


def test_clause_finding_requires_valid_verdict():
    with pytest.raises(ValueError):
        ClauseFinding(
            clause_id="4.2",
            clause_title="Limitation of Liability",
            contract_text_excerpt="...",
            verdict="invalid-verdict",
            issue_explanation="bad",
            citations=[],
        )


def test_clause_finding_suggested_text_defaults_to_none():
    finding = ClauseFinding(
        clause_id="9.0",
        clause_title="Governing Law",
        contract_text_excerpt="...",
        verdict="compliant",
        issue_explanation="Matches template.",
        citations=[],
    )
    assert finding.suggested_text is None


def test_contract_review_holds_findings_list():
    finding = ClauseFinding(
        clause_id="4.2",
        clause_title="Limitation of Liability",
        contract_text_excerpt="...",
        verdict="critical",
        issue_explanation="Cap too low.",
        citations=[ClauseCitation(source="guidelines", locator="Guidelines §3.1")],
        suggested_text="Liability shall not exceed 2x annual contract value.",
    )
    review = ContractReview(critical_count=1, moderate_count=0, compliant_count=0, findings=[finding])
    assert review.findings[0].citations[0].source == "guidelines"


def test_legal_review_config_from_dict_defaults():
    config = LegalReviewConfig.from_dict(None)
    assert config.guidelines_text == ""
    assert config.template_text == ""


def test_legal_review_config_from_dict_populates_fields():
    config = LegalReviewConfig.from_dict(
        {
            "review_model": "gpt-5.6-luna",
            "guidelines_text": "No unlimited liability.",
            "guidelines_filename": "guidelines.pdf",
            "template_text": "Template clause text.",
            "template_filename": "template.docx",
        }
    )
    assert config.review_model == "gpt-5.6-luna"
    assert config.guidelines_filename == "guidelines.pdf"
    assert config.template_filename == "template.docx"


async def test_run_legal_review_computes_counts_from_findings():
    findings = [
        ClauseFinding(
            clause_id="4.2",
            clause_title="Limitation of Liability",
            contract_text_excerpt="Liability capped at fees paid.",
            verdict="critical",
            issue_explanation="Cap too low.",
            citations=[ClauseCitation(source="guidelines", locator="Guidelines §3.1")],
            suggested_text="Liability shall not exceed 2x annual contract value.",
        ),
        ClauseFinding(
            clause_id="7.1",
            clause_title="Termination for Convenience",
            contract_text_excerpt="No notice period specified.",
            verdict="moderate",
            issue_explanation="Missing 30-day notice.",
            citations=[ClauseCitation(source="guidelines", locator="Guidelines §5.4")],
            suggested_text="Either party may terminate with 30 days' notice.",
        ),
        ClauseFinding(
            clause_id="9.0",
            clause_title="Governing Law",
            contract_text_excerpt="Governed by the laws of France.",
            verdict="compliant",
            issue_explanation="Matches template.",
            citations=[],
        ),
    ]
    mock_response = MagicMock(findings=findings)
    mock_structured_model = MagicMock()
    mock_structured_model.ainvoke = AsyncMock(return_value=mock_response)
    mock_model = MagicMock()
    mock_model.with_structured_output.return_value = mock_structured_model

    config = LegalReviewConfig(
        guidelines_text="No unlimited liability. 30-day notice required.",
        guidelines_filename="guidelines.pdf",
        template_text="Template clause text.",
        template_filename="template.docx",
    )

    with patch("app.domains.agents.legal_review.get_chat_model", return_value=mock_model):
        review = await run_legal_review(
            contract_text="Full contract text...",
            contract_filename="vendor-contract.pdf",
            config=config,
        )

    assert review.critical_count == 1
    assert review.moderate_count == 1
    assert review.compliant_count == 1
    assert review.findings == findings
    mock_structured_model.ainvoke.assert_awaited_once()
