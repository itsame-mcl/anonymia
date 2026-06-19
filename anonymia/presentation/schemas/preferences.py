from typing import Literal

from pydantic import BaseModel


class UserPreferencesOut(BaseModel):
    default_strategy: Literal["masking", "pseudonymization", "llm_direct"]
    default_detectors: list[str] | None


class UpdatePreferencesRequest(BaseModel):
    default_strategy: Literal["masking", "pseudonymization", "llm_direct"] = "masking"
    default_detectors: list[str] | None = None
