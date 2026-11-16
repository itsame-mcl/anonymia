from pydantic import BaseModel, ConfigDict

from anonymia.presentation.schemas.detection import StrategyName


class UserPreferencesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    default_strategy: StrategyName
    default_detectors: list[str] | None


class UpdatePreferencesRequest(BaseModel):
    default_strategy: StrategyName = "masking"
    default_detectors: list[str] | None = None
