"""v1 schema additions — new tables + demand_forecasts columns

Revision ID: a2b1c3d4e5f6
Revises: 4f573b0dd64e
Create Date: 2026-06-09 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a2b1c3d4e5f6'
down_revision: str | Sequence[str] | None = '4f573b0dd64e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ─── 1. New columns on demand_forecasts ─────────────────
    op.add_column('demand_forecasts', sa.Column('base_qty', sa.Float(), nullable=True))
    op.add_column('demand_forecasts', sa.Column('agent_adjustment', sa.Float(), nullable=True, server_default='0'))
    op.add_column('demand_forecasts', sa.Column('agent_trust_weight', sa.Float(), nullable=True, server_default='0.5'))
    op.add_column('demand_forecasts', sa.Column('graphrag_lift', sa.Float(), nullable=True, server_default='0'))
    op.add_column('demand_forecasts', sa.Column('blended_qty', sa.Float(), nullable=True))
    op.add_column('demand_forecasts', sa.Column('cv_adj_q', sa.Float(), nullable=True))

    # Backfill blended_qty from existing p90_final
    op.execute("UPDATE demand_forecasts SET blended_qty = p90_final WHERE blended_qty IS NULL")
    op.execute("UPDATE demand_forecasts SET base_qty = 0 WHERE base_qty IS NULL")
    op.execute("UPDATE demand_forecasts SET agent_adjustment = 0 WHERE agent_adjustment IS NULL")
    op.execute("UPDATE demand_forecasts SET agent_trust_weight = 0.5 WHERE agent_trust_weight IS NULL")
    op.execute("UPDATE demand_forecasts SET graphrag_lift = 0 WHERE graphrag_lift IS NULL")
    op.execute("UPDATE demand_forecasts SET cv_adj_q = 0 WHERE cv_adj_q IS NULL")

    op.alter_column('demand_forecasts', 'blended_qty', nullable=False)
    op.alter_column('demand_forecasts', 'blended_qty', server_default='0')

    # ─── 2. Indexes for API query performance ──────────────
    op.create_index('idx_forecasts_node_product_date', 'demand_forecasts',
                    ['node_id', 'product_id', sa.text('forecast_date DESC')])
    op.create_index('idx_forecasts_date', 'demand_forecasts', ['forecast_date'])

    # ─── 3. New tables ─────────────────────────────────────
    op.create_table('lgb_model',
        sa.Column('model_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('trained_date', sa.Date(), nullable=False),
        sa.Column('horizon', sa.Integer(), nullable=False),
        sa.Column('model_blob', sa.LargeBinary(), nullable=False),
        sa.Column('feature_names', sa.ARRAY(sa.Text()), nullable=False),
        sa.Column('categorical_features', sa.ARRAY(sa.Text()), nullable=True, server_default='{}'),
        sa.Column('cv_mae_mean', sa.Float(), nullable=True),
        sa.Column('cv_mae_std', sa.Float(), nullable=True),
        sa.Column('best_iteration', sa.Integer(), nullable=True),
        sa.Column('n_features', sa.Integer(), nullable=True),
        sa.Column('mlflow_run_id', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('model_id'),
    )
    op.create_index('idx_lgb_model_date', 'lgb_model', ['trained_date'])

    op.create_table('graphrag_cache',
        sa.Column('node_id', sa.String(), nullable=False),
        sa.Column('product_id', sa.String(), nullable=False),
        sa.Column('materialized_date', sa.Date(), nullable=False),
        sa.Column('materialized_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('lift_pct', sa.Float(), nullable=False, server_default='0'),
        sa.Column('affinity_score', sa.Float(), nullable=True),
        sa.Column('event_boost', sa.Float(), nullable=True, server_default='0'),
        sa.Column('intent_boost', sa.Float(), nullable=True, server_default='0'),
        sa.PrimaryKeyConstraint('node_id', 'product_id', 'materialized_date'),
    )
    op.create_index('idx_graphrag_node_at', 'graphrag_cache', ['node_id', sa.text('materialized_at DESC')])

    op.create_table('agent_trust',
        sa.Column('agent_id', sa.String(), nullable=False),
        sa.Column('trust_score', sa.Float(), nullable=False, server_default='0.5'),
        sa.Column('signal_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('ema_accuracy', sa.Float(), nullable=False, server_default='0.5'),
        sa.Column('drift_detected', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('drift_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_updated', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_signal_date', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('agent_id'),
    )

    op.create_table('agent_signals',
        sa.Column('signal_id', sa.UUID(), nullable=False),
        sa.Column('agent_id', sa.String(), nullable=False),
        sa.Column('node_id', sa.String(), nullable=False),
        sa.Column('product_id', sa.String(), nullable=False),
        sa.Column('multiplier', sa.Float(), nullable=False),
        sa.Column('rationale', sa.Text(), nullable=True),
        sa.Column('guardrail_status', sa.Text(), nullable=True),
        sa.Column('valid_from', sa.DateTime(timezone=True), nullable=False),
        sa.Column('valid_to', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('signal_id'),
    )
    op.create_index('idx_signals_active', 'agent_signals',
                    ['node_id', 'product_id', 'valid_from', 'valid_to'])

    op.create_table('qstar_params',
        sa.Column('category', sa.String(), nullable=False),
        sa.Column('safety_factor', sa.Float(), nullable=False, server_default='1.15'),
        sa.Column('data_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated_date', sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint('category'),
    )

    op.create_table('pipeline_checkpoints',
        sa.Column('job_name', sa.String(), nullable=False),
        sa.Column('checkpoint_date', sa.Date(), nullable=False),
        sa.Column('horizon', sa.Integer(), nullable=False, server_default='7'),
        sa.Column('status', sa.String(), nullable=False, server_default='pending'),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('job_name', 'checkpoint_date', 'horizon'),
    )
    op.create_index('idx_checkpoint_recent', 'pipeline_checkpoints',
                    ['job_name', sa.text('completed_at DESC')])

    op.create_table('monitoring_imputation_stats',
        sa.Column('run_date', sa.Date(), nullable=False),
        sa.Column('category', sa.String(), nullable=False),
        sa.Column('imputation_ratio', sa.Float(), nullable=False),
        sa.Column('total_rows', sa.Integer(), nullable=False),
        sa.Column('censored_rows', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('run_date', 'category'),
    )


def downgrade() -> None:
    # Drop new tables
    op.drop_table('monitoring_imputation_stats')
    op.drop_index('idx_checkpoint_recent', table_name='pipeline_checkpoints')
    op.drop_table('pipeline_checkpoints')
    op.drop_table('qstar_params')
    op.drop_index('idx_signals_active', table_name='agent_signals')
    op.drop_table('agent_signals')
    op.drop_table('agent_trust')
    op.drop_index('idx_graphrag_node_at', table_name='graphrag_cache')
    op.drop_table('graphrag_cache')
    op.drop_index('idx_lgb_model_date', table_name='lgb_model')
    op.drop_table('lgb_model')

    # Drop indexes
    op.drop_index('idx_forecasts_date', table_name='demand_forecasts')
    op.drop_index('idx_forecasts_node_product_date', table_name='demand_forecasts')

    # Drop columns
    op.drop_column('demand_forecasts', 'cv_adj_q')
    op.drop_column('demand_forecasts', 'blended_qty')
    op.drop_column('demand_forecasts', 'graphrag_lift')
    op.drop_column('demand_forecasts', 'agent_trust_weight')
    op.drop_column('demand_forecasts', 'agent_adjustment')
    op.drop_column('demand_forecasts', 'base_qty')
