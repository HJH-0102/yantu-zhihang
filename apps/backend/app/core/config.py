from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "YanTu AI Backend"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    api_token: str = "development-only-token"
    data_dir: Path = Path("data")
    log_level: str = "INFO"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-v4-flash"
    deepseek_base_url: str = "https://api.deepseek.com"
    xfyun_spark_api_key: str = ""
    xfyun_spark_model: str = "spark-x"
    xfyun_spark_base_url: str = "https://spark-api-open.xf-yun.com/x2/"
    resource_web_search_enabled: bool = True

    model_config = SettingsConfigDict(
        env_prefix="YANTU_",
        env_file=".env",
        extra="ignore",
    )

    @property
    def database_url(self) -> str:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'yantu.db').as_posix()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
