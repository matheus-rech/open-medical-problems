from functools import lru_cache
import os
from typing import List

def embed_text(text: str, dim: int) -> List[float]:
    """
    Return a normalized embedding vector of length `dim`.

    Raises:
      - NotImplementedError when embeddings are disabled
      - ValueError for unknown providers or dimension mismatch
      - ImportError/ModuleNotFoundError if optional deps not installed
    """
    provider = os.getenv("EMBEDDING_PROVIDER", "none").lower().strip()

    if provider == "none":
        raise NotImplementedError("Embeddings disabled (EMBEDDING_PROVIDER=none).")

    if provider == "sentence_transformers":
        return _embed_sentence_transformers(text, dim)

    raise ValueError(f"Unknown EMBEDDING_PROVIDER={provider!r}")

@lru_cache(maxsize=1)
def _st_model():
    from sentence_transformers import SentenceTransformer
    model_name = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-mpnet-base-v2")
    return SentenceTransformer(model_name)

def _embed_sentence_transformers(text: str, dim: int) -> List[float]:
    vec = _st_model().encode([text], normalize_embeddings=True)[0]
    if len(vec) != dim:
        raise ValueError(f"Embedding dimension mismatch: got {len(vec)}, expected {dim}")
    return vec.tolist()
