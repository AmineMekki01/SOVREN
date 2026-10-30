from pydantic import BaseModel, ConfigDict, Field


class ExtensionManifest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slug: str = Field(pattern=r'^[a-z0-9]+(?:-[a-z0-9]+)*$', max_length=100)
    version: str = Field(pattern=r'^\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?$', max_length=50)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    handlers: list[str] = Field(min_length=1, max_length=30)
    deny_handlers: list[str] = Field(default_factory=list, max_length=30)
    audit_tools: bool = True


class ExtensionInstall(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slug: str = Field(max_length=100)
    version: str = Field(max_length=50)
    digest: str = Field(pattern=r'^[a-f0-9]{64}$')
    tool_slugs: list[str] = Field(min_length=1, max_length=30)


class ExtensionStatus(BaseModel):
    enabled: bool
