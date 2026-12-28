from app.ai.base import AIProvider
from app.ai.mock import MockAIProvider
from app.ai.ollama import OllamaProvider
from app.ai.openai_compatible import DeepSeekProvider, OpenAICompatibleProvider
from app.ai.xfyun import XfyunSparkProvider


def create_provider(provider:str,*,api_key:str="",base_url:str="",model:str="",app_id:str="",api_secret:str="",domain:str="")->AIProvider:
    if provider=="mock":return MockAIProvider()
    if not api_key and provider in {"deepseek","openai_compatible","xfyun_spark"}:
        raise ValueError(f"{provider} API 密钥未配置")
    if provider=="deepseek":return DeepSeekProvider(api_key=api_key,model=model or "deepseek-v4-flash",base_url=base_url or "https://api.deepseek.com")
    if provider=="openai_compatible":return OpenAICompatibleProvider(base_url=base_url or "https://api.openai.com/v1",api_key=api_key,model=model or "gpt-4.1-mini")
    if provider=="ollama":return OllamaProvider(base_url=base_url or "http://127.0.0.1:11434",model=model or "qwen2.5:7b")
    if provider=="xfyun_spark":return XfyunSparkProvider(api_key=api_key,model=model or "spark-x",base_url=base_url or "https://spark-api-open.xf-yun.com/x2/")
    raise ValueError(f"未知 Provider：{provider}")
