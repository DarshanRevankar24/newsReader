import os
import sys
import types
import numpy as np

# Ensure hf_space is on sys.path
HF_SPACE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if HF_SPACE_DIR not in sys.path:
    sys.path.insert(0, HF_SPACE_DIR)


def _deterministic_encode(text: str):
    """Lightweight deterministic 384-dim embedding for fast unit tests without Torch."""
    vec = np.zeros(384, dtype=np.float32)
    lower = (text or "").lower()
    if any(k in lower for k in ("ai", "openai", "gpt", "tech", "model")):
        vec[0] = 1.0
    if any(k in lower for k in ("gpt-5", "openai")):
        vec[1] = 1.0
    if any(k in lower for k in ("pasta", "cook", "recipe", "food")):
        vec[2] = 1.0
    if np.linalg.norm(vec) == 0:
        vec[3] = 1.0
    return vec / np.linalg.norm(vec)


# Stub sentence_transformers before utils.embeddings imports it
if "sentence_transformers" not in sys.modules:
    stub_mod = types.ModuleType("sentence_transformers")

    class _FakeSentenceTransformer:
        def __init__(self, *args, **kwargs):
            pass

        def encode(self, text):
            return _deterministic_encode(text)

    stub_mod.SentenceTransformer = _FakeSentenceTransformer
    sys.modules["sentence_transformers"] = stub_mod
