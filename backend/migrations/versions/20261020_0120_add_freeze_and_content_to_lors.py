"""add freeze and content fields to lors table

Revision ID: k9g12345671l
Revises: j8f12345670k
Create Date: 2026-10-20 15:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'k9g12345671l'
down_revision: Union[str, Sequence[str], None] = 'j8f12345670k'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS is_frozen BOOLEAN NOT NULL DEFAULT FALSE;"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS reference_number VARCHAR(100);"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS recipient_name VARCHAR(255);"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS salutation VARCHAR(255);"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS paragraph1 TEXT;"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS paragraph2 TEXT;"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS paragraph3 TEXT;"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS paragraph4 TEXT;"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS image_data BYTEA;"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS file_data BYTEA;"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS file_mime_type VARCHAR(100);"
    )
    op.execute(
        "ALTER TABLE lors ADD COLUMN IF NOT EXISTS file_name VARCHAR(255);"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS is_frozen;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS reference_number;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS recipient_name;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS salutation;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS paragraph1;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS paragraph2;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS paragraph3;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS paragraph4;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS image_data;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS file_data;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS file_mime_type;")
    op.execute("ALTER TABLE lors DROP COLUMN IF EXISTS file_name;")
