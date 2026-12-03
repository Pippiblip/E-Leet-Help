from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

ComplexityClass = Literal[
    "O(1)",
    "O(log n)",
    "O(n)",
    "O(n log n)",
    "O(n^2)",
    "O(n^3)",
    "O(2^n)",
    "O(n!)",
    "other",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class Verdict(StrictModel):
    status_runtime: Annotated[StrictStr, Field(max_length=80)] | None = None
    status_memory: Annotated[StrictStr, Field(max_length=80)] | None = None
    runtime_percentile: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)] | None = None
    memory_percentile: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)] | None = None
    total_correct: Annotated[StrictInt, Field(ge=0)] | None = None
    total_testcases: Annotated[StrictInt, Field(ge=0)] | None = None


class HistoryItem(StrictModel):
    submission_id: Annotated[StrictStr, Field(min_length=1, max_length=32, pattern=r"^\d+$")]
    scores: dict[str, int]
    time_complexity: Annotated[StrictStr, Field(max_length=20)]
    space_complexity: Annotated[StrictStr, Field(max_length=20)]
    rubric_version: Annotated[StrictStr, Field(min_length=1, max_length=20)]
    prompt_version: Annotated[StrictStr, Field(min_length=1, max_length=40)] | None = None
    model: Annotated[StrictStr, Field(min_length=1, max_length=120)] | None = None
    ladder_version: Annotated[StrictStr, Field(min_length=1, max_length=80)] | None = None
    dimensions: dict[str, dict] = Field(default_factory=dict)


class AnalyzeRequest(StrictModel):
    install_id: UUID
    submission_id: Annotated[StrictStr, Field(min_length=1, max_length=32, pattern=r"^\d+$")]
    slug: Annotated[StrictStr, Field(min_length=1, max_length=100, pattern=r"^[a-z0-9-]{1,100}$")]
    title: Annotated[StrictStr, Field(min_length=1, max_length=200)]
    difficulty: Annotated[StrictStr, Field(min_length=1, max_length=40)]
    topic_tags: Annotated[list[Annotated[StrictStr, Field(max_length=80)]], Field(max_length=20)]
    lang: Annotated[StrictStr, Field(min_length=1, max_length=80)]
    code: Annotated[StrictStr, Field(min_length=1, max_length=65_536)]
    verdict: Verdict
    history: Annotated[list[HistoryItem], Field(max_length=3)]
    statement: Annotated[StrictStr, Field(max_length=12_000)] | None = None
    share_statement_ladder: bool = False
    keep_code: bool = False

    @model_validator(mode="after")
    def statement_requires_sharing_consent(self):
        if self.statement is not None and not self.share_statement_ladder:
            raise ValueError("A statement requires explicit sharing consent.")
        return self


class ScoreEvidence(StrictModel):
    check: Annotated[StrictStr, Field(min_length=1, max_length=10)]
    lines: Annotated[list[StrictInt], Field(max_length=20)]
    line_hashes: Annotated[list[Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]], Field(max_length=20)]
    quote: Annotated[StrictStr, Field(max_length=120)] | None

    @model_validator(mode="after")
    def matching_line_hashes(self):
        if len(self.lines) != len(self.line_hashes) or any(line < 1 for line in self.lines):
            raise ValueError("Evidence must contain one hash per positive line number.")
        return self


class LedgerItem(StrictModel):
    check: Annotated[StrictStr, Field(min_length=1, max_length=10)]
    sev: Annotated[StrictInt, Field(ge=1, le=3)]
    points: Annotated[float, Field(ge=0, le=3)]
    lines: Annotated[list[StrictInt], Field(max_length=20)]
    why: Annotated[StrictStr, Field(max_length=120)]
    fix: Annotated[StrictStr, Field(max_length=120)]


class Strength(StrictModel):
    check: Annotated[StrictStr, Field(min_length=1, max_length=10)]
    lines: Annotated[list[StrictInt], Field(max_length=20)]
    quote: Annotated[StrictStr, Field(max_length=120)] | None
    why: Annotated[StrictStr, Field(max_length=120)]


class Adjustment(StrictModel):
    name: Annotated[StrictStr, Field(min_length=1, max_length=40)]
    effect: float


class DimensionScore(StrictModel):
    value: Annotated[StrictInt, Field(ge=2, le=10)]
    base: Annotated[StrictInt, Field(ge=8, le=10)]
    ledger: Annotated[list[LedgerItem], Field(max_length=100)]
    strengths: Annotated[list[Strength], Field(max_length=9)]
    adjustments: Annotated[list[Adjustment], Field(max_length=10)]
    confidence: Literal["high", "low", "provisional", "disputed"]
    reason: Annotated[StrictStr, Field(max_length=140)]
    evidence: Annotated[list[ScoreEvidence], Field(max_length=100)]

    @model_validator(mode="after")
    def score_reconciles(self):
        if self.base not in {8, 10}:
            raise ValueError("Score base must be 8 or 10.")
        calculated = self.base - sum(item.points for item in self.ledger)
        calculated += sum(item.effect for item in self.adjustments)
        if abs(calculated - self.value) > 0.001:
            raise ValueError("Base, ledger, adjustments, and value do not reconcile.")
        return self


class Scores(StrictModel):
    quality: DimensionScore
    readability: DimensionScore
    concept: DimensionScore


class Complexity(StrictModel):
    time: ComplexityClass
    space: ComplexityClass
    label: Literal["agree", "llm_only", "disputed"]
    rung: Annotated[StrictStr, Field(max_length=40)] | None
    confidence: Literal["high", "low", "provisional", "disputed"]


class Suggested(StrictModel):
    approach: Annotated[StrictStr, Field(min_length=1, max_length=160)]
    time: ComplexityClass
    space: ComplexityClass


class Concept(StrictModel):
    name: Annotated[StrictStr, Field(min_length=1, max_length=100)]
    why: Annotated[StrictStr, Field(max_length=100)]
    patternTag: Annotated[StrictStr, Field(min_length=1, max_length=30)]


class Hints(StrictModel):
    repeatedWork: Annotated[StrictStr, Field(max_length=100)] | None
    bottleneck: Annotated[StrictStr, Field(max_length=100)] | None
    structure: Annotated[StrictStr, Field(max_length=100)] | None


class ValidationMetrics(StrictModel):
    dropped_findings: Annotated[StrictInt, Field(ge=0)]
    finding_candidates: Annotated[StrictInt, Field(ge=0)]
    judge_calls: Annotated[StrictInt, Field(ge=0, le=2)]
    complexity_escalated: bool


class AnalyzeResponse(StrictModel):
    rubric_version: Annotated[StrictStr, Field(min_length=1, max_length=20)]
    prompt_version: Annotated[StrictStr, Field(min_length=1, max_length=40)]
    model: Annotated[StrictStr, Field(min_length=1, max_length=120)]
    ladder_version: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
    analysis: Annotated[StrictStr, Field(min_length=1, max_length=1200)]
    scores: Scores
    complexity: Complexity
    suggested: Suggested
    concepts: Annotated[list[Concept], Field(min_length=1, max_length=3)]
    recommendations: Annotated[list[Annotated[StrictStr, Field(max_length=120)]], Field(max_length=2)]
    hints: Hints
    hint: Annotated[StrictStr, Field(max_length=300)] | None
    deltas: dict[str, Annotated[StrictStr, Field(max_length=120)]] = Field(default_factory=dict)
    validation: ValidationMetrics
