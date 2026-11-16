from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from anonymia.service.entities.pii import PIIType

# Taille maximale d'un document soumis (caractères). Borne la charge CPU des
# détecteurs, la taille des prompts LLM (donc le coût en tokens) et la mémoire.
MAX_CONTENT_CHARS: int = 50_000

StrategyName = Literal["masking", "pseudonymization", "llm_direct"]


class _ContentRequest(BaseModel):
    content: str = Field(max_length=MAX_CONTENT_CHARS)

    @field_validator("content")
    @classmethod
    def content_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Le contenu ne peut pas être vide.")
        return v


class DetectRequest(_ContentRequest):
    enabled_detectors: list[str] | None = None


class AnonymizeRequest(_ContentRequest):
    strategy: StrategyName = "masking"


class TraceRequest(_ContentRequest):
    strategy: StrategyName = "masking"
    enabled_detectors: list[str] | None = None


class PIISpanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: PIIType
    start: int
    end: int
    text: str
    confidence: float
    detector_name: str


class JudgeVerdictOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    is_adversarial: bool
    confidence: float
    reason: str


class DetectorsResponse(BaseModel):
    detectors: list[str]


class DetectResponse(BaseModel):
    spans: list[PIISpanOut]


class AnonymizeResponse(BaseModel):
    source_id: str
    content: str
    strategy: str
    pii_count: dict[PIIType, int]
    llm_anon_fallback: bool = False


class TraceResponse(BaseModel):
    detectors_active: dict[str, bool]
    injection_threats: list[str]
    llm_judge_verdict: JudgeVerdictOut | None
    spans: list[PIISpanOut]
    raw_spans: list[PIISpanOut]
    anonymized: str
    strategy: str
    pii_count: dict[PIIType, int]
    llm_anon_fallback: bool = False
    llm_anon_leaks: list[str] = []
