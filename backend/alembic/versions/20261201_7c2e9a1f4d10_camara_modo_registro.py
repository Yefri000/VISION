"""camara modo de registro

Revision ID: 7c2e9a1f4d10
Revises: 414a3791b005
Create Date: 2026-12-01 12:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '7c2e9a1f4d10'
down_revision: str | None = '414a3791b005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('cameras', sa.Column('trigger_mode', sa.String(length=16), server_default='line', nullable=False))
    op.create_check_constraint('trigger_mode', 'cameras', "trigger_mode in ('line', 'detection')")


def downgrade() -> None:
    op.drop_constraint('trigger_mode', 'cameras', type_='check')
    op.drop_column('cameras', 'trigger_mode')
