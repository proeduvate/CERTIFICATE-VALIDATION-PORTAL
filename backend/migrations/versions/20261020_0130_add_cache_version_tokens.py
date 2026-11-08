"""add cache_version_tokens table for background change tracking and cache invalidation

Revision ID: l0h12345672m
Revises: k9g12345671l
Create Date: 2026-10-20 18:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'l0h12345672m'
down_revision: Union[str, Sequence[str], None] = 'k9g12345671l'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS cache_version_tokens (
            key VARCHAR(120) PRIMARY KEY,
            version_token VARCHAR(64) NOT NULL,
            updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (NOW() AT TIME ZONE 'utc')
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_cache_version_tokens_key ON cache_version_tokens (key);"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS cache_version_tokens;")
