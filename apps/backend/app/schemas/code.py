from pydantic import BaseModel, Field, SecretStr


class CodeRunRequest(BaseModel):
    language: str
    source: str
    stdin: str = ""
    timeout_seconds: float = Field(default=5, ge=0.1, le=10)
    lab_id: int | None = None
    goal: str = ""


class CodeSubmitRequest(BaseModel):
    lab_id: int
    language: str
    source: str
    timeout_seconds: float = Field(default=5, ge=0.1, le=10)


class CodeAnalyzeRequest(BaseModel):
    language: str
    source: str
    goal: str = Field(default="", max_length=2000)
    stdin: str = Field(default="", max_length=100_000)
    api_key: SecretStr
    model: str = "deepseek-v4-flash"


class SimulatorRequest(BaseModel):
    simulator_type: str
    parameters: dict[str, object] = Field(default_factory=dict)
