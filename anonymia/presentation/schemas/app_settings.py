from pydantic import BaseModel


class RegistrationStatusOut(BaseModel):
    """Exposé publiquement : permet au front de n'afficher l'inscription que si elle est ouverte."""

    open: bool


class AppSettingsOut(BaseModel):
    registration_open: bool


class UpdateAppSettingsRequest(BaseModel):
    registration_open: bool
