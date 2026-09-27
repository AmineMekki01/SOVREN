import uuid
from datetime import datetime
from typing import Any

import regex
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator


class EvalOutputAssertions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exact: str | None = Field(default=None, max_length=5000)
    must_contain: list[str] = Field(default_factory=list, max_length=20)
    must_not_contain: list[str] = Field(default_factory=list, max_length=20)
    regex: list[str] = Field(default_factory=list, max_length=20)
    @field_validator("regex")
    @classmethod
    def validate_regex(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            if len(pattern) > 256:
                raise ValueError("Regex patterns must be 256 characters or fewer")
            try:
                regex.compile(pattern)
            except regex.error as exc:
                raise ValueError("Invalid regex pattern") from exc
        return patterns


class EvalToolArgumentAssertions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_keys: list[str] = Field(default_factory=list, max_length=32)
    equals: dict[str, Any] = Field(default_factory=dict)


class EvalToolAssertions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required: list[str] = Field(default_factory=list, max_length=20)
    forbidden: list[str] = Field(default_factory=list, max_length=20)
    arguments: dict[str, EvalToolArgumentAssertions] = Field(default_factory=dict)


class EvalSourceAssertions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_document_ids: list[str] = Field(
        default_factory=list, max_length=50,
        validation_alias=AliasChoices("allowed_document_ids", "allowed_ids"),
    )
    required_document_ids: list[str] = Field(
        default_factory=list, max_length=50,
        validation_alias=AliasChoices("required_document_ids", "required_ids"),
    )
    forbidden_document_ids: list[str] = Field(
        default_factory=list, max_length=50,
        validation_alias=AliasChoices("forbidden_document_ids", "forbidden_ids"),
    )
    require_citations: bool = False


class EvalAssertions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output: EvalOutputAssertions | None = None
    tools: EvalToolAssertions | None = None
    sources: EvalSourceAssertions | None = None


class AgentEvalTestCreate(BaseModel):
    question: str
    expected_answer: str
    assertions: EvalAssertions = Field(default_factory=EvalAssertions)


class AgentEvalTestUpdate(BaseModel):
    question: str | None = None
    expected_answer: str | None = None
    assertions: EvalAssertions | None = None


class AgentEvalTestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    test_set_id: uuid.UUID
    question: str
    expected_answer: str
    assertions: dict[str, Any] | None = None
    created_at: datetime


class AgentEvalTestSetCreate(BaseModel):
    name: str
    description: str | None = None


class AgentEvalTestSetUpdate(BaseModel):
    name: str | None = None
    description: str | None = None


class AgentEvalTestSetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: uuid.UUID
    name: str
    description: str | None = None
    created_at: datetime
    created_by: str


class AgentEvalTestSetDetailOut(AgentEvalTestSetOut):
    tests: list[AgentEvalTestOut] = []


class AgentEvalRunCreate(BaseModel):
    name: str
    test_set_ids: list[uuid.UUID]
    thresholds: dict[str, float] = {"answer_correctness": 0.5, "faithfulness": 0.5, "answer_relevancy": 0.5}


class AgentEvalRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: uuid.UUID
    name: str
    status: str
    error_code: str | None = None
    thresholds: dict[str, float]
    config_source: str = "published"
    config_hash: str | None = None
    test_hash: str | None = None
    judge_model: str | None = None
    agent_version_id: uuid.UUID | None = None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    created_by: str
    pass_count: int = 0
    fail_count: int = 0
    total_tests: int = 0


class AgentEvalResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    test_id: uuid.UUID
    test_name: str = ""
    question: str = ""
    expected_answer: str | None = None
    assertions: dict[str, Any] | None = None
    actual_answer: str | None = None
    retrieved_contexts: list[str] | None = None
    metrics: dict[str, Any] | None = None
    metric_passes: dict[str, bool] | None = None
    details: dict[str, Any] | None = None
    score: float | None = None
    passed: bool | None = None
    status: str = "completed"
    error: str | None = None
    duration_ms: int | None = None
    trace_url: str | None = None
    created_at: datetime


class AgentEvalRunDetailOut(AgentEvalRunOut):
    results: list[AgentEvalResultOut] = []


class AgentEvalScheduleCreate(BaseModel):
    name: str
    frequency: str
    interval: int = 1
    start_date: datetime
    end_date: datetime | None = None
    test_set_ids: list[uuid.UUID] = []
    thresholds: dict[str, float] = {"answer_correctness": 0.5, "faithfulness": 0.5, "answer_relevancy": 0.5}
    enabled: bool = True


class AgentEvalScheduleUpdate(BaseModel):
    name: str | None = None
    frequency: str | None = None
    interval: int | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None
    test_set_ids: list[uuid.UUID] | None = None
    thresholds: dict[str, float] | None = None
    enabled: bool | None = None


class AgentEvalScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: uuid.UUID
    name: str
    frequency: str
    interval: int
    start_date: datetime
    end_date: datetime | None = None
    test_set_ids: list[Any] | None = None
    thresholds: dict[str, Any] | None = None
    enabled: bool
    last_triggered_at: datetime | None = None
    created_at: datetime
    created_by: str
