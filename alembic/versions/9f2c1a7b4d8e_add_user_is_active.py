"""add user is_active flag

Revision ID: 9f2c1a7b4d8e
Revises: 6713e6d625cb
Create Date: 2026-12-21 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9f2c1a7b4d8e'
down_revision: Union[str, None] = '6713e6d625cb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('1')),
    )


def downgrade() -> None:
    op.drop_column('users', 'is_active')
