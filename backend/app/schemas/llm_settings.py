from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

TracingMode = Literal["full", "masked", "off"]
SovereigntyProfileLiteral = Literal["frontier_eu_resident", "eu_sovereign"]


class LLMSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tracing_mode: TracingMode = "full"
    sovereignty_profile: str = "eu_sovereign"
    eval_judge_model: str | None = None


class LLMSettingsUpdate(BaseModel):
    tracing_mode: TracingMode = "full"
    sovereignty_profile: SovereigntyProfileLiteral = "eu_sovereign"
    eval_judge_model: str | None = None
