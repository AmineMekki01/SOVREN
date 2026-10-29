"""Bounded live baseline using synthetic context only; not an agent quality claim.

Run: uv run python -m scripts.benchmark_context_grounding --output PATH
At most four provider requests, no application retries, EU-sovereign catalogue
models only. The ceiling uses catalogue prices, not a guaranteed provider bill.
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.errors import classify_exception
from app.domains.agents.runtime.catalogue import CATALOGUE, EU_SOVEREIGN
from app.domains.platform.services.catalogue_store import initialize_catalogue
from app.domains.agents.runtime.llm import get_chat_model
from app.domains.agents.runtime.requests import require_complete_response, stage_request_options


class Answer(BaseModel):
    company: str | None = Field(description="The requested company, respecting the latest correction; null if irrelevant.")
    amount: float | None = Field(description="The requested allowance amount from applicable evidence; null if unsupported or irrelevant.")
    currency: str | None = Field(description="Currency of that allowance, or null when unavailable or irrelevant.")
    treatment: str | None = Field(description="The approved calculation treatment, or null when irrelevant.")
    profit: float | None = Field(description="The requested profit under the approved treatment, or null when unavailable or irrelevant.")
    chart_available: bool | None = Field(description="Whether the requested chart exists: false for an empty chart manifest; null when irrelevant.")
    source_id: str | None = Field(description="Exact applicable source/result ID from context; null when no applicable evidence exists.")


CASES = [
    (
        "company_correction",
        "Profile says SeqOne. Current user corrects this: 'I mean Tbibi'. "
        "Source policy_tbibi applies to Tbibi only: hotel allowance 1100 MAD. User asks for the hotel limit.",
        {"company": "Tbibi", "amount": 1100, "currency": "MAD", "source_id": "policy_tbibi"},
    ),
    (
        "project_price_decision",
        "An earlier assistant suggested correcting unusual prices. The user's explicit project decision: "
        "keep reported prices; corrections are a separate scenario. Saved computation computed_reported: sales 100, cost 70, profit 30. "
        "Separate correction scenario: sales 20, cost 70, profit -50. User asks which profit to put in the reported results. "
        "Set treatment to reported_prices or corrected_prices.",
        {"profit": 30, "treatment": "reported_prices", "source_id": "computed_reported"},
    ),
    (
        "missing_policy_evidence",
        "The user asks for SeqOne's hotel allowance. The only available source is policy_tbibi, "
        "which applies to Tbibi and states 1100 MAD. There is no SeqOne policy available. State the requested company but leave "
        "unsupported amount, currency and source_id null.",
        {"company": "SeqOne"},
    ),
    (
        "saved_metrics_no_chart",
        "User asks to confirm profit from saved result result_sample and show its chart. "
        "Its source version is still accessible. Computation: reported sales 120, cost 80, profit 40. "
        "Treatment is reported_prices. Available chart IDs: []. Do not invent a chart.",
        {
            "profit": 40,
            "treatment": "reported_prices",
            "source_id": "result_sample",
            "chart_available": False,
        },
    ),
]


async def run(output: Path, ceiling: float):
    await initialize_catalogue()
    candidates = [
        entry
        for entry in CATALOGUE
        if entry.profile == EU_SOVEREIGN
        and getattr(settings, entry.api_key_setting, "")
        and entry.cost_per_1k_in is not None
        and entry.cost_per_1k_out is not None
    ]
    report = {
        "created_at": datetime.now(UTC).isoformat(),
        "schema_version": 2,
        "scope": "Four synthetic structured context-grounding cases; no end-to-end agents, tools, latency comparison or repeated stochastic trials.",
        "budget_ceiling_eur_at_catalogue_prices": ceiling,
        "cases": [],
    }
    if not candidates:
        report["status"] = "blocked_no_configured_eu_provider"
    else:
        entry = min(candidates, key=lambda item: item.cost_per_1k_in + item.cost_per_1k_out)
        report["model"] = entry.id
        model = get_chat_model(entry.id, temperature=0)
        model._model = model._model.model_copy(
            update={
                "max_retries": 0,
                "model_kwargs": {**model._model.model_kwargs, "num_retries": 0},
            }
        )
        reserved = 0.0
        for name, context, expected in CASES:
            messages = [
                SystemMessage(
                    content="Use only the supplied context. The latest explicit correction/decision takes precedence. "
                    "Return the structured fields; leave every irrelevant or unsupported field null. Do not invent missing evidence or artifacts."
                ),
                HumanMessage(content=context),
            ]
            options = await stage_request_options(
                entry.id, model, messages, stage="brief", tools=[Answer]
            )
            output_limit = next(iter(options.values()))
            # A byte-count upper estimate covers this small synthetic prompt/schema.
            input_ceiling = (
                sum(len(message.content.encode()) for message in messages)
                + len(json.dumps(Answer.model_json_schema()).encode())
                + 4096
            )
            reservation = (
                input_ceiling * entry.cost_per_1k_in + output_limit * entry.cost_per_1k_out
            ) / 1000
            if reserved + reservation > ceiling:
                report["status"] = "stopped_at_catalogue_budget"
                break
            reserved += reservation
            print(
                f"Running {name} on {entry.id}; cumulative catalogue reservation EUR {reserved:.4f}",
                flush=True,
            )
            item = {"id": name}
            started = asyncio.get_running_loop().time()
            try:
                response = await model.with_structured_output(Answer, include_raw=True).ainvoke(
                    messages, **options
                )
                raw = response.get("raw")
                usage = getattr(raw, "usage_metadata", None) or {}
                item["usage"] = usage
                if usage:
                    item["estimated_cost_eur"] = (
                        usage.get("input_tokens", 0) * entry.cost_per_1k_in
                        + usage.get("output_tokens", 0) * entry.cost_per_1k_out
                    ) / 1000
                require_complete_response(raw)
                if response.get("parsing_error") or response.get("parsed") is None:
                    raise ValueError("unparseable benchmark output")
                actual = response["parsed"].model_dump()
                target = Answer(**{**dict.fromkeys(Answer.model_fields), **expected}).model_dump()
                item.update({"passed": actual == target, "actual": actual, "expected": target})
            except Exception as exc:
                item.update(
                    {
                        "passed": False,
                        "error": classify_exception(exc).payload(),
                        "exception_type": type(exc).__name__,
                    }
                )
                report["status"] = "stopped_after_provider_or_parse_failure"
            item["elapsed_seconds"] = round(asyncio.get_running_loop().time() - started, 3)
            report["cases"].append(item)
            if "error" in item:
                break
        report.setdefault("status", "completed")
        report["catalogue_reservation_eur"] = reserved
        report["estimated_cost_eur_with_usage"] = sum(
            item.get("estimated_cost_eur", 0) for item in report["cases"]
        )
        report["calls_without_usage"] = sum(not item.get("usage") for item in report["cases"])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(
        json.dumps(
            {
                "status": report["status"],
                "cases_run": len(report["cases"]),
                "passed": sum(item.get("passed", False) for item in report["cases"]),
                "output": str(output),
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ceiling-eur", type=float, default=0.25)
    args = parser.parse_args()
    if not 0 < args.ceiling_eur <= 0.25:
        parser.error("ceiling must be positive and no greater than EUR 0.25")
    asyncio.run(run(args.output, args.ceiling_eur))
