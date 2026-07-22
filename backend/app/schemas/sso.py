from pydantic import BaseModel


class SSOSettingsOut(BaseModel):
    provider_name: str
    client_id: str
    client_secret_set: bool
    issuer_url: str
    enabled: bool


class SSOSettingsUpdate(BaseModel):
    provider_name: str
    client_id: str
    client_secret: str | None = None
    issuer_url: str
    enabled: bool


class SSOTestRequest(BaseModel):
    issuer_url: str


class SSOTestResult(BaseModel):
    ok: bool
    authorization_endpoint: str | None = None
    token_endpoint: str | None = None
    jwks_uri: str | None = None
