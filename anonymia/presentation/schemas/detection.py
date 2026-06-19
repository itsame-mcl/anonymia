from typing import Literal

from pydantic import BaseModel, field_validator

from anonymia.service.entities.pii import PIIType


class JudgeVerdictOut(BaseModel):
    is_adversarial: bool
    confidence: float
    reason: str


class TraceRequest(BaseModel):
    content: str
    strategy: Literal["masking", "pseudonymization", "llm_direct"] = "masking"
    enabled_detectors: list[str] | None = None

    @field_validator("content")
    @classmethod
    def content_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Le contenu ne peut pas être vide.")
        return v


class TraceResponse(BaseModel):
    detectors_active: dict[str, bool]
    injection_threats: list[str]
    llm_judge_verdict: JudgeVerdictOut | None
    spans: list["PIISpanOut"]
    raw_spans: list["PIISpanOut"]
    anonymized: str
    strategy: str
    pii_count: dict[str, int]
    llm_anon_fallback: bool = False
    llm_anon_leaks: list[str] = []


class DetectRequest(BaseModel):
    content: str
    enabled_detectors: list[str] | None = None

    @field_validator("content")
    @classmethod
    def content_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Le contenu ne peut pas être vide.")
        return v


class DetectorsResponse(BaseModel):
    detectors: list[str]


class PIISpanOut(BaseModel):
    type: PIIType
    start: int
    end: int
    text: str
    confidence: float
    detector_name: str


class DetectResponse(BaseModel):
    spans: list[PIISpanOut]


class AnonymizeRequest(BaseModel):
    content: str
    strategy: Literal["masking", "pseudonymization", "llm_direct"] = "masking"

    @field_validator("content")
    @classmethod
    def content_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Le contenu ne peut pas être vide.")
        return v


class AnonymizeResponse(BaseModel):
    source_id: str
    content: str
    strategy: str
    pii_count: dict[PIIType, int]
    llm_anon_fallback: bool = False
