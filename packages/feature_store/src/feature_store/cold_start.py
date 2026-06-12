"""v3 Cold-start module — finds similar upazilas for imputing lag features.

For cold-start (orphan) upazilas, queries the nearest K known upazilas
by demographic similarity and returns neighbor-based lag estimates.

Uses sklearn NearestNeighbors (FAISS is optional if installed).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import structlog

try:
    import faiss

    _FAISS_AVAILABLE = True
except ImportError:
    _FAISS_AVAILABLE = False

from core.config import settings
from sklearn.neighbors import NearestNeighbors

logger = structlog.get_logger(__name__)

# Demographic feature columns used for similarity
_DEMOGRAPHIC_FEATURES = [
    "demand_index",
    "urban_score",
    "population",
    "median_income",
    "connectivity_score",
    "seasonality_cluster",
]


def _encode_upazila(
    demand_index: float = 0.0,
    urban_score: float = 0.0,
    population: int = 0,
    median_income: float = 0.0,
    connectivity_score: float = 0.0,
    seasonality_cluster: int = 0,
) -> np.ndarray:
    return np.array([
        float(demand_index),
        float(urban_score),
        float(population),
        float(median_income),
        float(connectivity_score),
        float(seasonality_cluster),
    ], dtype=np.float32)


class ColdStartIndex:
    """Similarity index for cold-start upazilas.

    Builds a NearestNeighbors index from known upazila demographic data.
    For orphan upazilas, retrieves K most similar known upazilas.
    """

    def __init__(self, k: int | None = None):
        self._k = k or settings.COLD_START_K
        self._index: NearestNeighbors | None = None
        self._known_vectors: list[np.ndarray] = []
        self._known_ids: list[str] = []
        self._faiss_index: Any = None

    def add_upazilas(
        self,
        upazila_ids: list[str],
        demand_indices: list[float] | None = None,
        urban_scores: list[float] | None = None,
        populations: list[int] | None = None,
        median_incomes: list[float] | None = None,
        connectivity_scores: list[float] | None = None,
        seasonality_clusters: list[int] | None = None,
    ) -> None:
        """Add known upazilas to the index."""
        n = len(upazila_ids)
        if n == 0:
            return

        di = demand_indices or [0.0] * n
        us = urban_scores or [0.0] * n
        po = populations or [0] * n
        mi = median_incomes or [0.0] * n
        cs = connectivity_scores or [0.0] * n
        sc = seasonality_clusters or [0] * n

        for i in range(n):
            vec = _encode_upazila(di[i], us[i], po[i], mi[i], cs[i], sc[i])
            self._known_vectors.append(vec)
            self._known_ids.append(upazila_ids[i])

    def build(self) -> None:
        """Build the similarity index from known vectors."""
        min_upazilas = settings.COLD_START_MIN_UPZILAS
        if len(self._known_vectors) < min_upazilas:
            logger.warning("cold_start.too_few_upazilas", count=len(self._known_vectors), min_required=min_upazilas)
            return

        X = np.stack(self._known_vectors, axis=0)

        use_faiss = _FAISS_AVAILABLE and not settings.COLD_START_FORCE_SKLEARN
        if use_faiss:
            dim = X.shape[1]
            self._faiss_index = faiss.IndexFlatL2(dim)
            self._faiss_index.add(X)
            logger.info("cold_start.faiss_index_built", upazilas=len(self._known_ids), dim=dim)
        else:
            self._index = NearestNeighbors(n_neighbors=min(self._k, len(X)), metric="euclidean")
            self._index.fit(X)
            logger.info("cold_start.sklearn_index_built", upazilas=len(self._known_ids))

    def query(
        self,
        upazila_id: str = "",
        demand_index: float = 0.0,
        urban_score: float = 0.0,
        population: int = 0,
        median_income: float = 0.0,
        connectivity_score: float = 0.0,
        seasonality_cluster: int = 0,
    ) -> list[dict[str, Any]]:
        """Find K nearest known upazilas for an orphan upazila.

        Returns list of {upazila_id, distance}.
        """
        if self._faiss_index is None and self._index is None:
            return []

        vec = _encode_upazila(demand_index, urban_score, population, median_income, connectivity_score, seasonality_cluster)
        vec_2d = vec.reshape(1, -1)

        k = min(self._k, len(self._known_ids))

        use_faiss = _FAISS_AVAILABLE and not settings.COLD_START_FORCE_SKLEARN
        if use_faiss and self._faiss_index is not None:
            distances, indices = self._faiss_index.search(vec_2d, k)
        elif self._index is not None:
            distances, indices = self._index.kneighbors(vec_2d, n_neighbors=k)
        else:
            return []

        results = []
        for idx, dist in zip(indices[0], distances[0]):
            results.append({
                "upazila_id": self._known_ids[idx],
                "distance": round(float(dist), 4),
            })
        return results

    @property
    def size(self) -> int:
        return len(self._known_ids)
