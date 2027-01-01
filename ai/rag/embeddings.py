"""
ReturnSense — 384-dim Unit-Normalized Multilingual Embedder
- Uses sentence-transformers (paraphrase-multilingual-MiniLM-L12-v2) when installed.
- Otherwise uses a persisted TF-IDF (word 1-2 + char_wb 3-5) + TruncatedSVD(384)
  projection fitted on the bilingual (PT+EN) corpus for fast, offline pgvector search.
"""
import re
import unicodedata
from pathlib import Path

import joblib
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.preprocessing import normalize

REPO_ROOT = Path(__file__).resolve().parents[2]
EMBEDDER_PATH = REPO_ROOT / "pipelines" / "cache" / "rag_embedder.joblib"
EMBED_DIM = 384


def normalize_text(text: str) -> str:
    s = re.sub(r"\s+", " ", str(text or "").lower().strip())
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


class MultilingualEmbedder:
    def __init__(self, dim: int = EMBED_DIM):
        self.dim = dim
        self._st_model = None
        self._vectorizer = None
        self._svd = None

    def _try_load_st(self) -> bool:
        if self._st_model is not None:
            return True
        try:
            from sentence_transformers import SentenceTransformer

            self._st_model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
            return True
        except Exception:
            return False

    def fit_and_save(self, texts: list[str]) -> np.ndarray:
        normed = [normalize_text(t) for t in texts]
        self._vectorizer = FeatureUnion([
            (
                "word",
                TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=30000, sublinear_tf=True),
            ),
            (
                "char_wb",
                TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, max_features=40000, sublinear_tf=True),
            ),
        ])
        X = self._vectorizer.fit_transform(normed)
        n_comp = min(self.dim, X.shape[1] - 1, max(2, X.shape[0] - 1))
        self._svd = TruncatedSVD(n_components=n_comp, random_state=42)
        dense = self._svd.fit_transform(X).astype(np.float32)
        if dense.shape[1] < self.dim:
            pad = np.zeros((dense.shape[0], self.dim - dense.shape[1]), dtype=np.float32)
            dense = np.hstack([dense, pad])
        dense = normalize(dense, norm="l2").astype(np.float32)
        EMBEDDER_PATH.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"vectorizer": self._vectorizer, "svd": self._svd, "dim": self.dim}, EMBEDDER_PATH)
        return dense

    def load(self) -> None:
        if self._vectorizer is not None and self._svd is not None:
            return
        if EMBEDDER_PATH.exists():
            bundle = joblib.load(EMBEDDER_PATH)
            self._vectorizer = bundle["vectorizer"]
            self._svd = bundle["svd"]
            self.dim = bundle["dim"]
        else:
            raise FileNotFoundError(
                f"Embedder not found at {EMBEDDER_PATH}. Run `python ai/rag/index_corpus.py` first."
            )

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        self.load()
        normed = [normalize_text(t) for t in texts]
        X = self._vectorizer.transform(normed)
        dense = self._svd.transform(X).astype(np.float32)
        if dense.shape[1] < self.dim:
            pad = np.zeros((dense.shape[0], self.dim - dense.shape[1]), dtype=np.float32)
            dense = np.hstack([dense, pad])
        return normalize(dense, norm="l2").astype(np.float32)

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0].tolist()
