from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from threading import Lock

import numpy as np
from fastembed import TextEmbedding


MODEL_NAME = "BAAI/bge-small-zh-v1.5"
MODEL_DIMENSION = 512
MODEL_DIRECTORY_NAME = "fast-bge-small-zh-v1.5"
MODEL_REVISION = "fastembed-optimized-v1"
MODEL_FINGERPRINT = hashlib.sha256(
    f"{MODEL_NAME}|{MODEL_DIMENSION}|{MODEL_REVISION}|normalized".encode()
).hexdigest()[:24]


def embedding_model_directory() -> Path:
    configured = os.getenv("YANTU_EMBEDDING_MODEL_DIR", "").strip()
    if configured:
        return Path(configured).resolve()
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "models" / MODEL_DIRECTORY_NAME
    return Path(__file__).resolve().parents[2] / "models" / MODEL_DIRECTORY_NAME


def local_embedding_available() -> bool:
    directory = embedding_model_directory()
    return (directory / "model_optimized.onnx").is_file() and (directory / "tokenizer.json").is_file()


class LocalBgeEmbeddingProvider:
    _model: TextEmbedding | None = None
    _lock = Lock()

    @property
    def fingerprint(self) -> str:
        return MODEL_FINGERPRINT

    @property
    def dimension(self) -> int:
        return MODEL_DIMENSION

    def _load(self) -> TextEmbedding:
        if self._model is not None:
            return self._model
        if not local_embedding_available():
            raise RuntimeError(f"本地中文 Embedding 模型不存在：{embedding_model_directory()}")
        with self._lock:
            if self._model is None:
                self._model = TextEmbedding(
                    model_name=MODEL_NAME,
                    specific_model_path=str(embedding_model_directory()),
                    local_files_only=True,
                    threads=max(1, min(4, os.cpu_count() or 1)),
                )
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, MODEL_DIMENSION), dtype=np.float32)
        vectors = np.asarray(list(self._load().embed(texts, batch_size=32)), dtype=np.float32)
        if vectors.shape != (len(texts), MODEL_DIMENSION):
            raise RuntimeError(f"Embedding 维度异常：{vectors.shape}")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.maximum(norms, np.float32(1e-12))


local_embeddings = LocalBgeEmbeddingProvider()
