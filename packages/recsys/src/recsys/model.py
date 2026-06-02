import numpy as np
import pandas as pd
import structlog
from lightfm import LightFM
from scipy.sparse import coo_matrix

logger = structlog.get_logger()

class AffinityModel:
    def __init__(self, no_components=30, learning_rate=0.05, loss='warp'):
        """
        LightFM model for node-product affinity.
        Using WARP (Weighted Approximate-Rank Pairwise) loss as specified in CLAUDE.md.
        """
        self.model = LightFM(
            no_components=no_components,
            learning_rate=learning_rate,
            loss=loss,
            random_state=42
        )
        self.node_mapping = {}
        self.product_mapping = {}
        self.reverse_node_mapping = {}
        self.reverse_product_mapping = {}
        
    def fit(self, interaction_matrix: pd.DataFrame, epochs: int = 10):
        """Train the LightFM model."""
        logger.info("Preparing data for LightFM")
        
        # Create mappings
        nodes = interaction_matrix.index.values
        products = interaction_matrix.columns.values
        
        self.node_mapping = {node: i for i, node in enumerate(nodes)}
        self.product_mapping = {prod: i for i, prod in enumerate(products)}
        
        self.reverse_node_mapping = {i: node for node, i in self.node_mapping.items()}
        self.reverse_product_mapping = {i: prod for prod, i in self.product_mapping.items()}
        
        # Convert to scipy sparse matrix format required by LightFM
        sparse_interactions = coo_matrix(interaction_matrix.values)
        
        logger.info(
            f"Training LightFM WARP model on {len(nodes)} nodes and {len(products)} products..."
        )
        self.model.fit(sparse_interactions, epochs=epochs, num_threads=1)
        logger.info("Training complete")
        
    def predict_all(self) -> pd.DataFrame:
        """
        Predict affinity scores for all possible (node, product) combinations.
        Returns a DataFrame with ['node_id', 'product_id', 'affinity_score']
        """
        n_items = len(self.product_mapping)
        
        results = []
        all_scores = []
        
        for user_id, user_idx in self.node_mapping.items():
            item_indices = np.arange(n_items)
            user_indices = np.full(n_items, user_idx)
            scores = self.model.predict(user_indices, item_indices)
            all_scores.extend(scores.tolist())
            for item_idx in item_indices:
                results.append({
                    'node_id': user_id,
                    'product_id': self.reverse_product_mapping[item_idx],
                    'affinity_score': 0.0,
                })
        
        # Global min-max normalization — ensures scores are comparable across users
        scores_array = np.array(all_scores)
        s_min, s_max = scores_array.min(), scores_array.max()
        if s_max != s_min:
            scores_array = (scores_array - s_min) / (s_max - s_min)
        else:
            scores_array = np.zeros_like(scores_array)
        
        for i, rec in enumerate(results):
            rec['affinity_score'] = float(scores_array[i])
                
        return pd.DataFrame(results)
