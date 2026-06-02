
import pandas as pd


def build_interaction_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """
    Build a user-item interaction matrix from the transactions/ghost demand data.
    Rows = node_id (user)
    Cols = product_id (item)
    Values = recovered_qty
    """
    # Group by node and product, summing up the quantities
    interactions = df.groupby(['node_id', 'product_id'])['recovered_qty'].sum().reset_index()
    
    # Pivot to create the matrix
    interaction_matrix = interactions.pivot(
        index='node_id', 
        columns='product_id', 
        values='recovered_qty'
    ).fillna(0)
    
    return interaction_matrix

def build_feature_matrices(nodes_df: pd.DataFrame, products_df: pd.DataFrame):
    """
    Optional: Build side-information matrices for LightFM cold start.
    This is a stub for future expansion where categorical features like 
    node_type or product category are one-hot encoded and passed to LightFM.
    """
    pass
