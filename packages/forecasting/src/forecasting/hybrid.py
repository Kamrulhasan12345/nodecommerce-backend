import pandas as pd
import structlog

logger = structlog.get_logger()


def calculate_hybrid_forecast(
    local_df: pd.DataFrame, 
    macro_df: pd.DataFrame, 
    weights_df: pd.DataFrame,
    neighbor_df: pd.DataFrame
) -> pd.DataFrame:
    """
    Equation from CLAUDE.md:
    final_p90 = w_local * LF_adj
              + w_macro * (MF * CM)
              + w_neighbor * NT
              
    Note: CM (Central Multiplier) and residual_signal (for LF_adj) 
    come from the agentic tables later. For the base run, we assume CM=1.0 and residual=0.
    """
    
    # 1. Merge all frames on (node_id, product_id, date)
    # macro_df needs to be mapped to node_id via district_id
    
    df = local_df.merge(weights_df, on=['node_id', 'product_id'], how='left')
    
    # In a real run, we merge macro by matching node_id -> district_id mapping
    pre_merge = len(df)
    df = df.merge(macro_df[['district_id', 'product_id', 'date', 'p90_macro']], 
                  on=['district_id', 'product_id', 'date'], how='left')
    macro_missing = df['p90_macro'].isna().sum()
    if macro_missing > 0:
        logger.warning(
            "hybrid.macro_missing",
            detail=f"{macro_missing}/{pre_merge} rows had no matching macro forecast",
        )

    df = df.merge(neighbor_df[['node_id', 'date', 'avg_p90_trend_7d']], 
                  on=['node_id', 'date'], how='left')
    
    df['avg_p90_trend_7d'] = df['avg_p90_trend_7d'].fillna(0.0)

    # If local forecast is NaN (untrained node), renormalize weights to use macro
    is_nan_local = df['p90_local'].isna()
    if is_nan_local.any():
        df.loc[is_nan_local, 'w_local'] = 0.0
        df.loc[is_nan_local, 'w_macro'] = df.loc[is_nan_local, 'w_macro'] + 0.7

    # Fill remaining missing weights with defaults
    df['w_local'] = df['w_local'].fillna(0.7)
    df['w_macro'] = df['w_macro'].fillna(0.2)
    df['w_neighbor'] = df['w_neighbor'].fillna(0.1)

    # If macro is still missing, fill from local (last resort — both should exist)
    df['p90_macro'] = df['p90_macro'].fillna(0.0)
    df['p90_local'] = df['p90_local'].fillna(0.0)

    # LF_adj = local forecast + residual signal (0 for now)
    df['LF_adj'] = df['p90_local']

    # MF_adj = Macro Forecast * Central Multiplier (1.0 for now)
    df['MF_adj'] = df['p90_macro'] * 1.0

    # Final Equation
    df['p90_final'] = (
        (df['w_local'] * df['LF_adj']) +
        (df['w_macro'] * df['MF_adj']) +
        (df['w_neighbor'] * df['avg_p90_trend_7d'])
    )
    
    # Cap at 0
    df['p90_final'] = df['p90_final'].clip(lower=0)
    
    return df[['node_id', 'product_id', 'date', 'p90_final']]
