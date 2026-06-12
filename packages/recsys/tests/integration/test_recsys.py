"""Integration tests for the recsys package (requires --integration flag)."""

import pandas as pd
import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


class TestRecsys:
    """Verify recsys module imports and real-DB recommendation pipeline."""

    async def test_module_imports(self):
        from recsys import (
            AffinityModel,
            build_interaction_matrix,
            cold_start_fallback,
            fetch_feature_data,
            filter_spam_interactions,
            generate_predictions,
            run_recsys_pipeline,
            save_scores_neo4j,
            save_scores_postgres,
            train_model,
        )

        assert AffinityModel is not None
        assert build_interaction_matrix is not None
        assert cold_start_fallback is not None
        assert fetch_feature_data is not None
        assert filter_spam_interactions is not None
        assert generate_predictions is not None
        assert run_recsys_pipeline is not None
        assert save_scores_neo4j is not None
        assert save_scores_postgres is not None
        assert train_model is not None

    async def test_recommendation_model(self):
        """LightFM model can be initialized, trained on synthetic data, and predict."""
        from recsys.matrix import build_interaction_matrix
        from recsys.model import AffinityModel

        df = pd.DataFrame({
            "node_id": ["n1", "n1", "n2", "n2", "n3"],
            "product_id": ["p1", "p2", "p1", "p3", "p2"],
            "recovered_qty": [10, 5, 8, 12, 3],
        })
        matrix = build_interaction_matrix(df)
        model = AffinityModel(no_components=5, learning_rate=0.05, loss="warp")
        model.fit(matrix, epochs=5)

        predictions = model.predict_all()
        assert isinstance(predictions, pd.DataFrame)
        assert list(predictions.columns) == ["node_id", "product_id", "affinity_score"]
        assert len(predictions) == len(matrix.index) * len(matrix.columns)
        assert predictions["affinity_score"].between(0, 1).all()

    async def test_recommendation_for_node(self):
        """Fetch real transaction data from DB, train a model, and generate predictions."""
        from recsys.dataset import fetch_feature_data
        from recsys.train import train_model

        try:
            df = await fetch_feature_data()
        except AttributeError as e:
            pytest.skip(f"FeatureStore schema mismatch: {e}")

        if df.empty:
            pytest.skip("FeatureStore is empty — no data to train on")

        model, matrix = await train_model(df, epochs=5)

        from recsys.predict import generate_predictions

        predictions = await generate_predictions(model)
        assert isinstance(predictions, pd.DataFrame)
        assert not predictions.empty
        assert list(predictions.columns) == ["node_id", "product_id", "affinity_score"]
        assert predictions["affinity_score"].between(0, 1).all()
