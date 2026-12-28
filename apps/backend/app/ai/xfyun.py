from app.ai.openai_compatible import OpenAICompatibleProvider


class XfyunSparkProvider(OpenAICompatibleProvider):
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "spark-x",
        base_url: str = "https://spark-api-open.xf-yun.com/x2/",
        **_: str,
    ):
        super().__init__(base_url=base_url, api_key=api_key, model=model, provider_name="xfyun_spark")

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"
