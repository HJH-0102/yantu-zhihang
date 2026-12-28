import hashlib
import math
from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    @abstractmethod
    async def embed(self,texts:list[str])->list[list[float]]:...


class MockEmbeddingProvider(EmbeddingProvider):
    async def embed(self,texts:list[str])->list[list[float]]:
        vectors=[]
        for text in texts:
            digest=hashlib.sha256(text.encode()).digest();raw=[byte/255 for byte in digest[:16]];norm=math.sqrt(sum(value*value for value in raw)) or 1
            vectors.append([round(value/norm,6) for value in raw])
        return vectors

