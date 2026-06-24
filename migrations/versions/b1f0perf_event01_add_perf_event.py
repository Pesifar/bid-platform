"""add perf_event

Revision ID: b1f0perfevent01
Revises: ae6e9f8a978f
Create Date: 2026-06-24 20:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'b1f0perfevent01'
down_revision = 'ae6e9f8a978f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'perf_event',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('ts', sa.DateTime(), nullable=False),
        sa.Column('run_id', sa.String(length=36), nullable=True),
        sa.Column('task_id', sa.String(length=36), nullable=True),
        sa.Column('domain', sa.String(length=64), nullable=True),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('stage', sa.String(length=32), nullable=False),
        sa.Column('model', sa.String(length=64), nullable=True),
        sa.Column('prompt_tokens', sa.Integer(), nullable=True),
        sa.Column('completion_tokens', sa.Integer(), nullable=True),
        sa.Column('total_tokens', sa.Integer(), nullable=True),
        sa.Column('cost_usd', sa.Numeric(precision=10, scale=6), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('meta', sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('perf_event', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_perf_event_ts'), ['ts'], unique=False)
        batch_op.create_index(batch_op.f('ix_perf_event_run_id'), ['run_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_perf_event_task_id'), ['task_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_perf_event_domain'), ['domain'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('perf_event', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_perf_event_domain'))
        batch_op.drop_index(batch_op.f('ix_perf_event_task_id'))
        batch_op.drop_index(batch_op.f('ix_perf_event_run_id'))
        batch_op.drop_index(batch_op.f('ix_perf_event_ts'))
    op.drop_table('perf_event')
