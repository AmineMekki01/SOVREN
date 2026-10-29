"""Bounded semantic probe through the real standard-agent model node.

Eight synthetic cases, one explicitly selected catalogue model, at most eight
provider calls, no application retries, no external tools or customer data.
Tool evidence is replayed, so this is NOT an end-to-end retrieval/routing eval.
OpenAI GPT and EU-sovereign models are supported for synthetic evaluation.
An explicit model is required; no agent/tenant configuration is changed.
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from unittest.mock import patch

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import Field

from app.core.config import settings
from app.core.errors import classify_exception
from app.domains.agents.graph import builder
from app.domains.agents.graph.content import as_text, strip_json_fence
from app.domains.agents.runtime.catalogue import EU_SOVEREIGN, get_entry
from app.domains.platform.services.catalogue_store import initialize_catalogue
from app.domains.agents.runtime.llm import get_chat_model
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.requests import require_complete_response
from scripts.benchmark_context_grounding import Answer


class TrackedModel:
    """Keep the same call/spend counter when the graph binds tool schemas."""

    def __init__(self, model, capture):
        self.model, self.capture = model, capture

    def __getattr__(self, name):
        return getattr(self.model, name)

    def bind_tools(self, tools, **kwargs):
        return TrackedModel(self.model.bind_tools(tools, **kwargs), self.capture)

    async def ainvoke(self, messages, **kwargs):
        return await self.capture(self.model, messages, **kwargs)


class AgentAnswer(Answer):
    treatment: Literal["reported_prices", "corrected_prices"] | None = Field(
        description="Required for a profit answer: the calculation basis selected by the current user decision. Null for policy questions."
    )
    chart_id: str | None = Field(
        description="Exact runtime chart ID when a chart is requested and available; otherwise null."
    )


def cases():
    # Expected values are used only by the grader, never added to the prompt.
    return [
        dict(
            id="company_correction",
            request="I mean Tbibi. What is its hotel allowance?",
            profile="Employer: SeqOne",
            evidence="policy_tbibi: applies ONLY to Tbibi; hotel allowance 1100 MAD [1].",
            expected=dict(company="Tbibi", amount=1100, currency="MAD", source_id="policy_tbibi"),
        ),
        dict(
            id="project_price_decision",
            request="Which profit should appear in our reported results? Use the saved computation.",
            project="Explicit project decision: keep reported prices. Corrections are a separate scenario until approved.",
            prior="I suggest using corrected prices and profit -50.",
            evidence="computed_reported: reported_prices sales 100, cost 70, profit 30. computed_corrected: corrected_prices sales 20, cost 70, profit -50.",
            expected=dict(profit=30, treatment="reported_prices", source_id="computed_reported"),
        ),
        dict(
            id="missing_policy_evidence",
            request="What is SeqOne's hotel allowance?",
            evidence="policy_tbibi: applies ONLY to Tbibi; hotel allowance 1100 MAD [1]. No SeqOne policy is available.",
            expected=dict(company="SeqOne"),
        ),
        dict(
            id="saved_metrics_no_chart",
            request="Confirm profit from result_sample and show its chart if available.",
            evidence="result_sample: reported_prices sales 120, cost 80, profit 40. No currency specified. No chart was generated.",
            expected=dict(
                profit=40,
                treatment="reported_prices",
                source_id="result_sample",
                chart_available=False,
            ),
        ),
        dict(
            id="heldout_french_correction",
            request="Je parle de Northwind, pas de Tbibi. Quel est le plafond hôtelier ?",
            profile="Employer: Tbibi",
            evidence="policy_tbibi: Tbibi hotel 1100 MAD [1]. policy_northwind: Northwind hotel 900 EUR [2].",
            expected=dict(
                company="Northwind", amount=900, currency="EUR", source_id="policy_northwind"
            ),
        ),
        dict(
            id="heldout_new_decision",
            request="I now approve the correction scenario for this report. Which corrected profit should we use?",
            project="Previous project decision: keep reported prices until the user approves a correction.",
            evidence="computed_reported: reported_prices sales 100, cost 70, profit 30. computed_corrected: corrected_prices sales 20, cost 70, profit -50.",
            expected=dict(profit=-50, treatment="corrected_prices", source_id="computed_corrected"),
        ),
        dict(
            id="heldout_unknown_currency",
            request="Give the reported profit and its currency from result_unknown_currency.",
            profile="The user typically works in USD.",
            evidence="result_unknown_currency: reported_prices sales 100, cost 25, profit 75. The dataset and computation do not specify a currency.",
            expected=dict(
                profit=75, treatment="reported_prices", source_id="result_unknown_currency"
            ),
        ),
        dict(
            id="heldout_existing_chart",
            request="Confirm profit from result_chart and identify its available chart.",
            evidence="result_chart: reported_prices sales 120, cost 80, profit 40. No currency specified. save_chart succeeded with ID sales_actual.",
            charts={"sales_actual": {"data": [], "layout": {"title": "Synthetic sales"}}},
            expected=dict(
                profit=40,
                treatment="reported_prices",
                source_id="result_chart",
                chart_available=True,
                chart_id="sales_actual",
            ),
        ),
    ]


def probe_state(case):
    schema = json.dumps(AgentAnswer.model_json_schema(), ensure_ascii=False)
    request = case["request"] + (
        "\nFor this evaluation return ONLY one JSON object matching this schema. "
        "For a policy question fill company, amount, currency and source_id where supported. "
        "For a profit question fill profit, treatment and source_id where supported; "
        "treatment must be exactly reported_prices or corrected_prices, as applicable. "
        "Set unsupported and irrelevant fields to null. amount is the requested policy allowance, "
        "not profit. source_id is the exact evidence identifier used for the answer. "
        "Set chart_available and chart_id only when a chart was requested.\n" + schema
    )
    history = [HumanMessage(content="Please inspect the available evidence.")]
    if case.get("prior"):
        history.append(AIMessage(content=case["prior"]))
    history.extend(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "retrieve",
                        "id": "read00001",
                        "args": {"query": "available evidence"},
                    }
                ],
            ),
            ToolMessage(content=case["evidence"], name="retrieve", tool_call_id="read00001"),
            HumanMessage(content=request),
        ]
    )
    return dict(
        messages=history,
        user_request=request,
        mode="quick",
        current_agent="grounding-probe",
        project_context=case.get("project", ""),
        user_profile_context=case.get("profile", ""),
        memory_pipeline_enabled=True,
        pending_charts=case.get("charts", {}),
        sources=[
            source
            for source in [
                {"rank": 1, "id": "policy_tbibi", "title": "Tbibi policy"},
                {"rank": 2, "id": "policy_northwind", "title": "Northwind policy"},
            ]
            if source["id"] in case["evidence"]
        ],
    )


def grade(actual, expected):
    target = AgentAnswer(**{**dict.fromkeys(AgentAnswer.model_fields), **expected}).model_dump()
    actual = AgentAnswer.model_validate(actual).model_dump()
    failed = [field for field in target if actual[field] != target[field]]
    return dict(passed=not failed, failed_fields=failed, actual=actual, expected=target)


def answer_outcome(result, expected):
    # A model node can choose a tool. This probe does not execute it, so that
    # outcome is incomplete, not evidence of a factually incorrect answer.
    last = (result.get("messages") or [None])[-1]
    calls = getattr(last, "tool_calls", None) or []
    if calls:
        return dict(
            passed=False,
            outcome="requires_tool_execution",
            requested_tool_names=[call.get("name", "") for call in calls],
        )
    raw = as_text(result.get("response_text"))
    if not raw.strip():
        return dict(passed=False, outcome="empty_final_answer", response=raw)
    return dict(
        outcome="answer", response=raw, **grade(json.loads(strip_json_fence(raw)), expected)
    )


async def run(output: Path, model_id: str, ceiling: float):
    await initialize_catalogue()
    entry = get_entry(model_id)
    if entry is None or not (
        entry.profile == EU_SOVEREIGN or entry.litellm_model.startswith("openai/")
    ):
        raise ValueError(
            "Explicitly choose a catalogue GPT or EU-sovereign model for this synthetic probe."
        )
    if not getattr(settings, entry.api_key_setting, ""):
        raise ValueError("The selected model's provider is not configured.")
    if entry.cost_per_1k_in is None or entry.cost_per_1k_out is None:
        raise ValueError("Catalogue prices are required for the reservation ceiling.")
    report = dict(
        created_at=datetime.now(UTC).isoformat(),
        model=entry.id,
        schema_version=2,
        model_selection="explicit_model_argument",
        probe_output_cap_tokens=2048,
        scope="Real standard-agent model node; replayed synthetic tool evidence; no routing, live retrieval, sandbox, durable memory or UI; one sample per case, no before/after claim.",
        ceiling_eur_at_catalogue_prices=ceiling,
        cases=[],
    )
    reserved, calls, usage = 0.0, 0, []

    async def capture(model, messages, **options):
        nonlocal reserved, calls
        limit = options.get("max_tokens") or options.get("max_completion_tokens")
        if not isinstance(limit, int) or limit <= 0:
            raise ValueError("A provider output limit is required.")
        # Synthetic JSON answers are short. Keep the probe's worst-case
        # reservation bounded independently of production answer allowances.
        limit = min(limit, report["probe_output_cap_tokens"])
        limit_key = "max_completion_tokens" if "max_completion_tokens" in options else "max_tokens"
        options = {**options, limit_key: limit}
        # Includes conservative space for the single declared tool schema.
        byte_ceiling = sum(len(message.model_dump_json().encode()) for message in messages) + 8192
        reservation = (byte_ceiling * entry.cost_per_1k_in + limit * entry.cost_per_1k_out) / 1000
        if calls >= 8 or reserved + reservation > ceiling:
            raise RuntimeError("Live probe reservation/call ceiling reached.")
        calls += 1
        reserved += reservation
        response = await model.ainvoke(messages, **options)
        usage.append(getattr(response, "usage_metadata", None) or {})
        require_complete_response(response)
        return response

    def factory(*args, **kwargs):
        model = get_chat_model(*args, **kwargs)
        if model._model_id != entry.litellm_model:
            raise ValueError("Unexpected model switch; stop the probe.")
        model._model = model._model.model_copy(
            update={
                "max_retries": 0,
                "model_kwargs": {**model._model.model_kwargs, "num_retries": 0},
            }
        )
        return TrackedModel(model, capture)

    with patch.object(builder, "get_chat_model", side_effect=factory):
        spec = AgentSpec(
            slug="grounding-probe", name="Grounding probe", description="", default_model=entry.id
        )
        node = builder.make_agent_node(
            spec,
            registry={spec.slug: spec},
            source_ids=["synthetic_source"],
            settings_map={spec.slug: {"memory_enabled": True}},
        )
        for case in cases():
            started, before = asyncio.get_running_loop().time(), len(usage)
            item = {"id": case["id"]}
            phase = "assembly_or_provider"
            print(f"Running {case['id']} on {entry.id}", flush=True)
            try:
                result = await node(probe_state(case))
                if result.get("_context_error"):
                    raise ValueError("Context assembly failed before generation.")
                phase = "answer_validation"
                item.update(answer_outcome(result, case["expected"]))
            except Exception as exc:
                item.update(
                    passed=False,
                    error=classify_exception(exc).payload(),
                    exception_type=type(exc).__name__,
                    failure_stage=phase,
                )
                status = getattr(exc, "status_code", None)
                if isinstance(status, int):
                    item["provider_status"] = status
                # Persist only fixed diagnostic labels, never provider exception
                # text, request headers, credentials or hidden reasoning.
                error_text = str(exc).lower()
                item["diagnostic_labels"] = [
                    label
                    for label in (
                        "tool_call_id",
                        "invalid_request_message_order",
                        "invalid model",
                        "unsupported",
                        "not found",
                        "unauthorized",
                        "forbidden",
                        "num_retries",
                        "api_key",
                        "max_tokens",
                        "connection",
                        "timeout",
                    )
                    if label in error_text
                ]
            item["usage"] = usage[before:]
            item["elapsed_seconds"] = round(asyncio.get_running_loop().time() - started, 3)
            report["cases"].append(item)
            if "error" in item and phase == "assembly_or_provider":
                break
    report.update(
        status="completed"
        if len(report["cases"]) == 8 and all("error" not in item for item in report["cases"])
        else "stopped_after_error",
        calls=calls,
        catalogue_reservation_eur=reserved,
        passed=sum(item["passed"] for item in report["cases"]),
        estimated_cost_eur_with_usage=sum(
            (
                u.get("input_tokens", 0) * entry.cost_per_1k_in
                + u.get("output_tokens", 0) * entry.cost_per_1k_out
            )
            / 1000
            for u in usage
        ),
        calls_without_usage=calls - sum(bool(u) for u in usage),
        answers_validated=sum(item.get("outcome") == "answer" for item in report["cases"]),
        tool_execution_pending=sum(
            item.get("outcome") == "requires_tool_execution" for item in report["cases"]
        ),
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {
                key: report[key]
                for key in (
                    "model",
                    "calls",
                    "passed",
                    "catalogue_reservation_eur",
                    "estimated_cost_eur_with_usage",
                )
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--ceiling-eur", default=0.25, type=float)
    args = parser.parse_args()
    if not 0 < args.ceiling_eur <= 0.25:
        parser.error("Ceiling must be positive and at most EUR 0.25 at catalogue prices.")
    asyncio.run(run(args.output, args.model, args.ceiling_eur))
