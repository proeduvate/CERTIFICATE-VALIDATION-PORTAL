"""add lor_skipped column to interns table

Revision ID: m1i12345673n
Revises: l0h12345672m
Create Date: 2026-10-21 14:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'm1i12345673n'
down_revision: Union[str, Sequence[str], None] = 'l0h12345672m'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE interns ADD COLUMN IF NOT EXISTS lor_skipped BOOLEAN NOT NULL DEFAULT FALSE;"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE interns DROP COLUMN IF EXISTS lor_skipped;")
